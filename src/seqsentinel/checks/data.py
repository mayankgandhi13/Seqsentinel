"""Checks that infer properties from the data itself.

Every check returns a plain result object with a verdict and human-readable evidence, so it
can be used by the rule engine *and* exposed as an LLM tool without reformatting.
Thresholds are explicit parameters: they are hypotheses to be measured on the benchmark,
not settled facts.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Sex marker genes. Symbols plus GRCh38 Ensembl gene IDs.
# NOTE: Ensembl IDs written from memory; verify against Ensembl before relying on ID-only data.
FEMALE_MARKERS = {"XIST": "ENSG00000229807"}
MALE_MARKERS = {
    "RPS4Y1": "ENSG00000129824",
    "DDX3Y": "ENSG00000067048",
    "KDM5D": "ENSG00000012817",
    "UTY": "ENSG00000183878",
    "EIF1AY": "ENSG00000198692",
}
SEX_COLUMN_NAMES = ("sex", "gender", "Sex", "Gender", "sex_reported")
_FEMALE_VALUES = {"f", "female", "woman", "2"}
_MALE_VALUES = {"m", "male", "man", "1"}


def read_table(path: str | Path) -> pd.DataFrame:
    path = Path(path)
    sep = "\t" if path.suffix.lower() in {".tsv", ".txt"} else ","
    return pd.read_csv(path, sep=sep, index_col=0)


def as_feature_by_sample(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Return a numeric genes x samples matrix. Genes are assumed to be the longer axis."""
    num = df.select_dtypes(include=[np.number])
    if num.shape[1] < df.shape[1] * 0.9:
        raise ValueError("table is not a numeric matrix")
    if num.shape[0] >= num.shape[1]:
        return num, "features_in_rows"
    return num.T, "features_in_columns"


def looks_like_matrix(df: pd.DataFrame) -> bool:
    num = df.select_dtypes(include=[np.number])
    return num.shape[1] >= 0.9 * df.shape[1] and min(num.shape) >= 2 and max(num.shape) >= 50


def _median_of_ratios_log2_sf(mat: np.ndarray) -> np.ndarray | None:
    pos = (mat > 0).all(axis=1)
    if pos.sum() < 20:
        return None
    logm = np.log(mat[pos])
    log_geo = logm.mean(axis=1, keepdims=True)
    log_sf = np.median(logm - log_geo, axis=0)
    out: np.ndarray = log_sf / np.log(2)
    return out


@dataclass
class CountStateResult:
    verdict: (
        str  # raw_counts | normalized_rounded | normalized_continuous | log_transformed | unknown
    )
    integer_fraction: float
    min_value: float
    max_value: float
    column_sum_cv: float
    log2_size_factor_sd: float | None
    n_features: int
    n_samples: int
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def count_matrix_state(
    mat_df: pd.DataFrame,
    *,
    cpm_cv_threshold: float = 0.005,
    sf_sd_threshold: float = 0.01,
    log_max_threshold: float = 30.0,
) -> CountStateResult:
    """Infer whether a genes x samples matrix holds raw counts.

    Signals: integrality, value range (log scale), column-sum spread (CPM-like), and the
    spread of median-of-ratios size factors (already depth-normalized data gives ~1).
    """
    mat = mat_df.to_numpy(dtype=float)
    finite = mat[np.isfinite(mat)]
    int_frac = float(np.mean(np.isclose(finite, np.round(finite)))) if finite.size else 0.0
    mn, mx = float(finite.min()), float(finite.max())
    sums = mat.sum(axis=0)
    cv = float(np.std(sums) / np.mean(sums)) if np.mean(sums) > 0 else float("nan")
    lsf = _median_of_ratios_log2_sf(mat) if mn >= 0 else None
    sf_sd = float(np.std(lsf)) if lsf is not None else None

    ev = [
        f"integer fraction={int_frac:.3f}",
        f"range=[{mn:.3g}, {mx:.3g}]",
        f"column-sum CV={cv:.4f}",
        f"log2 median-of-ratios size-factor SD={sf_sd:.4f}"
        if sf_sd is not None
        else "size factors not estimable",
    ]
    if mn < 0:
        verdict = "log_transformed"
        ev.append("negative values: centered/log-scaled data")
    elif mx <= log_max_threshold:
        verdict = "log_transformed"
        ev.append(f"max value {mx:.3g} <= {log_max_threshold}: consistent with log scale")
    elif int_frac < 0.99:
        verdict = "normalized_continuous"
        ev.append("non-integer values in a matrix with count-like range")
    elif cv < cpm_cv_threshold:
        verdict = "normalized_rounded"
        ev.append(f"column sums nearly identical (CV<{cpm_cv_threshold}): CPM-like scaling")
    elif sf_sd is not None and sf_sd < sf_sd_threshold:
        verdict = "normalized_rounded"
        ev.append(
            f"size factors all ~1 (SD<{sf_sd_threshold}): already depth-normalized "
            "(e.g. median-of-ratios normalized counts)"
        )
    else:
        verdict = "raw_counts"
    return CountStateResult(verdict, int_frac, mn, mx, cv, sf_sd, mat.shape[0], mat.shape[1], ev)


