"""Deterministic rule engine: joins code provenance with data checks."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from seqsentinel.bundle import AnalysisBundle
from seqsentinel.checks import code as code_checks
from seqsentinel.checks import data as data_checks
from seqsentinel.models import ErrorType, Finding, Location, Severity

GROUP_COLUMN_CANDIDATES = ("condition", "group", "treatment", "status", "phenotype")


@dataclass
class EngineContext:
    """Facts gathered while running rules; also reused by LLM tools."""

    sinks: list[code_checks.SinkUse] = field(default_factory=list)
    tables: dict[str, pd.DataFrame] = field(default_factory=dict)


def _load(bundle: AnalysisBundle, rel: str, ctx: EngineContext) -> pd.DataFrame | None:
    if rel not in ctx.tables:
        try:
            ctx.tables[rel] = data_checks.read_table(bundle.root / rel)
        except Exception:
            return None
    return ctx.tables[rel]


def run_rules(bundle: AnalysisBundle, ctx: EngineContext | None = None) -> list[Finding]:
    ctx = ctx or EngineContext()
    findings: list[Finding] = []
    data_set = set(bundle.data_files)

    for cf in bundle.code_files:
        if not (cf.endswith(".py") or cf.endswith(".ipynb")):
            continue  # R/Snakemake parsing is out of MVP scope
        src = bundle.read_text(cf)
        findings += code_checks.rule_raw_pvalue_threshold(cf, src)
        ctx.sinks += code_checks.analyze_provenance(cf, src, data_set).sinks

    checked_pairs: set[tuple[str, str]] = set()
    for sink in ctx.sinks:
        sink_loc = Location(file=sink.file, line=sink.line)
        # 1) normalization applied in code before a count model
        if sink.counts.transforms:
            ln, desc = sink.counts.transforms[0]
            findings.append(
                Finding(
                    error_type=ErrorType.NORMALIZED_INPUT_TO_COUNT_MODEL,
                    severity=Severity.ERROR,
                    confidence=0.7,
                    message=f"Data passed to {sink.func} is transformed in code ({desc}).",
                    evidence=[f"{sink.file}:{ln} {desc}", f"{sink.file}:{sink.line} {sink.func}"],
                    locations=[Location(file=sink.file, line=ln), sink_loc],
                    suggested_fix=f"Pass raw integer counts to {sink.func}; it normalizes "
                    "internally.",
                    source="rule:R-CNT-001",
                )
            )
        # 2) the file feeding the count model is not raw counts
        for f, load_line in sink.counts.files.items():
            df = _load(bundle, f, ctx)
            if df is None or not data_checks.looks_like_matrix(df):
                continue
            mat, _ = data_checks.as_feature_by_sample(df)
            st = data_checks.count_matrix_state(mat)
            if st.verdict != "raw_counts":
                findings.append(
                    Finding(
                        error_type=ErrorType.NORMALIZED_INPUT_TO_COUNT_MODEL,
                        severity=Severity.ERROR,
                        confidence=0.85 if st.verdict != "normalized_rounded" else 0.7,
                        message=f"{f} reaches {sink.func} but does not look like raw counts "
                        f"(verdict: {st.verdict}).",
                        evidence=st.evidence,
                        locations=[Location(file=f), Location(file=sink.file, line=load_line)],
                        suggested_fix="Use the un-normalized integer count matrix (e.g. "
                        "featureCounts/Salmon->tximport estimated counts).",
                        source="data:D-CNT-001",
                    )
                )
            # 3) sample identity checks on counts x metadata
            for mf in sink.metadata.files:
                if (f, mf) in checked_pairs:
                    continue
                checked_pairs.add((f, mf))
                findings += _identity_checks(bundle, ctx, mat, f, mf)

    # 4) identifiers corrupted by spreadsheet conversion, in any data matrix
    findings += _identifier_checks(bundle, ctx)
    return findings


def _identifier_checks(bundle: AnalysisBundle, ctx: EngineContext) -> list[Finding]:
    out: list[Finding] = []
    for f in bundle.data_files:
        df = _load(bundle, f, ctx)
        if df is None or not data_checks.looks_like_matrix(df):
            continue
        try:
            mat, _ = data_checks.as_feature_by_sample(df)
        except ValueError:
            continue
        res = data_checks.identifier_corruption(mat.index)
        if res.status != "corrupted":
            continue
        out.append(
            Finding(
                error_type=ErrorType.IDENTIFIER_CORRUPTION,
                severity=Severity.ERROR,
                confidence=0.9,
                message=f"{f}: {res.reason}",
                evidence=[f"{i!r} matches {pat}" for i, pat in res.corrupted.items()],
                locations=[Location(file=f)]
                + [Location(file=f, entity=i) for i in list(res.corrupted)[:5]],
                suggested_fix="Regenerate the table from the source (not via a spreadsheet), or "
                "map IDs back with an annotation table; prefer stable Ensembl IDs.",
                source="data:D-ID-001",
            )
        )
    return out


def _identity_checks(
    bundle: AnalysisBundle, ctx: EngineContext, mat: pd.DataFrame, f: str, mf: str
) -> list[Finding]:
    out: list[Finding] = []
    meta = _load(bundle, mf, ctx)
    if meta is None:
        return out
    sex = data_checks.sex_concordance(mat, meta)
    if sex.status == "mismatch":
        out.append(
            Finding(
                error_type=ErrorType.SAMPLE_LABEL_MISMATCH,
                severity=Severity.ERROR,
                confidence=0.85,
                message=sex.reason,
                evidence=[
                    f"{s}: reported={sex.reported.get(s)} inferred={sex.inferred.get(s)} "
                    f"score={sex.scores.get(s)}"
                    for s in sex.mismatched_samples
                ],
                locations=[Location(file=mf, entity=s) for s in sex.mismatched_samples]
                + [Location(file=f)],
                suggested_fix="Verify sample identities (sample sheet, genotype concordance) "
                "before analysis; fix the swapped labels.",
                source="data:D-SEX-001",
            )
        )
    group_col = next((c for c in GROUP_COLUMN_CANDIDATES if c in meta.columns), None)
    if group_col:
        grp = data_checks.group_correlation_outliers(mat, meta, group_col)
        if grp.status == "suspicious":
            out.append(
                Finding(
                    error_type=ErrorType.SAMPLE_LABEL_MISMATCH,
                    severity=Severity.WARNING,
                    confidence=0.3,
                    message=grp.reason,
                    evidence=[
                        f"{s}: own-minus-other correlation margin={grp.margins[s]}"
                        for s in grp.suspicious_samples
                    ],
                    locations=[Location(file=mf, entity=s) for s in grp.suspicious_samples],
                    suggested_fix="Check whether these samples are mislabeled.",
                    source="data:D-GRP-001",
                )
            )
    return out
