# 2. MVP scope (≈12 weeks), error taxonomy, bug-injection framework

## 2.1 Scope

**Analysis types (3):** bulk RNA-seq differential expression; scRNA-seq preprocessing up to
clustering; interval/variant manipulation (BED/VCF joins, overlaps, liftover).

**Languages.** Python is fully supported (AST provenance + rules + data checks + LLM). R scripts
and notebooks get data checks and the LLM layer from day one, because data checks do not
depend on the language and the LLM reads R. R *provenance* (which file reaches
`DESeqDataSetFromMatrix`) is a week-10+ stretch. **Out of scope:** Snakemake/Nextflow parsing
(biowarden covers the CLI level), Jupyter extension, CI hook. A thin MCP server is cheap
(the toolbox already exists) and can land in week 11 if the evaluation is on track.

**Error types (12 core + 3 stretch).** IDs match `seqsentinel.models.ErrorType`.

| # | ID | Analysis | Evidence lives in | Status |
|---|---|---|---|---|
| 1 | `normalized_input_to_count_model` | bulk DE | data | ✅ injected + detected (slice) |
| 2 | `sample_label_mismatch` | bulk DE | data | ✅ injected + detected (slice) |
| 3 | `missing_multiple_testing` | bulk DE | code | ✅ injected + detected (slice) |
| 4 | `batch_confounded_or_unmodeled` | bulk DE | code + data | ✅ injected + detected (slice v2) |
| 5 | `gene_id_namespace_mismatch` | bulk DE | code + data | planned |
| 6 | `design_mismatches_stated_goal` | bulk DE | prose + code (+ data) | ✅ injected (v2). Pairing dropped: detected by a rule. Flipped contrast: **no rule, the LLM test case** |
| 7 | `sc_nonraw_input` | scRNA | data | planned |
| 8 | `sc_mito_pattern_mismatch` | scRNA | code + data | planned |
| 9 | `coordinate_off_by_one` | intervals | code + data | planned |
| 10 | `genome_build_mismatch` | intervals | data | planned |
| 11 | `contig_naming_mismatch` | intervals | data | planned |
| 12 | `identifier_corruption` | any (slice: bulk DE) | data | ✅ injected + detected (slice v1) |
| S1 | `sc_doublets_unfiltered` | scRNA | code + data | stretch: ground truth is fuzzy |
| S2 | `train_test_leakage` | genomic ML | code + data | stretch: well covered for generic ML by Yang et al. 2022 |
| S3 | `notebook_stale_state` | any notebook | code (+ saved outputs) | stretch: out-of-order or deleted cells; Samuel & Mietchen 2024 measure how often notebooks fail to reproduce |

Why not more types: each type needs an injector, a detector, hard negatives and a
consequence metric. A dozen well-measured types beat twenty shallow ones.

**`identifier_corruption` (added in v1).** IDs or values silently changed while a file is
read, edited or written. The canonical case is spreadsheet software turning gene symbols
into dates (SEPT2 → `2-Sep`, MARCH1 → `1-Mar`). Ziemann et al. 2016 found this in about 20%
of papers with Excel gene lists, and Abeysooriya et al. 2021 found it still growing (about
30%). HGNC renamed these genes in 2020 (SEPTIN2, MARCHF1), but legacy symbols remain in older
annotation. Other members, still to be injected: IDs read as numbers (`2310009E13` →
`2.31E+19`, lost leading zeros) and column shifts from unquoted delimiters. Related types
kept separate because their evidence and fix differ: `gene_id_namespace_mismatch`,
`coordinate_off_by_one`, `genome_build_mismatch`. Consequence is measured as the number of
significant genes whose name no longer exists in the data (`n_significant_unrecognized_ids`).

Strandedness was dropped from the core list: it needs BAM-level data (too heavy for a
laptop benchmark) and biowarden already guards featureCounts/HTSeq strandedness.

## 2.2 Taxonomy design

Each type (`seqsentinel/taxonomy.py`) records: definition (shown verbatim to every LLM system,
so all systems get identical definitions), analysis type, **typical evidence location**
(code / data / code+data), detection signals, and injection strategies. Three axes are
recorded *per injected instance* rather than per type, because one type can be planted in
different ways:

* **visibility** — where evidence exists for this instance (a normalized matrix produced *in
  code* is code-visible; the same matrix loaded from disk is data-visible);
* **variant** — the concrete mutation (e.g. `cpm_rounded`, `mor_rounded`, `log2cpm_rounded`);
* **consequence** — measured by execution (below), not assumed.

Findings outside the taxonomy are allowed (`other`) but count as false alarms. That keeps
"report everything that looks odd" from being free.

## 2.3 Bug-injection framework

