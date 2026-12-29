"""Seeded negative-binomial simulator for bulk RNA-seq with known DE genes.

Simulation gives exact ground truth (which genes are DE), so the *consequence* of each
injected bug can be measured (empirical FDR, recall). It is a stand-in for real datasets,
not a replacement: real public datasets (airway, pasilla, ...) are the next step.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SEX_GENES_F = ["XIST"]
SEX_GENES_M = ["RPS4Y1", "DDX3Y", "KDM5D", "UTY", "EIF1AY"]
# Legacy HGNC symbols that spreadsheet software converts to dates (Ziemann et al. 2016,
# Genome Biology 17:177). HGNC renamed them in 2020 (SEPTIN*, MARCHF*, DELEC1), but they are
# still common in older annotation and in public datasets, so clean data may contain them.
DATE_PRONE_SYMBOLS = (
    [f"SEPT{i}" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14)]
    + [f"MARCH{i}" for i in range(1, 12)]
    + ["DEC1"]
)


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    seed: int
    template: str
    n_per_group: int = 6
    n_genes: int = 1500
    frac_de: float = 0.1
    lfc_mean: float = 1.2
    sf_sdlog: float = 0.35  # library size variation (natural-log SD of size factors)
    single_sex: bool = False
    heatmap_file: bool = False  # hard negative: a normalized matrix used only for a heatmap
    # Sequencing depth multiplier. The simulated genes stand for a random subset of a
    # TRANSCRIPTOME_GENES-gene transcriptome, so what matters is reads per gene: at 1.0 the
    # mean is ~235 reads/gene, i.e. ~5M reads on a 20k-gene transcriptome (~20M at 4.0).
    depth_scale: float = 1.0
    # Paired design: each donor gives one control and one treated sample; donor effects are
    # gene-specific (log-normal, SD subject_sdlog) and must be modelled to recover power.
    paired: bool = False
    subject_sdlog: float = 0.5
    # Which condition label the README calls "treated". Simulated DE is always B relative to
    # A; with treated_label="A" the correct contrast is A vs B (a hard negative for rules that
    # assume a fixed reference level).
    treated_label: str = "B"
    # Clean design includes the batch factor ("~batch + condition"), as the DESeq2 vignette
    # does for pasilla's library type.
    batch_in_design: bool = False
    # Real seeds: "simulated" or a real dataset name (see bench/real.py)
    source: str = "simulated"
    drop_samples: tuple[str, ...] = ()
    thin: float = 1.0  # binomial read thinning for real seeds
    tags: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class SimulatedDataset:
    spec: DatasetSpec
    counts: pd.DataFrame  # genes x samples, int
    metadata: pd.DataFrame  # index = sample_id; columns condition, sex, batch
    de_genes: list[str]
    truth_known: bool = True  # False for real data: no DE ground truth


def simulate(spec: DatasetSpec) -> SimulatedDataset:
    rng = np.random.default_rng(spec.seed)
    n = 2 * spec.n_per_group
    samples = [f"S{i + 1:02d}" for i in range(n)]
    condition = np.array(["A"] * spec.n_per_group + ["B"] * spec.n_per_group)
    if spec.paired:
        donors = np.array([f"D{i + 1:02d}" for i in range(spec.n_per_group)] * 2)
    else:
        donors = np.array([f"D{i + 1:02d}" for i in range(n)])
    if spec.single_sex:
        sex = np.array(["F"] * n)
    elif spec.paired:  # sex is a donor property; separate RNG keeps unpaired draws unchanged
        drng = np.random.default_rng(spec.seed + 104_729)
        lab = np.array(["F", "M"] * ((spec.n_per_group + 1) // 2))[: spec.n_per_group]
        sex = np.tile(drng.permutation(lab), 2)
    else:
        sex = np.empty(n, dtype=object)
        for g in ("A", "B"):
            idx = np.where(condition == g)[0]
            lab = np.array(["F", "M"] * ((len(idx) + 1) // 2))[: len(idx)]
            sex[idx] = rng.permutation(lab)
    batch = np.empty(n, dtype=object)
    for g in ("A", "B"):  # balanced batches within condition (no confounding)
        idx = np.where(condition == g)[0]
        lab = np.array(["b1", "b2"] * ((len(idx) + 1) // 2))[: len(idx)]
        batch[idx] = rng.permutation(lab)

    n_auto = spec.n_genes - len(SEX_GENES_F) - len(SEX_GENES_M)
    genes = [f"GENE{i + 1:05d}" for i in range(n_auto)]
    # Deterministic positions (no RNG draws), so counts are identical to the unnamed version.
    step = max(1, n_auto // len(DATE_PRONE_SYMBOLS))
    for k, sym in enumerate(DATE_PRONE_SYMBOLS):
        if k * step + 3 < n_auto:
            genes[k * step + 3] = sym
    base = np.exp(rng.normal(4.0, 1.6, n_auto))
    disp = 0.04 + 1.5 / base
    lfc = np.zeros(n_auto)
    n_de = round(spec.frac_de * n_auto)
    de_idx = rng.choice(n_auto, n_de, replace=False)
    lfc[de_idx] = rng.choice([-1, 1], n_de) * np.abs(rng.normal(spec.lfc_mean, 0.5, n_de))

    sf = np.exp(rng.normal(0.0, spec.sf_sdlog, n))
    mu = base[:, None] * sf[None, :] * np.where(condition == "B", 2.0 ** lfc[:, None], 1.0)
    mu = mu * spec.depth_scale
    if spec.paired:
        srng = np.random.default_rng(spec.seed + 7919)
        donor_ids = sorted(set(donors))
        eff = np.exp(srng.normal(0.0, spec.subject_sdlog, (n_auto, len(donor_ids))))
        col = np.array([donor_ids.index(d) for d in donors])
        mu = mu * eff[:, col]
    shape = 1.0 / disp[:, None]
    counts = rng.poisson(rng.gamma(shape, mu / shape))

    # sex-linked genes
    is_m = (sex == "M").astype(float)
    sex_rows = []
    for _ in SEX_GENES_F:
        m = sf * spec.depth_scale * np.where(is_m > 0, 0.5, 400.0)
        sex_rows.append(rng.poisson(rng.gamma(10.0, m / 10.0)))
    for _ in SEX_GENES_M:
        m = sf * spec.depth_scale * np.where(is_m > 0, 150.0, 0.2)
        sex_rows.append(rng.poisson(rng.gamma(10.0, m / 10.0)))
    all_counts = np.vstack([counts, np.array(sex_rows)])
    df = pd.DataFrame(
        all_counts.astype(np.int64),
        index=genes + SEX_GENES_F + SEX_GENES_M,
        columns=samples,
    )
    df.index.name = "gene_id"
    meta = pd.DataFrame(
        {"condition": condition, "donor": donors, "sex": sex, "batch": batch},
        index=pd.Index(samples, name="sample_id"),
    )
    return SimulatedDataset(spec, df, meta, [genes[i] for i in sorted(de_idx)])


def median_of_ratios_normalize(counts: pd.DataFrame) -> pd.DataFrame:
    """genes x samples -> counts / size factors (DESeq2-style)."""
    pos = (counts > 0).all(axis=1)
    logm = np.log(counts[pos].to_numpy(dtype=float))
    sf = np.exp(np.median(logm - logm.mean(axis=1, keepdims=True), axis=0))
    return counts.div(pd.Series(sf, index=counts.columns), axis=1)


def cpm(counts: pd.DataFrame) -> pd.DataFrame:
    """CPM relative to the genes in the table."""
    return counts.div(counts.sum(axis=0), axis=1) * 1e6


TRANSCRIPTOME_GENES = 20_000


def transcriptome_cpm(
    counts: pd.DataFrame, n_transcriptome: int = TRANSCRIPTOME_GENES
) -> pd.DataFrame:
    """CPM as a pipeline would compute it on the full transcriptome.

    The simulated genes are a subset of ``n_transcriptome`` genes with similar expression, so
    the full library is about ``n_transcriptome / n_genes`` times the subset's library. Using
    subset CPM instead would give ~1e6/1500 per gene instead of ~1e6/20000, and would make
    the CPM bug look far milder than it is in real data.
    """
    return cpm(counts) * (counts.shape[0] / n_transcriptome)


def equivalent_library_size(
    counts: pd.DataFrame, n_transcriptome: int = TRANSCRIPTOME_GENES
) -> pd.Series:
    """Reads per sample on the full transcriptome that the simulated subset corresponds to."""
    return counts.sum(axis=0) * (n_transcriptome / counts.shape[0])
