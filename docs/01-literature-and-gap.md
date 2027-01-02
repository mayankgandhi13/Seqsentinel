# 1. Prior work, the gap, and how to narrow the project

Searched December 2026. **Verification level is marked for every item.** "Read" means I read
the paper/README text myself; "summary" means I only saw a search-engine summary and have
not checked the primary source — verify before citing.

## 1.1 Closest prior work (direct competitors)

| Work | What it does | Overlap with SeqSentinel | Verified |
|---|---|---|---|
| **[BioSciReview-Bench](https://aclanthology.org/2026.realm-1.65/)** (Qiu, REALM @ EMNLP 2026; [code](https://github.com/qchiujunhao/BioSciReview-Bench)) | 200 synthetic snippets = 100 correct/buggy pairs, Python+R, 5 domains (incl. bulk RNA-seq DE, scRNA-seq, variant calling, statistical genomics), 6 silent-bug categories: B1 normalization/transform, B2 wrong test, B3 missing/incorrect MTC, B4 sample mismatch/label swap/merge error, B5 train/test leakage, B6 filtering/QC thresholds. Evaluates Codex and Claude Code reviewers. Detection F1 0.94–0.99; localization (±3 lines) F1 0.92–0.98; full diagnosis (detect+line+category) F1 0.74–0.89. | **Very high for the "plain LLM review of code" baseline.** It largely answers "can frontier agents spot code-visible silent bugs?" — yes, near-saturated. | Read (paper PDF) |
| **[biowarden](https://github.com/BrianP2002/biowarden)** (v0.0.1, Apache-2.0) | Pre-run, rule-based guard on *CLI tool calls* by agents (PATH shims + MCP server). 108 rules across alignment, quantification, variants, intervals/liftover, single-cell (scanpy/anndata), etc.; T1 rules read the input files (e.g. BED read as 1-based, Phred+64, log matrix treated as counts, strandedness). Benchmark: 105 task families with clean/faulted twins; reports silent-wrong-answer rate of 3 agents dropping from 38–73% to 1–15% with the guard (pre-registered). | **High for layers 1–2 in CLI pipelines**, including data-state checks. Different unit (tool call, not analysis), different metric (agent outcome, not detector P/R), no LLM reasoning over the stated goal. | Read (README); results are self-reported |
| **[RBioBench](https://arxiv.org/abs/2612.02482)** (arXiv 2612.02482) | 296 Bioconductor/Pharmaverse R generation tasks with hidden reference outputs; separates interface errors from silent errors. Agents with execution feedback reach ≤82.4% pass, yet ~25% of their error-free runs give wrong outputs. | Motivation evidence (silent errors are common in agent-written R). A verifier against references, not a detector of error *types*. | Read (abstract) |

## 1.2 Agent benchmarks and agent systems (context, not competitors)

* **[BixBench](https://arxiv.org/abs/2503.00096)** (arXiv 2503.00096): 53 analysis scenarios, 296 open-answer questions; frontier
  agents ~21% accuracy in the open-answer setting. *Summary.*
* **LAB-Bench**, **BioCoder**: multiple-choice biology skills and bioinformatics code
  generation; neither measures detection of silent analysis errors. *Summary (known to me; not re-checked).*
* **[BioAgent Bench](https://arxiv.org/abs/2601.21800)** (arXiv 2601.21800): includes corrupted-input / decoy-file robustness
  tests (do agents halt on bad inputs?). Closest to our "data-visible" angle among agent
  benchmarks. *Summary — read this paper in full before writing related work.*
* "[Evaluating Agentic Bioinformatics through Function, Evidence, and Validation](https://arxiv.org/abs/2607.27556)"
  (arXiv 2607.27556), "[Silent Failures in Agent–Tool Interaction: an audit of ToolUniverse](https://arxiv.org/abs/2609.26836)"
  (arXiv 2609.26836), [GenoMAS](https://arxiv.org/abs/2507.21035) (arXiv 2507.21035),
  [DISCERN](https://arxiv.org/abs/2609.33357) (arXiv 2609.33357; has a batch-confounding task). *Summary only.*
* I did not search BioDiscoveryAgent specifically; do not cite it from this document.

## 1.3 Adjacent: reproducibility and static analysis of scientific code

* Samuel & Mietchen, *GigaScience* 2024 ([doi 10.1093/gigascience/giad113](https://doi.org/10.1093/gigascience/giad113); preprint [arXiv 2209.04308](https://arxiv.org/abs/2209.04308)): 27,271 notebooks
  from PubMed Central-linked repos; of re-run Python notebooks, 1,203 ran without error and
  879 reproduced original results. Measures *executability/reproducibility*, not validity. *Summary.*
* Yang, Brower-Sinning, Lewis, Kästner, ASE 2022 ([arXiv 2209.03345](https://arxiv.org/abs/2209.03345)): static data-flow analysis for ML
  data leakage in notebooks; leakage flagged in ~30% of >100k notebooks. NBLyzer (Microsoft)
  is a related notebook static-analysis framework. **This is the methodological template
  for our provenance analysis and for the stretch "audit real notebooks" study.** *Summary.*
* Data-side detectors that already exist and should be reused or cited rather than
  reinvented: genome-build prediction for track files (Kanduri et al., *Genome Biology* 2017),
  `check_build` (Rust, VCF vs hg19/hg38 references), Crosscheck (LD-based sample-swap
  detection), proMODMatcher (multi-omics sample matching), and widely used tools I did not
  re-check here (RSeQC `infer_experiment` / `how_are_we_stranded_here` for strandedness,
  scDblFinder/Scrublet for doublets, SoupX/CellBender for ambient RNA). *Summary / prior knowledge.*
* Spreadsheet corruption of gene names (motivates `identifier_corruption`): Ziemann, Eren &
  El-Osta, *Genome Biology* 2016 ([doi 10.1186/s13059-016-1044-7](https://doi.org/10.1186/s13059-016-1044-7)):
  about 20% of papers with supplementary Excel gene lists contained converted names (SEPT2 →
  2-Sep). Abeysooriya et al., *PLoS Comput Biol* 2021 ([doi 10.1371/journal.pcbi.1008984](https://doi.org/10.1371/journal.pcbi.1008984)):
  still rising (about 30%), despite HGNC's 2020 renaming. *DOIs resolved; figures from prior
  knowledge, re-check the exact percentages before citing.*

## 1.4 Honest assessment

1. **"An LLM reviews analysis code for silent errors" is no longer novel**, and on
   code-visible bugs it is near ceiling (BioSciReview-Bench). Your hypothesis "the hybrid
   clearly beats a plain LLM" will *not* hold for code-visible types; expect a tie. Keep that
   comparison as a sanity check, not as the headline.
2. **"Rules that read input files to catch silent errors" is partly done** for CLI pipelines
   (biowarden). Snakemake/Nextflow parsing would put you head-to-head with it at its own
   level, where it already has 108 rules. Drop workflow parsing from the MVP.
3. **What is still open** (and what our first slice already starts to show):
   * **Data-visible and code-data errors in whole analyses.** The code is textbook-correct;
     the evidence lives only in the data (normalized counts, swapped samples,
     confounded batch, wrong build), or in a mismatch between the code's assumptions and the
     data. BioSciReview gives agents code snippets only; biowarden checks tool calls, not
     scripts/notebooks.
   * **Consequence-verified planted bugs.** No benchmark we found executes each buggy
     analysis next to its clean twin and records whether the bug is silent *and* how much
     it changes the conclusions. Our slice shows why this matters: some textbook "errors"
     barely change results (see §1.5).
   * **Realistic prevalence and hard negatives.** BioSciReview is 50% buggy and tells the
     reviewer the six categories; precision at realistic prevalence, on code that *looks*
     suspicious but is correct, is unmeasured.
   * **A controlled comparison of information access** (code only → code + data → code +
     data + checks as tools), holding prompt and model fixed. This isolates *why* a system
     succeeds.
   * **Goal-vs-design mismatches** (flipped contrast, ignored pairing) — the one place where
     an LLM reading prose against code has a structural advantage over rules.

## 1.5 Evidence from our first slice that sharpens the claims

From `results/slice_v0_rules.md` (simulated bulk DE, 80 cases, 20 controls). v1
(`results/slice_v1_rules.md`, 100 cases) adds `identifier_corruption` and leaves these
conclusions unchanged:

* Rules alone reach precision = recall = 1.0 on `missing_multiple_testing` and
  `normalized_input_to_count_model`, on both the dev template and the held-out template.
  **These two types are too easy as currently injected**; they cannot show LLM value.
* **Rounded normalized counts: harmless or not depends on which normalization and on depth.**
  In v0/v1, rounded CPM and rounded median-of-ratios changed the significant-gene set very
  little (median Jaccard 0.95 and 0.98). I predicted that at realistic depth CPM rounding would
  hurt. **Measured since (`scripts/depth_experiment.py`, `results/depth_experiment.csv`,
  figure 08):**

  | reads/sample (20k-gene transcriptome) | raw recall | rounded CPM recall (Jaccard vs raw) | rounded median-of-ratios (Jaccard) |
  |---|---|---|---|
  | ~0.9M | 0.41 | 0.41 (0.96) | 0.41 (0.96) |
  | ~3.7M | 0.57 | 0.36 (0.57) | 0.57 (0.99) |
  | ~15M | 0.65 | 0.34 (0.48) | 0.65 (0.99) |
  | ~37M | 0.67 | 0.36 (0.48) | 0.67 (0.99) |

  Rounded CPM loses about half of the true hits from ~4M reads on. Deeper sequencing doesn't
  help, because CPM caps every gene at ~50 per million. Rounded median-of-ratios stays on the
  count scale and is harmless at every depth, so that half of my prediction was wrong.

  **Correction to v0/v1:** the old "~0.3M reads/sample" label was misleading. The simulation
  has 1,500 genes, and per gene its coverage matches ~5M reads on a real transcriptome. Its
  CPM was computed over 1,500 genes (~667 per gene instead of ~50), which made the CPM bug look
  much milder than it is. v2 computes CPM against a 20k-gene transcriptome
  (`transcriptome_cpm`) and mixes depths of ~5M, ~20M and ~40M reads.

  **Open question, narrowed:** the *correct* pipeline's empirical FDR is above the
  nominal 5% (median 0.069 in v2; ~0.10 at 15–37M reads). `scripts/null_calibration.py`
  shows why. With no truly DE genes, pydeseq2's p-values are too small in the tail: the share
  below 0.001 is 1.8× the expected rate at ~5M reads and 2.7× at ~47M (~15,000 null genes
  per depth, 4 vs 4 samples). The excess is concentrated in highly expressed genes. Sex genes
  are not the cause.

  **It is not pydeseq2** (`results/r_crosscheck.md`). R DESeq2 1.42.0, run on the same counts,
  gives the same excess: 1.83× vs 1.83× at ~5M reads, and 2.75× vs 2.68× at ~47M. On the 20
  simulated clean controls it also gives the same FDR (median 0.069 for both tools).
  **Still unknown is whether this is a simulator artefact or DESeq2's own method** at small n:
  * simulator: dispersions lie exactly on the trend, with no gene-to-gene scatter;
  * method: the Wald test treats each estimated dispersion as if it were known.

  **Real-data check: inconclusive, for both tools** (`scripts/real_null_check.py`). The test
  splits pasilla's 4 untreated samples 2 vs 2, with library type balanced, so no gene is truly
  DE. The two possible splits disagree:
  * the share of p < 0.001 is 0.0× expected on one split and 2.7× on the other (4.5× among
    highly expressed genes); R gives 0.0× and 2.4×;
  * with 4 samples there is only 1 residual degree of freedom, and pydeseq2 itself warns
    that its dispersion prior is poorly estimated there.

  Next step: add realistic dispersion scatter to the simulated null and re-run the
  calibration. If the excess disappears, the simulator is the cause. Until then, report FDR
  effects relative to the clean twin, not as absolute calibration claims.

  **Ground truth has to include consequence, or the benchmark rewards flagging harmless
  deviations.**
* Swapping one pair of samples across conditions is catastrophic at n=3–8 per group
  (recall of true DE genes 0.64 → ~0.08), and sex-concordant swaps are caught only by a weak
  correlation heuristic that also alarms on 20–30% of clean controls. No amount of code
  reading can find this; it needs data (and ideally genotypes).

## 1.6 Recommended narrowing

> **SeqSentinel: detecting *data-visible* silent errors in genomics analyses, evaluated on a
> consequence-verified planted-bug benchmark.**

* Unit: a script or notebook plus its input files (not CLI tool calls, not workflow DAGs).
* Headline comparison: code-only LLM vs data-aware rules vs data-aware LLM agent, stratified
  by **where the evidence lives** (code / data / both), on consequential bugs, at realistic
  prevalence with hard negatives.
* Position against BioSciReview-Bench (code-visible, snippet-level) and biowarden
  (CLI-level guard) explicitly; reuse their category names where they overlap so results
  are comparable.

## 1.7 Links (checked December 2026)

arXiv IDs were checked against the arXiv API (titles match). The ACL Anthology page and the
GitHub repositories were opened. The DOIs resolve to the named journals.

| Source | Link |
|---|---|
| BioSciReview-Bench (paper / code) | https://aclanthology.org/2026.realm-1.65/ · https://github.com/qchiujunhao/BioSciReview-Bench |
| biowarden | https://github.com/BrianP2002/biowarden |
| RBioBench | https://arxiv.org/abs/2612.02482 |
| BixBench | https://arxiv.org/abs/2503.00096 |
| BioAgent Bench | https://arxiv.org/abs/2601.21800 |
| Evaluating Agentic Bioinformatics (Function, Evidence, Validation) | https://arxiv.org/abs/2607.27556 |
| Silent Failures in Agent–Tool Interaction (ToolUniverse audit) | https://arxiv.org/abs/2609.26836 |
| GenoMAS | https://arxiv.org/abs/2507.21035 |
| DISCERN | https://arxiv.org/abs/2609.33357 |
| Samuel & Mietchen 2024 (notebook reproducibility) | https://doi.org/10.1093/gigascience/giad113 |
| Yang et al. 2022 (leakage static analysis) | https://arxiv.org/abs/2209.03345 |
| Ziemann et al. 2016 (gene names → dates) | https://doi.org/10.1186/s13059-016-1044-7 |
| Abeysooriya et al. 2021 (gene names → dates, follow-up) | https://doi.org/10.1371/journal.pcbi.1008984 |

Tip for anyone searching: use the exact name in quotes (`"BioSciReview-Bench"`). A search
for "bio sci review bench" returns unrelated benchmarks with similar names.
