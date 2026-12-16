"""Error taxonomy: definitions, where evidence lives, and how each type is injected.

The taxonomy is the contract between injectors (benchmark), detectors (rules, data checks,
LLM) and the scorer. Descriptions are also shown verbatim to LLM reviewers, so every
system gets the same definitions.
"""

from __future__ import annotations

from dataclasses import dataclass

from seqsentinel.models import ErrorType, Visibility


@dataclass(frozen=True)
class ErrorTypeSpec:
    id: ErrorType
    analysis_type: str
    description: str
    typical_visibility: Visibility
    detection_signals: tuple[str, ...]
    injection_strategies: tuple[str, ...]
    implemented: bool = False  # injector + detector exist in this release


TAXONOMY: dict[ErrorType, ErrorTypeSpec] = {
    s.id: s
    for s in [
        ErrorTypeSpec(
            ErrorType.NORMALIZED_INPUT_TO_COUNT_MODEL,
            "bulk_rnaseq_de",
            "A count-based model (DESeq2/pydeseq2, edgeR, limma-voom) receives data that is "
            "already normalized or transformed (CPM/TPM/median-of-ratios/log), possibly rounded "
            "to integers so that the tool accepts it.",
            Visibility.DATA,
            (
                "non-integer or tiny-range values",
                "near-constant column sums (CPM-like)",
                "median-of-ratios size factors all ~1",
                "normalization call upstream of the model in code",
            ),
            ("replace counts file with rounded CPM / median-of-ratios / log2-CPM values",),
            implemented=True,
        ),
        ErrorTypeSpec(
            ErrorType.SAMPLE_LABEL_MISMATCH,
            "bulk_rnaseq_de",
            "Expression columns are attributed to the wrong samples (swap or misaligned join), "
            "so metadata such as condition or sex does not describe the data in that column.",
            Visibility.DATA,
            (
                "sex inferred from XIST / chrY genes disagrees with metadata",
                "a sample correlates better with the other condition",
                "positional assignment of metadata to columns in code",
            ),
            ("swap two count columns across conditions (sex-discordant or sex-concordant)",),
            implemented=True,
        ),
        ErrorTypeSpec(
            ErrorType.MISSING_MULTIPLE_TESTING,
            "bulk_rnaseq_de",
            "Genome-wide significance is called on nominal p-values without multiple-testing "
            "correction (FDR/BH or similar).",
            Visibility.CODE,
            ("threshold applied to a raw p-value column when an adjusted column exists",),
            ("rewrite the padj threshold to use the raw p-value column",),
            implemented=True,
        ),
        ErrorTypeSpec(
            ErrorType.BATCH_CONFOUNDED_OR_UNMODELED,
            "bulk_rnaseq_de",
            "A known batch variable is fully/strongly confounded with condition, or explains "
            "substantial variance but is absent from the design.",
            Visibility.CODE_AND_DATA,
            ("batch x condition contingency", "variance explained by batch on top PCs"),
            ("reassign batch labels to align with condition; add batch shift to data",),
        ),
        ErrorTypeSpec(
            ErrorType.GENE_ID_NAMESPACE_MISMATCH,
            "bulk_rnaseq_de",
            "Two tables are joined on gene identifiers from different namespaces or versions "
            "(Ensembl vs symbol vs RefSeq, versioned ENSG...), silently dropping most genes.",
            Visibility.CODE_AND_DATA,
            ("join key overlap fraction", "ID pattern classification per column"),
            ("convert annotation table IDs to another namespace or strip/add versions",),
        ),
        ErrorTypeSpec(
            ErrorType.DESIGN_MISMATCHES_STATED_GOAL,
            "bulk_rnaseq_de",
            "The model design or contrast does not answer the question the analysis states: "
            "flipped contrast/reference level, a paired design analysed as unpaired, or the "
            "wrong factor tested.",
            Visibility.CODE_AND_DATA,
            (
                "README/notebook text vs design formula and contrast",
                "subject/donor column present in metadata but absent from design",
            ),
            ("swap contrast levels", "drop the subject term from a paired design"),
        ),
        ErrorTypeSpec(
            ErrorType.SC_NONRAW_INPUT,
            "scrna_preprocessing",
            "A step that requires raw UMI counts (normalize_total, HVG flavor='seurat_v3', scVI, "
            "doublet detection) receives normalized or log-transformed values.",
            Visibility.DATA,
            ("non-integer X", "max value < ~20", "normalization already applied in code"),
            ("replace .X with log1p(normalize_total(X)) before the step",),
        ),
        ErrorTypeSpec(
            ErrorType.SC_MITO_PATTERN_MISMATCH,
            "scrna_preprocessing",
            "Mitochondrial genes are selected with a prefix that does not match the species/"
            "annotation (e.g. 'MT-' on mouse 'mt-' genes), so mito QC filters nothing.",
            Visibility.CODE_AND_DATA,
            ("zero genes match the mito prefix", "pct_counts_mt identically 0"),
            ("change prefix case or gene naming",),
        ),
        ErrorTypeSpec(
            ErrorType.SC_DOUBLETS_UNFILTERED,
            "scrna_preprocessing",
            "No doublet detection/removal before clustering in droplet data.",
            Visibility.CODE_AND_DATA,
            ("absence of doublet step", "clusters co-expressing exclusive markers"),
            ("remove the doublet filtering step; add synthetic doublets",),
        ),
        ErrorTypeSpec(
            ErrorType.COORDINATE_OFF_BY_ONE,
            "intervals_variants",
            "0-based half-open (BED) and 1-based closed (VCF/GFF) coordinates are mixed without "
            "conversion.",
            Visibility.CODE_AND_DATA,
            (
                "reference-base mismatch rate",
                "overlap counts shift by one",
                "SNV interval length 0",
            ),
            ("drop or add a +/-1 conversion", "rewrite file in the other convention"),
        ),
        ErrorTypeSpec(
            ErrorType.GENOME_BUILD_MISMATCH,
            "intervals_variants",
            "Inputs from different genome builds (e.g. hg19 vs hg38) are combined.",
            Visibility.DATA,
            ("positions beyond contig length for a build", "known-locus coordinates", "headers"),
            ("lift one input to another build",),
        ),
        ErrorTypeSpec(
            ErrorType.CONTIG_NAMING_MISMATCH,
            "intervals_variants",
            "Contig naming styles differ between inputs ('chr1' vs '1'), so joins silently "
            "return empty or partial results.",
            Visibility.DATA,
            ("contig name sets have little overlap",),
            ("strip or add 'chr' prefix in one input",),
        ),
        ErrorTypeSpec(
            ErrorType.TRAIN_TEST_LEAKAGE,
            "genomic_ml",
            "Information leaks between train and test: overlapping/adjacent genomic regions or "
            "related samples split across sets, or preprocessing fit on all data.",
            Visibility.CODE_AND_DATA,
            ("interval overlap across splits", "kinship across splits", "fit before split"),
            ("random split instead of chromosome/group split", "fit scaler before split"),
        ),
        ErrorTypeSpec(
            ErrorType.IDENTIFIER_CORRUPTION,
            "any",
            "Identifiers or values are silently altered while a table is read, edited or "
            "written: gene symbols turned into dates by spreadsheet software (SEPT2 -> 2-Sep), "
            "IDs turned into numbers (scientific notation, lost leading zeros), or fields "
            "shifted by an unquoted delimiter. The analysis runs, but results are annotated "
            "with the wrong or unrecognizable names.",
            Visibility.DATA,
            (
                "feature IDs that parse as dates or scientific-notation numbers",
                "IDs absent from the reference annotation / other input tables",
                "rows with a different number of fields than the header",
            ),
            (
                "convert date-prone gene symbols to spreadsheet date strings",
                "convert date-prone gene symbols to ISO dates",
            ),
            implemented=True,
        ),
        ErrorTypeSpec(
            ErrorType.NOTEBOOK_STALE_STATE,
            "any",
            "A notebook's saved outputs come from hidden state: cells were run out of order, "
            "edited after running, or depend on a variable whose defining cell was deleted, "
            "so a fresh top-to-bottom run gives different results (or fails).",
            Visibility.CODE,
            (
                "non-monotonic execution counts",
                "name used before (or never) defined in top-to-bottom order",
                "saved outputs differ from a fresh re-run",
            ),
            ("reorder cells after execution", "delete a defining cell but keep its outputs"),
        ),
        ErrorTypeSpec(
            ErrorType.OTHER,
            "any",
            "A real scientific-validity problem not covered by the other categories.",
            Visibility.CODE_AND_DATA,
            (),
            (),
        ),
    ]
}


def describe_for_prompt(analysis_type: str | None = None) -> str:
    """Render taxonomy definitions for LLM prompts (identical across all LLM systems)."""
    lines = []
    for spec in TAXONOMY.values():
        if analysis_type and spec.analysis_type not in (analysis_type, "any"):
            continue
        lines.append(f"- {spec.id.value}: {spec.description}")
    return "\n".join(lines)