# ---------------------------------------------------------------------------
# Sample identity checks
# ---------------------------------------------------------------------------


def _find_marker_rows(index: pd.Index, markers: dict[str, str]) -> list[Any]:
    wanted = {k.upper() for k in markers} | set(markers.values())
    rows = []
    for gid in index:
        g = str(gid).split(".")[0]
        if g.upper() in wanted or g in wanted:
            rows.append(gid)
    return rows


def find_sex_column(meta: pd.DataFrame) -> str | None:
    for c in SEX_COLUMN_NAMES:
        if c in meta.columns:
            return c
    return None


def _norm_sex(v: Any) -> str | None:
    s = str(v).strip().lower()
    if s in _FEMALE_VALUES:
        return "F"
    if s in _MALE_VALUES:
        return "M"
    return None


@dataclass
class SexCheckResult:
    status: str  # ok | mismatch | not_applicable
    reason: str
    inferred: dict[str, str] = field(default_factory=dict)
    reported: dict[str, str] = field(default_factory=dict)
    mismatched_samples: list[str] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def sex_concordance(
    mat_df: pd.DataFrame, meta: pd.DataFrame, *, margin: float = 2.0
) -> SexCheckResult:
    """Compare sex inferred from XIST vs chrY genes with reported sex in metadata."""
    col = find_sex_column(meta)
    if col is None:
        return SexCheckResult("not_applicable", "no sex column in metadata")
    f_rows = _find_marker_rows(mat_df.index, FEMALE_MARKERS)
    m_rows = _find_marker_rows(mat_df.index, MALE_MARKERS)
    if not f_rows or not m_rows:
        return SexCheckResult("not_applicable", "sex marker genes not found in matrix")
    shared = [s for s in mat_df.columns if s in meta.index]
    if len(shared) < 2:
        return SexCheckResult("not_applicable", "matrix columns do not match metadata IDs")
    lib = mat_df[shared].sum(axis=0).replace(0, np.nan)
    logcpm = (mat_df[shared] / lib * 1e6 + 1).apply(np.log2)
    score = logcpm.loc[m_rows].mean(axis=0) - logcpm.loc[f_rows].mean(axis=0)
    res = SexCheckResult("ok", "")
    for s in shared:
        sc = float(score[s])
        res.scores[str(s)] = round(sc, 3)
        inferred = "M" if sc > margin else "F" if sc < -margin else "ambiguous"
        res.inferred[str(s)] = inferred
        rep = _norm_sex(meta.loc[s, col])
        if rep:
            res.reported[str(s)] = rep
        if rep and inferred in ("M", "F") and inferred != rep:
            res.mismatched_samples.append(str(s))
    if res.mismatched_samples:
        res.status = "mismatch"
        res.reason = (
            f"{len(res.mismatched_samples)} sample(s) whose expression-inferred sex "
            f"(XIST vs chrY genes) contradicts metadata column '{col}'"
        )
    else:
        res.reason = "reported sex agrees with expression for all callable samples"
    return res


