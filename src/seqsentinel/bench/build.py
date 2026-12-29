"""Build a planted-bug benchmark.

Layout written to ``out_dir``::

    cases/<case_id>/...        what systems see (code, data, README) - no labels
    labels/<case_id>.json      CaseLabel (hidden ground truth + measured effect)
    truth/<dataset_id>.json    simulation truth (DE genes)
    manifest.json              build parameters and counts

Case IDs are assigned after a seeded shuffle, so IDs carry no information about labels.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from seqsentinel.bench.execute import effect_of, run_analysis
from seqsentinel.bench.injectors import INJECTORS, CaseContext
from seqsentinel.bench.real import real_dataset
from seqsentinel.bench.simulate import DatasetSpec, SimulatedDataset, median_of_ratios_normalize
from seqsentinel.bench.simulate import simulate as simulate_dataset
from seqsentinel.bench.templates import TEMPLATES, Template, render, render_readme
from seqsentinel.models import CaseLabel


def default_specs(n_per_template: int = 10, seed: int = 0) -> list[DatasetSpec]:
    rng = np.random.default_rng(seed)
    specs: list[DatasetSpec] = []
    for tname in TEMPLATES:
        for i in range(n_per_template):
            tags: list[str] = []
            single_sex = i % 5 == 1
            equal_lib = i % 5 == 2
            heatmap = i % 5 == 3
            if single_sex:
                tags.append("single_sex")
            if equal_lib:
                tags.append("hard_negative:equal_library_sizes")
            if heatmap:
                tags.append("hard_negative:normalized_file_for_heatmap")
            # deterministic (no RNG draws), so seeds of the other knobs stay as in v1
            paired = i % 5 in (0, 4)
            treated = "A" if i % 5 in (0, 3) else "B"
            depth = (1.0, 4.0, 8.0)[i % 3]  # ~5M, ~20M, ~40M reads on a 20k-gene transcriptome
            if paired:
                tags.append("paired")
            if treated == "A":
                tags.append("hard_negative:treated_label_is_A")
            tags.append(f"depth_scale:{depth:g}")
            specs.append(
                DatasetSpec(
                    dataset_id=f"{tname}{i:02d}",
                    seed=int(rng.integers(1_000_000)),
                    template=tname,
                    n_per_group=int(rng.choice([3, 4, 5, 6, 8])),
                    lfc_mean=float(rng.choice([0.8, 1.2, 1.6])),
                    sf_sdlog=0.03 if equal_lib else 0.35,
                    single_sex=single_sex,
                    heatmap_file=heatmap,
                    depth_scale=depth,
                    paired=paired,
                    treated_label=treated,
                    tags=tuple(tags),
                )
            )
    return specs


def make_dataset(spec: DatasetSpec, real_dir: Path | None) -> SimulatedDataset:
    if spec.source == "simulated":
        return simulate_dataset(spec)
    if real_dir is None:
        raise ValueError(f"{spec.dataset_id} needs real data; pass real_dir")
    return real_dataset(spec, real_dir)


def real_specs(n_per_template: int = 3, seed: int = 0) -> list[DatasetSpec]:
    """pasilla seeds per template: full data, one sample left out, fewer reads (thinned)."""
    variants: list[tuple[tuple[str, ...], float]] = [
        ((), 1.0),
        (("S01",), 1.0),
        ((), 0.25),
        (("S04",), 1.0),
        ((), 0.5),
    ]
    specs = []
    for ti, tname in enumerate(TEMPLATES):
        for i in range(n_per_template):
            drop, thin = variants[(i + 2 * ti) % len(variants)]
            tags = ["real:pasilla", "batch_in_design"]
            if thin < 1:
                tags.append(f"thinned:{thin:g}")
            if drop:
                tags.append("subset")
            specs.append(
                DatasetSpec(
                    dataset_id=f"{tname}R{i}",
                    seed=seed * 1000 + 17 * ti + i,
                    template=tname,
                    source="pasilla",
                    drop_samples=drop,
                    thin=thin,
                    batch_in_design=True,
                    tags=tuple(tags),
                )
            )
    return specs


def materialize_clean(root: Path, t: Template, ds: SimulatedDataset) -> None:
    root.mkdir(parents=True, exist_ok=True)
    sp = ds.spec
    control = "A" if sp.treated_label == "B" else "B"
    kw = dict(paired=sp.paired, batch=sp.batch_in_design)
    (root / t.code_file).write_text(
        render(t, sp.heatmap_file, **kw, treated=sp.treated_label, control=control)
    )
    (root / "README.md").write_text(
        render_readme(
            t, **kw, treated=sp.treated_label, control=control, columns=tuple(ds.metadata.columns)
        )
    )
    counts = ds.counts if t.counts_orientation == "genes_x_samples" else ds.counts.T
    cp = root / t.counts_file
    cp.parent.mkdir(parents=True, exist_ok=True)
    counts.to_csv(cp, sep="\t" if cp.suffix == ".tsv" else ",")
    ds.metadata.to_csv(root / t.metadata_file)
    if ds.spec.heatmap_file:
        norm = median_of_ratios_normalize(ds.counts).round(2)
        norm = norm if t.counts_orientation == "genes_x_samples" else norm.T
        np_ = root / t.normalized_file
        norm.to_csv(np_, sep="\t" if np_.suffix == ".tsv" else ",")


def build(
    out_dir: Path,
    specs: list[DatasetSpec] | None = None,
    *,
    execute: bool = False,
    seed: int = 0,
    real_dir: Path | None = None,
) -> list[CaseLabel]:
    specs = specs or default_specs(seed=seed)
    rng = np.random.default_rng(seed + 1)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    staging = out_dir / "_staging"
    planned: list[tuple[str, CaseLabel]] = []  # (staging dir name, label)

    for di, spec in enumerate(specs):
        t = TEMPLATES[spec.template]
        ds = make_dataset(spec, real_dir)
        truth_dir = out_dir / "truth"
        truth_dir.mkdir(parents=True, exist_ok=True)
        (truth_dir / f"{spec.dataset_id}.json").write_text(
            json.dumps(
                {
                    "spec": asdict(spec),
                    "de_genes": ds.de_genes if ds.truth_known else None,
                    "genes": [str(g) for g in ds.counts.index],
                }
            )
        )
        base_label: dict[str, Any] = dict(
            dataset_id=spec.dataset_id,
            analysis_type="bulk_rnaseq_de",
            template=t.name,
            split=t.split,
            tags=list(spec.tags),
        )
        clean_name = f"{spec.dataset_id}_clean"
        materialize_clean(staging / clean_name, t, ds)
        planned.append((clean_name, CaseLabel(case_id="", is_control=True, **base_label)))

        for inj in INJECTORS:
            # cycle variants across datasets; fall back to the next applicable variant
            order = [inj.variants[(di + k) % len(inj.variants)] for k in range(len(inj.variants))]
            name = f"{spec.dataset_id}_{inj.name}"
            case_root = staging / name
            materialize_clean(case_root, t, ds)
            ctx = CaseContext(case_root, t, ds)
            variant = next((v for v in order if inj.applicable(ctx, v)), None)
            if variant is None:
                shutil.rmtree(case_root)
                continue
            err = inj.apply(ctx, variant, rng)
            planned.append(
                (name, CaseLabel(case_id="", is_control=False, injected=[err], **base_label))
            )

    perm = rng.permutation(len(planned))
    labels: list[CaseLabel] = []
    (out_dir / "cases").mkdir(parents=True, exist_ok=True)
    (out_dir / "labels").mkdir(parents=True, exist_ok=True)
    for new_idx, pi in enumerate(perm):
        name, label = planned[int(pi)]
        label.case_id = f"case_{new_idx + 1:04d}"
        shutil.move(str(staging / name), str(out_dir / "cases" / label.case_id))
        labels.append(label)
    shutil.rmtree(staging, ignore_errors=True)

    if execute:
        attach_effects(out_dir, labels)
    for lab in labels:
        (out_dir / "labels" / f"{lab.case_id}.json").write_text(lab.model_dump_json(indent=2))
    manifest = {
        "seed": seed,
        "n_cases": len(labels),
        "n_controls": sum(lab.is_control for lab in labels),
        "executed": execute,
        "specs": [asdict(s) for s in specs],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return sorted(labels, key=lambda lab: lab.case_id)


def attach_effects(out_dir: Path, labels: list[CaseLabel]) -> None:
    by_ds: dict[str, list[CaseLabel]] = {}
    for lab in labels:
        by_ds.setdefault(lab.dataset_id, []).append(lab)
    for ds_id, labs in by_ds.items():
        tj = json.loads((out_dir / "truth" / f"{ds_id}.json").read_text())
        truth = None if tj["de_genes"] is None else set(tj["de_genes"])
        universe = set(tj["genes"])
        code_file = TEMPLATES[labs[0].template].code_file
        clean = next(lab for lab in labs if lab.is_control)
        clean_run = run_analysis(out_dir / "cases" / clean.case_id, code_file)
        clean.effect = effect_of(clean_run, None, truth, universe)
        for lab in labs:
            if lab is clean:
                continue
            run = run_analysis(out_dir / "cases" / lab.case_id, code_file)
            lab.effect = effect_of(run, clean_run if clean_run.ok else None, truth, universe)