### Contract (`seqsentinel/bench/injectors.py`)
```
applicable(ctx, variant) -> bool        # skip, never fake, when a bug can't be planted
apply(ctx, variant, rng) -> InjectedError  # mutate files in place, return ground truth
```
`InjectedError` holds type, variant, visibility, **all acceptable locations** (for example, a
swapped sample can correctly be blamed on the count column *or* the metadata row), and
parameters.

### Mutation classes
1. **Data mutation, code fixed** (data-visible): rewrite an input file (normalize counts, swap
   sample columns, convert gene symbols to dates, lift coordinates to another build, strip
   `chr`).
2. **Code mutation, data fixed** (code-visible): AST-located single-token edits (`padj` →
   `pvalue`, drop a `- 1`, swap contrast levels). Located by AST, not template line numbers,
   so injectors work on any analysis that contains the pattern.
3. **Metadata mutation** (data-visible): change the sample sheet (reassign batches to align
   with condition, swap labels).
4. **Contract mutation** (code+data): code and data individually look fine but disagree
   (BED written 0-based, code adds +1 assuming 1-based input).

### Hygiene rules (tested in `tests/test_bench.py`)
* No lexical traces: no comments, no renamed variables, identical file names in clean and
  buggy twins.
* Labels live outside the case directory; case IDs are assigned after a seeded shuffle.
* Every case is deterministic from `(seed, spec)`; the build manifest records all specs.

### Consequence verification (`seqsentinel/bench/execute.py`)
Every clean and buggy analysis is executed on a private copy. Recorded: ran OK? (non-silent
crashes are excluded from the main metric), number of significant calls, Jaccard vs the clean
twin, empirical FDR and recall against simulation truth. **Proposal for the paper:** the
primary metric counts a bug as positive only if it is silent *and* consequential (for
example Jaccard < 0.8 or ΔFDR > 0.05). Inconsequential deviations are reported in a separate
"methodologically wrong but harmless here" column, where flagging them is neither rewarded
nor penalized. (Thresholds are a design choice to pre-register.)

### Controls and hard negatives
* One clean twin per dataset (prevalence knob: add more datasets with controls only).
* Hard negatives in the slice: raw counts with near-equal library sizes (fools naive
  "constant column sums ⇒ normalized"); a normalized matrix loaded *only* for a heatmap (fools
  "any normalized file ⇒ bug"); single-sex datasets (sex check must stay silent);
  `-log10(pvalue)` for a volcano plot (fools a naive raw-p-value rule); legacy symbols such as
  SEPT2/MARCH1 in clean data (fools "date-prone symbol ⇒ corrupted"); real dates in metadata
  columns (the ID check only reads the feature axis); a donor column with one sample per donor
  (fools "donor column not in design ⇒ pairing ignored"); datasets where the README calls
  condition **A** the treated group, so the correct contrast token is `A, B` in some clean
  analyses and `B, A` in others (fools "contrast must be B vs A"; tested); balanced batches
  without a batch effect in every clean analysis (fools "batch column not in design ⇒ bug").
  Each new type must ship at least one hard negative.

### Splits and overfitting control
* **Template-held-out:** rules may be tuned on dev templates only; test templates are written
  in a different style (template B: functions, TSV, samples-by-genes, `.query()` strings).
* **Dataset-held-out:** test datasets use different seeds and parameters.
* Before the paper: add **blinded templates** written by someone who has not seen the rules,
  and rewrite public tutorials rather than copying them verbatim, to limit memorization by
  the LLMs (public vignettes are almost certainly in their training data).

### v2 additions: design and batch types, realistic depth
* `design_mismatches_stated_goal`, two injectors:
  * `flipped_contrast`: swaps the contrast levels. The README fixes the direction ("positive
    log2 fold changes mean higher expression in treated samples"). Consequence: the same
    genes with every fold change reversed (sign agreement 0, Jaccard 1). The rules system has
    no rule for this on purpose, because the evidence is prose against code.
  * `paired_ignored`: drops `donor` from `~donor + condition` in paired datasets. Detected
    by D-DES-001: the donor column links samples across conditions and is absent from the
    design.
* `batch_confounded_or_unmodeled`, one injector with two variants:
  * `confounded`: batch follows condition, with a batch shift on 15% of genes. D-BAT-001,
    Cramér's V ≥ 0.8.
  * `unmodeled`: balanced batches with a strong shift on 30% of genes that the design
    ignores. D-BAT-002: fraction of genes whose condition-centred expression varies with batch
    beyond a within-condition permutation null. The threshold of 0.04 was tuned on the dev
    split only (clean max 0.022, unmodelled min 0.067).
  * Limitation: the clean twin has no batch effect, so the measured consequence mixes "batch
    effect exists" with "design ignores it". A fixed twin (`~batch + condition` on the same
    data) would isolate the design error. Planned.