@dataclass
class GroupOutlierResult:
    status: str  # ok | suspicious | not_applicable
    reason: str
    suspicious_samples: list[str] = field(default_factory=list)
    margins: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _pairing_labels(meta: pd.DataFrame, group_col: str) -> pd.Series | None:
    """Donor/subject labels if some donor has samples in two or more groups, else None."""
    for col in meta.columns:
        if col.lower() not in PAIRING_COLUMN_NAMES:
            continue
        spans = meta.groupby(col)[group_col].nunique()
        if (spans >= 2).any():
            return meta[col].astype(str)
    return None


def group_correlation_outliers(
    mat_df: pd.DataFrame, meta: pd.DataFrame, group_col: str, *, n_top: int = 500
) -> GroupOutlierResult:
    """Flag samples that correlate better with another group than with their own.

    Weak evidence: biology with small effects produces this too. Reported at low confidence.
    In a paired design each sample correlates with its own donor's sample in the other group,
    so same-donor samples are left out of the comparison (otherwise most paired samples look
    "closer to the other group"; v2 found 6 of 8 paired clean analyses flagged).
    """
    if group_col not in meta.columns:
        return GroupOutlierResult("not_applicable", f"no column {group_col!r}")
    shared = [s for s in mat_df.columns if s in meta.index]
    groups = meta.loc[shared, group_col].astype(str)
    if groups.value_counts().min() < 3 or groups.nunique() < 2:
        return GroupOutlierResult("not_applicable", "need >=2 groups with >=3 samples")
    lib = mat_df[shared].sum(axis=0)
    logcpm = (mat_df[shared] / lib * 1e6 + 1).apply(np.log2)
    top = logcpm.var(axis=1).sort_values(ascending=False).index[:n_top]
    corr = np.corrcoef(logcpm.loc[top].T.to_numpy())
    corr_df = pd.DataFrame(corr, index=shared, columns=shared)
    donor = _pairing_labels(meta.loc[shared], group_col)
    out = GroupOutlierResult("ok", "every sample is closest to its own group")
    for s in shared:
        own = [t for t in shared if groups[t] == groups[s] and t != s]
        other = [t for t in shared if groups[t] != groups[s]]
        if donor is not None:
            own = [t for t in own if donor[t] != donor[s]]
            other = [t for t in other if donor[t] != donor[s]]
        if not own or not other:
            continue
        margin = float(
            corr_df.loc[s, own].to_numpy().mean() - corr_df.loc[s, other].to_numpy().mean()
        )
        out.margins[str(s)] = round(margin, 4)
        if margin < 0:
            out.suspicious_samples.append(str(s))
    if out.suspicious_samples:
        out.status = "suspicious"
        out.reason = (
            f"{len(out.suspicious_samples)} sample(s) correlate better with another "
            f"'{group_col}' group than with their own"
        )
    return out


# ---------------------------------------------------------------------------
# Identifier corruption (spreadsheet date / number conversion)
# ---------------------------------------------------------------------------

_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_ID_CORRUPTION_PATTERNS: dict[str, re.Pattern[str]] = {
    # 2-Sep, 02-Sep-2026, 2-Sep-26 (spreadsheet display format)
    "spreadsheet_date": re.compile(rf"^\d{{1,2}}-({_MONTHS})(-\d{{2,4}})?$", re.IGNORECASE),
    # Sep-02, Sep-2026
    "spreadsheet_month_first": re.compile(rf"^({_MONTHS})-\d{{1,4}}$", re.IGNORECASE),
    # 2026-09-02, 2026/09/02, 09/02/2026 (date parsed and re-written by another tool)
    "iso_or_slash_date": re.compile(r"^(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}/\d{1,2}/\d{2,4})$"),
    # 2.31E+19 (an alphanumeric ID such as 2310009E13 read as a number)
    "scientific_notation": re.compile(r"^\d(\.\d+)?E[+-]?\d+$", re.IGNORECASE),
}


