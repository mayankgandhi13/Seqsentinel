"""Core data models shared by checks, the LLM layer and the benchmark."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ErrorType(StrEnum):
    """Error taxonomy IDs. See ``seqsentinel.taxonomy`` for definitions."""

    # Bulk RNA-seq differential expression
    NORMALIZED_INPUT_TO_COUNT_MODEL = "normalized_input_to_count_model"
    SAMPLE_LABEL_MISMATCH = "sample_label_mismatch"
    MISSING_MULTIPLE_TESTING = "missing_multiple_testing"
    BATCH_CONFOUNDED_OR_UNMODELED = "batch_confounded_or_unmodeled"
    GENE_ID_NAMESPACE_MISMATCH = "gene_id_namespace_mismatch"
    DESIGN_MISMATCHES_STATED_GOAL = "design_mismatches_stated_goal"
    # scRNA-seq preprocessing
    SC_NONRAW_INPUT = "sc_nonraw_input"
    SC_MITO_PATTERN_MISMATCH = "sc_mito_pattern_mismatch"
    SC_DOUBLETS_UNFILTERED = "sc_doublets_unfiltered"
    # Intervals / variants
    COORDINATE_OFF_BY_ONE = "coordinate_off_by_one"
    GENOME_BUILD_MISMATCH = "genome_build_mismatch"
    CONTIG_NAMING_MISMATCH = "contig_naming_mismatch"
    # Genomic ML
    TRAIN_TEST_LEAKAGE = "train_test_leakage"
    # Any analysis type: values silently altered by parsing / file handling
    IDENTIFIER_CORRUPTION = "identifier_corruption"
    NOTEBOOK_STALE_STATE = "notebook_stale_state"
    # Escape hatch for findings outside the taxonomy (counted as false alarms in scoring)
    OTHER = "other"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class Location(BaseModel):
    """Where a problem lives. ``file`` is relative to the analysis root."""

    model_config = ConfigDict(extra="forbid")

    file: str
    line: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    entity: str | None = Field(
        default=None, description="Optional data entity, e.g. a sample ID or column name."
    )


class Finding(BaseModel):
    """One reported problem. Produced by rules, data checks or an LLM."""

    model_config = ConfigDict(extra="forbid")

    error_type: ErrorType
    severity: Severity = Severity.WARNING
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    message: str
    evidence: list[str] = Field(default_factory=list)
    locations: list[Location] = Field(default_factory=list)
    suggested_fix: str | None = None
    source: str = Field(description="Producer ID, e.g. 'rule:R-MTC-001', 'data:D-CNT-001', 'llm'.")


class CheckReport(BaseModel):
    """Output of running a system on one analysis."""

    analysis: str
    system: str
    findings: list[Finding] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    wall_seconds: float = 0.0
    llm_calls: int = 0
    served_models: list[str] = Field(default_factory=list)
    error: str | None = None


# ---------------------------------------------------------------------------
# Benchmark ground truth
# ---------------------------------------------------------------------------


class Visibility(StrEnum):
    """Where evidence of an injected error exists."""

    CODE = "code"  # visible by reading code alone
    DATA = "data"  # code is textbook-correct; evidence is only in the data
    CODE_AND_DATA = "code_and_data"  # needs both (e.g. a code assumption contradicted by data)


class InjectedError(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error_type: ErrorType
    injector: str
    variant: str
    visibility: Visibility
    # A finding localizes correctly if it matches ANY acceptable location.
    acceptable_locations: list[Location]
    description: str
    params: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)


class Effect(BaseModel):
    """Measured consequence of the injection, from executing clean and buggy analyses."""

    ran_ok: bool
    error_message: str | None = None
    n_significant: int | None = None
    jaccard_vs_clean: float | None = None
    empirical_fdr: float | None = None
    clean_empirical_fdr: float | None = None
    recall_of_true_de: float | None = None
    # Significant features whose IDs do not exist in the clean data (annotation consequence)
    n_significant_unrecognized_ids: int | None = None
    # Among genes significant in both, share whose log2 fold change has the clean twin's sign
    lfc_sign_agreement_vs_clean: float | None = None

    @property
    def silent(self) -> bool:
        return self.ran_ok


class CaseLabel(BaseModel):
    """Hidden ground truth for one benchmark case (never shown to systems)."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    dataset_id: str
    analysis_type: str
    template: str
    split: str
    is_control: bool
    tags: list[str] = Field(default_factory=list)
    injected: list[InjectedError] = Field(default_factory=list)
    effect: Effect | None = None
