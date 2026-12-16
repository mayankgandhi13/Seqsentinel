"""Static checks on Python analysis code.

Two pieces:
1. A small *provenance* analysis: which data files flow into which model calls, and whether
   the code transforms them on the way (log, CPM, ...). It is deliberately shallow:
   assignments, aliasing, attribute/subscript chains, and calls into functions defined in
   the same file (with argument -> parameter binding). It never executes user code.
2. Pattern rules (e.g. thresholding on raw p-values).

The provenance result is what lets the engine join code facts with data facts: a data check
on ``counts.csv`` only matters if ``counts.csv`` reaches a count-based model.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from seqsentinel.models import ErrorType, Finding, Location, Severity

# Model entry points that require raw counts, mapped to (counts kw, metadata kw, positional idx)
COUNT_MODEL_SINKS: dict[str, tuple[str, str]] = {
    "DeseqDataSet": ("counts", "metadata"),
}
TRANSFORM_FUNCS = {"log", "log2", "log10", "log1p", "normalize_total", "vst", "rlog", "cpm"}
TRANSFORM_NAME_HINTS = re.compile(r"(normali[sz]e|cpm|tpm|rpkm|fpkm|zscore|scale)", re.I)
PVALUE_KEYS = {"pvalue", "pval", "p_value", "pvals", "PValue", "P.Value", "p.value", "p_val"}
ADJUSTED_KEYS = {
    "padj",
    "p_adj",
    "pvals_adj",
    "fdr",
    "FDR",
    "qvalue",
    "qval",
    "adj.P.Val",
    "p_val_adj",
    "padj_bh",
    "q_value",
}
_QUERY_P_RE = re.compile(r"\b(pvalue|pval|p_value|PValue|pvals)\s*<=?\s*(0?\.\d+|1e-\d+)")


@dataclass
class Origin:
    """Provenance of a value: data files it came from and code transforms applied."""

    files: dict[str, int] = field(default_factory=dict)  # file -> line where loaded
    transforms: list[tuple[int, str]] = field(default_factory=list)  # (line, description)

    def merge(self, other: Origin) -> Origin:
        out = Origin(dict(self.files), list(self.transforms))
        for f, ln in other.files.items():
            out.files.setdefault(f, ln)
        out.transforms.extend(t for t in other.transforms if t not in out.transforms)
        return out


@dataclass
class SinkUse:
    file: str
    line: int
    func: str
    counts: Origin
    metadata: Origin
    design: str | None = None  # formula string if given as a literal, e.g. "~donor + condition"


@dataclass
class ProvenanceResult:
    sinks: list[SinkUse] = field(default_factory=list)
    loads: dict[str, list[tuple[str, int]]] = field(default_factory=dict)  # data file -> uses


def _call_name(node: ast.Call) -> str:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


class _Provenance:
    def __init__(self, src_file: str, tree: ast.Module, data_files: set[str]) -> None:
        self.src_file = src_file
        self.data_files = data_files
        self.data_basenames = {f.rsplit("/", 1)[-1]: f for f in data_files}
        self.funcs = {
            n.name: n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        self.result = ProvenanceResult()
        self.tree = tree
        self._depth = 0

    # -- expression provenance -------------------------------------------------
    def expr_origin(self, node: ast.AST | None, env: dict[str, Origin]) -> Origin:
        """Provenance of an expression.

        Subscript slices (``df.loc[other.index]``, ``df[df.sum(1) > 10]``) and index-like
        attribute arguments (``x.reindex(y.index)``) select rows; they do not make the
        result *derive* from the other frame, so they are not followed.
        """
        out = Origin()
        if node is None:
            return out
        if isinstance(node, ast.Name):
            return env[node.id].merge(Origin()) if node.id in env else out
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                f = self._match_file(node.value)
                if f:
                    out.files.setdefault(f, node.lineno)
                    self.result.loads.setdefault(f, []).append((self.src_file, node.lineno))
            return out
        if isinstance(node, ast.Subscript):
            return self.expr_origin(node.value, env)
        if isinstance(node, ast.Attribute):
            return self.expr_origin(node.value, env)
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if name in self.funcs:
                out = out.merge(self.call_local(node, env))
            if isinstance(node.func, ast.Attribute):
                out = out.merge(self.expr_origin(node.func.value, env))
            for a in [*node.args, *(k.value for k in node.keywords)]:
                if isinstance(a, ast.Attribute) and a.attr in {"index", "columns", "shape"}:
                    continue
                out = out.merge(self.expr_origin(a, env))
            desc = self._transform_desc(node)
            if desc:
                out.transforms.append((node.lineno, desc))
            return out
        if isinstance(node, ast.BinOp):
            out = self.expr_origin(node.left, env).merge(self.expr_origin(node.right, env))
            desc = self._binop_transform(node)
            if desc:
                out.transforms.append((node.lineno, desc))
            return out
        for child in ast.iter_child_nodes(node):
            out = out.merge(self.expr_origin(child, env))
        return out

    def _match_file(self, s: str) -> str | None:
        s = s.strip().lstrip("./")
        if s in self.data_files:
            return s
        return self.data_basenames.get(s.rsplit("/", 1)[-1])

    @staticmethod
    def _transform_desc(call: ast.Call) -> str | None:
        name = _call_name(call)
        if name in TRANSFORM_FUNCS or (name and TRANSFORM_NAME_HINTS.search(name)):
            return f"call to {name}()"
        return None

    @staticmethod
    def _binop_transform(node: ast.BinOp) -> str | None:
        # x / x.sum(...)  or  x * 1e6
        if isinstance(node.op, ast.Div):
            for sub in ast.walk(node.right):
                if isinstance(sub, ast.Call) and _call_name(sub) in {"sum", "median", "mean"}:
                    return "division by column totals (depth scaling)"
        if isinstance(node.op, ast.Mult):
            for side in (node.left, node.right):
                if (
                    isinstance(side, ast.Constant)
                    and isinstance(side.value, int | float)
                    and side.value >= 1e5
                ):
                    return f"scaling by {side.value:g} (per-million style)"
        return None

    # -- statements ------------------------------------------------------------
    def call_local(self, call: ast.Call, env: dict[str, Origin]) -> Origin:
        fn = self.funcs[_call_name(call)]
        if self._depth > 3:
            return Origin()
        params = [a.arg for a in fn.args.args]
        local: dict[str, Origin] = {}
        for p, a in zip(params, call.args, strict=False):
            local[p] = self.expr_origin(a, env)
        for kw in call.keywords:
            if kw.arg:
                local[kw.arg] = self.expr_origin(kw.value, env)
        self._depth += 1
        try:
            ret = self.block(fn.body, local)
        finally:
            self._depth -= 1
        return ret

    def block(self, stmts: list[ast.stmt], env: dict[str, Origin]) -> Origin:
        ret = Origin()
        for st in stmts:
            self._check_sinks(st, env)
            if isinstance(st, ast.Assign | ast.AnnAssign | ast.AugAssign):
                value = st.value
                origin = self.expr_origin(value, env)
                targets = st.targets if isinstance(st, ast.Assign) else [st.target]
                for t in targets:
                    for name in self._target_names(t):
                        if isinstance(st, ast.AugAssign) and name in env:
                            env[name] = env[name].merge(origin)
                        elif isinstance(t, ast.Subscript | ast.Attribute) and name in env:
                            env[name] = env[name].merge(origin)  # df["x"] = ... mutates df
                        else:
                            env[name] = origin
            elif isinstance(st, ast.Return):
                ret = ret.merge(self.expr_origin(st.value, env))
            elif isinstance(st, ast.Expr):
                self.expr_origin(st.value, env)
            elif isinstance(st, ast.If | ast.For | ast.While | ast.With | ast.Try):
                for body_name in ("body", "orelse", "finalbody"):
                    ret = ret.merge(self.block(getattr(st, body_name, []) or [], env))
                for h in getattr(st, "handlers", []) or []:
                    ret = ret.merge(self.block(h.body, env))
        return ret

    @staticmethod
    def _target_names(t: ast.expr) -> list[str]:
        if isinstance(t, ast.Name):
            return [t.id]
        if isinstance(t, ast.Tuple | ast.List):
            return [n for e in t.elts for n in _Provenance._target_names(e)]
        if isinstance(t, ast.Subscript | ast.Attribute):
            base = t.value
            while isinstance(base, ast.Subscript | ast.Attribute):
                base = base.value
            return [base.id] if isinstance(base, ast.Name) else []
        return []

    def _check_sinks(self, st: ast.stmt, env: dict[str, Origin]) -> None:
        if isinstance(st, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            return
        for sub in ast.walk(st):
            if isinstance(sub, ast.Call) and _call_name(sub) in COUNT_MODEL_SINKS:
                ckw, mkw = COUNT_MODEL_SINKS[_call_name(sub)]
                kws = {k.arg: k.value for k in sub.keywords if k.arg}
                self.result.sinks.append(
                    SinkUse(
                        self.src_file,
                        sub.lineno,
                        _call_name(sub),
                        self.expr_origin(kws.get(ckw), env),
                        self.expr_origin(kws.get(mkw), env),
                        _literal_str(kws.get("design")),
                    )
                )

    def run(self) -> ProvenanceResult:
        self.block(self.tree.body, {})
        return self.result


def _literal_str(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def design_terms(design: str) -> set[str]:
    """Variable names in a model formula: '~ donor + condition' -> {'donor', 'condition'}."""
    rhs = design.split("~", 1)[-1]
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", rhs)) - {"C", "Q", "I"}


def analyze_provenance(src_file: str, source: str, data_files: set[str]) -> ProvenanceResult:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ProvenanceResult()
    return _Provenance(src_file, tree, data_files).run()


# ---------------------------------------------------------------------------
# Pattern rules
# ---------------------------------------------------------------------------


def _subscript_key(node: ast.AST) -> str | None:
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
        v = node.slice.value
        return v if isinstance(v, str) else None
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _mentions_adjusted(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        key = _subscript_key(sub)
        if key in ADJUSTED_KEYS:
            return True
        if (
            isinstance(sub, ast.Constant)
            and isinstance(sub.value, str)
            and any(k in sub.value for k in ADJUSTED_KEYS)
        ):
            return True
        if isinstance(sub, ast.Call) and _call_name(sub) in {"multipletests", "fdrcorrection"}:
            return True
    return False


def rule_raw_pvalue_threshold(src_file: str, source: str) -> list[Finding]:
    """R-MTC-001: significance thresholded on an unadjusted p-value column."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    findings: list[Finding] = []
    for stmt in ast.walk(tree):
        if not isinstance(stmt, ast.stmt) or isinstance(
            stmt, ast.FunctionDef | ast.ClassDef | ast.If | ast.For | ast.While | ast.With
        ):
            continue
        if _mentions_adjusted(stmt):
            continue
        hit_line: int | None = None
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Compare) and len(sub.ops) == 1:
                left, op, right = sub.left, sub.ops[0], sub.comparators[0]
                if isinstance(op, ast.Gt | ast.GtE):
                    left, right = right, left
                    op = ast.Lt()
                if (
                    isinstance(op, ast.Lt | ast.LtE)
                    and _subscript_key(left) in PVALUE_KEYS
                    and isinstance(right, ast.Constant)
                    and isinstance(right.value, int | float)
                    and right.value <= 0.1
                ):
                    hit_line = sub.lineno
            elif (
                isinstance(sub, ast.Call)
                and _call_name(sub) == "query"
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
                and _QUERY_P_RE.search(sub.args[0].value)
            ):
                hit_line = sub.lineno
        if hit_line is not None:
            findings.append(
                Finding(
                    error_type=ErrorType.MISSING_MULTIPLE_TESTING,
                    severity=Severity.ERROR,
                    confidence=0.8,
                    message="Significance is called on raw p-values; no multiple-testing "
                    "correction is applied in this statement.",
                    evidence=[f"{src_file}:{hit_line} thresholds an unadjusted p-value column"],
                    locations=[Location(file=src_file, line=hit_line)],
                    suggested_fix="Threshold on the adjusted column (e.g. padj / BH-FDR).",
                    source="rule:R-MTC-001",
                )
            )
    # De-duplicate (nested statements can be visited twice)
    uniq: dict[int | None, Finding] = {}
    for f in findings:
        uniq.setdefault(f.locations[0].line, f)
    return list(uniq.values())