@dataclass
class IdentifierCorruptionResult:
    status: str  # corrupted | clean | unknown
    n_ids: int
    corrupted: dict[str, str]  # id -> pattern name
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def identifier_corruption(
    ids: list[str] | pd.Index, max_report: int = 20
) -> IdentifierCorruptionResult:
    """Flag feature identifiers that look like spreadsheet-converted dates or numbers.

    Run this on the *feature* axis (gene IDs), not on metadata columns, where real dates are
    legitimate. A single hit is reported: no gene symbol or Ensembl ID has these shapes.
    """
    labels = [str(x).strip() for x in ids]
    if not labels:
        return IdentifierCorruptionResult("unknown", 0, {}, "no identifiers")
    hits: dict[str, str] = {}
    for lab in labels:
        for name, pat in _ID_CORRUPTION_PATTERNS.items():
            if pat.match(lab):
                hits[lab] = name
                break
    if not hits:
        return IdentifierCorruptionResult("clean", len(labels), {}, "no date- or number-like IDs")
    shown = dict(list(hits.items())[:max_report])
    return IdentifierCorruptionResult(
        "corrupted",
        len(labels),
        shown,
        f"{len(hits)} of {len(labels)} feature IDs look like converted dates/numbers "
        f"(e.g. {', '.join(list(shown)[:5])}); this usually means a spreadsheet converted gene "
        "symbols such as SEPT2/MARCH1 (2-Sep, 1-Mar).",
    )


# ---------------------------------------------------------------------------
# Design checks: pairing, batch confounding, unmodelled batch effects
# ---------------------------------------------------------------------------

PAIRING_COLUMN_NAMES = (
    "donor", "donor_id", "subject", "subject_id", "patient", "patient_id", "individual",
    "participant", "pair", "pair_id", "mouse", "animal",
)  # fmt: skip
BATCH_COLUMN_NAMES = (
    "batch", "seq_batch", "sequencing_batch", "run", "lane", "plate", "flowcell", "library_batch",
)  # fmt: skip


@dataclass
class PairingResult:
    status: str  # pairing_omitted | ok | unknown
    column: str | None
    n_levels: int
    n_spanning_levels: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def pairing_omitted(meta: pd.DataFrame, group_col: str, design_terms: set[str]) -> PairingResult:
    """A donor/subject column links samples across conditions but is absent from the design.

    A column of unique donor IDs (independent samples) is not pairing: at least half of the
    repeated levels must contain samples from two or more conditions.
    """
    for col in meta.columns:
        if col.lower() not in PAIRING_COLUMN_NAMES or col in design_terms:
            continue
        groups = meta.groupby(col)[group_col].agg(["size", "nunique"])
        repeated = groups[groups["size"] >= 2]
        spanning = int((repeated["nunique"] >= 2).sum())
        if len(repeated) >= 2 and spanning >= 0.5 * len(repeated):
            return PairingResult(
                "pairing_omitted",
                col,
                len(groups),
                spanning,
                f"'{col}' links samples across conditions ({spanning} of {len(groups)} levels "
                f"contain several conditions) but is not in the design; the paired structure is "
                "ignored.",
            )
    return PairingResult("ok", None, 0, 0, "no omitted pairing column")


@dataclass
class ConfoundingResult:
    status: str  # confounded | ok | unknown
    column: str | None
    cramers_v: float | None
    table: dict[str, dict[str, int]]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _cramers_v(a: pd.Series, b: pd.Series) -> float:
    tab = pd.crosstab(a, b).to_numpy(dtype=float)
    n = tab.sum()
    if n == 0 or min(tab.shape) < 2:
        return 0.0
    exp = tab.sum(axis=1, keepdims=True) * tab.sum(axis=0, keepdims=True) / n
    chi2 = float(((tab - exp) ** 2 / exp).sum())
    return float(np.sqrt(chi2 / (n * (min(tab.shape) - 1))))