* Realistic depth: datasets cycle through ~5M, ~20M and ~40M reads per sample (20k-gene
  transcriptome equivalent), and CPM is computed against the full transcriptome. See docs/01
  §1.5 for why this matters.

### Seeds: simulated and real (v3)
The negative-binomial simulator gives exact truth (DE genes), so FDR and recall can be
measured. Simulated data can still flatter detectors: its expression, dispersion and
correlation structure are cleaner than real data. v3 adds **real seeds**.

* **pasilla** (Brooks et al. 2011, *Genome Res*; the count table from the Bioconductor
  `pasilla` data package, LGPL). It has 7 *Drosophila* S2-DRSC samples: 4 untreated and 3
  pasilla knock-down. Library type is a real technical factor: single-read vs paired-end.
  `scripts/fetch_real_data.py` downloads two files from the Bioconductor GitHub mirror at a
  pinned commit and checks their sha256. `data/` is git-ignored.
* Conventions (`seqsentinel/bench/real.py`):
  * condition A = untreated, B = treated;
  * `batch` = library type;
  * one donor per sample;
  * no sex column (cell line), so sex-based checks must stay silent.
* The clean analysis uses `~batch + condition`, as the DESeq2 vignette does for these data.
* Variation per seed: the full data, one sample left out (S01 or S04; IDs renumbered), or
  seeded binomial read thinning to 25% or 50%. There are 3 seeds per template, so 6 seeds
  in total.
* **There is no DE truth**: `truth_known=False`, so FDR and recall are `None`. The
  consequence is measured only against the clean twin: Jaccard, fold-change sign agreement
  and renamed IDs.
* New injector `batch_term_dropped` removes `batch +` from the design. On real data the clean
  twin is `~batch + condition` on the *same* counts. This is the "fixed twin" the simulated
  `unmodeled` variant lacks: it isolates the design error from the existence of the batch
  effect.
* `sample_swap` on sex-less data has only sex-concordant pairs, so it is expected to be
  hard. `normalized_input_to_count_model` uses library-size CPM on real data. Real counts
  are already the whole transcriptome, so the 20k-gene correction does not apply.
* What real seeds test that simulation cannot:
  * false alarms on correct analyses of real data;
  * whether D-BAT-002, tuned on simulated dev data, transfers to a real technical factor.

Next: airway (human, paired by cell line), scanpy's PBMC data for scRNA, and small BED/VCF
slices for intervals.

### Fix correctness (planned)
A fix is correct if applying it and re-running reproduces the clean twin's output (Jaccard ≥
0.95 on significant calls). This is execution-based, so it can be scored without an LLM judge.

## 2.4 Metrics (implemented in `seqsentinel/bench/score.py`)
Per type: TP/FN/FP at case level, precision, recall, F1 with percentile-bootstrap 95% CIs
over cases; localization accuracy among TPs (file match; line ±2 for code; sample ID for
data); control false-alarm rate; recall by variant; cost (USD) and wall time per analysis.
All are reported at several confidence thresholds (precision–recall trade-off), per split.

## 2.5 Baselines (all share prompt, taxonomy text and output schema)
| System | Sees | Tools |
|---|---|---|
| `llm-plain` (a) | README + code inline; data file names only | none |
| `llm-code_agent` (b) | browses code/docs | list/read code |
| `rules` (c) | code + data | deterministic engine |
| `llm-hybrid` (d) | code + data | read files + data checks + provenance + rules-as-tool |
| `rules ∪ llm-plain` (cheap ablation) | — | union of (a) and (c) predictions, no extra calls |

The ablation tells us whether the agent adds anything beyond "run the rules and also ask an
LLM".

## 2.6 Twelve-week plan
| Weeks | Deliverable | Exit criterion |
|---|---|---|
| 1–2 ✅(slice) | scaffold, 6 types, bench build/execute/score, rules baseline, depth experiment | tests green, slice report |
| 2–3 | freeze `docs/04-preregistration.md`; run LLM baselines (a)(b)(d) on slice | first 4-system table |
| 3–5 | bulk DE types 4–6 (+hard negatives), real-data seeds, depth parameter | 6 bulk types, effects measured |
| 5–7 | scRNA types 7–8; interval types 9–11 | 11 types |
| 8 | blinded templates from a labmate; test split frozen | held-out set locked |
| 9–10 | full evaluation, 3 runs per LLM system for variance; cost curves | final tables with CIs |
| 10–11 | real-world audit pilot (50 GitHub notebooks, manual verification) | prevalence estimate with CI |
| 12 | paper + release (PyPI, benchmark on Zenodo, leaderboard script) | submission |