def batch_confounding(
    meta: pd.DataFrame, group_col: str, threshold: float = 0.8
) -> ConfoundingResult:
    for col in meta.columns:
        if col.lower() not in BATCH_COLUMN_NAMES or meta[col].nunique() < 2:
            continue
        v = _cramers_v(meta[col], meta[group_col])
        tab = pd.crosstab(meta[col], meta[group_col])
        table = {str(r): {str(c): int(tab.loc[r, c]) for c in tab.columns} for r in tab.index}
        if v >= threshold:
            return ConfoundingResult(
                "confounded",
                col,
                round(v, 3),
                table,
                f"'{col}' is confounded with '{group_col}' (Cramér's V = {v:.2f}); batch and "
                "condition effects cannot be separated.",
            )
        return ConfoundingResult("ok", col, round(v, 3), table, "batch not confounded")
    return ConfoundingResult("unknown", None, None, {}, "no batch column")


@dataclass
class BatchEffectResult:
    status: str  # strong | weak | unknown
    column: str | None
    frac_genes_above_null: float | None
    expected_under_null: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _canonical(labels: np.ndarray) -> tuple[int, ...]:
    seen: dict[Any, int] = {}
    return tuple(seen.setdefault(x, len(seen)) for x in labels)


def batch_effect_strength(
    mat: pd.DataFrame,
    meta: pd.DataFrame,
    group_col: str,
    *,
    min_cpm: float = 10.0,
    n_perm: int = 60,
    frac_threshold: float = 0.04,  # dev split: clean max 0.022, unmodelled min 0.067 (v2)
    seed: int = 0,
) -> BatchEffectResult:
    """How many genes vary with batch beyond chance, after removing condition means.

    For each gene, R^2 of batch on condition-centred log2-CPM. The null is pooled over random
    batch relabellings *within* each condition. Reports the fraction of genes above the null
    99th percentile (about 0.01 expected without a batch effect). The threshold is a dev-split
    choice, not a law.
    """
    col = next((c for c in meta.columns if c.lower() in BATCH_COLUMN_NAMES), None)
    if col is None:
        return BatchEffectResult("unknown", None, None, 0.01, "no batch column")
    common = [s for s in mat.columns if s in meta.index]
    if len(common) < 4 or meta.loc[common, col].nunique() < 2:
        return BatchEffectResult("unknown", col, None, 0.01, "too few samples or batches")
    m = mat[common].to_numpy(dtype=float)
    lib = m.sum(axis=0)
    cpm_ = m / np.where(lib > 0, lib, 1.0) * 1e6
    keep = cpm_.mean(axis=1) >= min_cpm
    if keep.sum() < 50:
        return BatchEffectResult("unknown", col, None, 0.01, "too few expressed genes")
    y = np.log2(cpm_[keep] + 1.0)
    cond = meta.loc[common, group_col].to_numpy()
    for g in np.unique(cond):
        idx = cond == g
        y[:, idx] -= y[:, idx].mean(axis=1, keepdims=True)
    sst = (y**2).sum(axis=1)
    sst = np.where(sst > 0, sst, np.inf)

    def r2(lab: np.ndarray) -> np.ndarray:
        ssb = np.zeros(y.shape[0])
        for b in np.unique(lab):
            idx = lab == b
            ssb += idx.sum() * y[:, idx].mean(axis=1) ** 2
        out: np.ndarray = ssb / sst
        return out

    batch = meta.loc[common, col].to_numpy()
    obs_key = _canonical(batch)
    rng = np.random.default_rng(seed)
    null, seen = [], {obs_key}
    for _ in range(n_perm * 5):
        perm = batch.copy()
        for g in np.unique(cond):
            idx = np.where(cond == g)[0]
            perm[idx] = rng.permutation(perm[idx])
        key = _canonical(perm)
        if key in seen:
            continue
        seen.add(key)
        null.append(r2(perm))
        if len(null) >= n_perm:
            break
    if not null:
        return BatchEffectResult("unknown", col, None, 0.01, "no distinct relabellings")
    q99 = float(np.quantile(np.concatenate(null), 0.99))
    frac = float((r2(batch) > q99).mean())
    status = "strong" if frac >= frac_threshold else "weak"
    return BatchEffectResult(
        status,
        col,
        round(frac, 3),
        0.01,
        f"{frac:.0%} of expressed genes vary with '{col}' beyond the within-condition "
        f"permutation null (about 1% expected).",
    )
