"""Generate the explanatory figures in docs/figures/.

Usage:
    python scripts/make_figures.py [benchmarks/bulk_de_v3] [results/rules_v3.jsonl]

Data figures read the benchmark labels (measured effects), the case files, and the
rules-system predictions. Diagram figures are drawn from fixed content.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from seqsentinel.bench.score import load_labels, load_predictions, score
from seqsentinel.bench.templates import TEMPLATES
from seqsentinel.checks.data import (
    as_feature_by_sample,
    count_matrix_state,
    read_table,
    sex_concordance,
)

# ---- palette (reference categorical slots 1-6 + neutral; light mode) -------------------
SURFACE = "#ffffff"
TEXT = "#191919"
TEXT2 = "#666666"
GRID = "#e6e6e6"
BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
MAGENTA, GREEN = "#ee7fac", "#008a17"
NEUTRAL = "#9c9c9c"
BLUE_LIGHT, BLUE_PALE = "#84b9f3", "#cce3fd"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "text.color": TEXT,
        "axes.labelcolor": TEXT2,
        "axes.edgecolor": GRID,
        "axes.linewidth": 1,
        "xtick.color": TEXT2,
        "ytick.color": TEXT2,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 1,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
    }
)

OUT = Path("docs/figures")


def _title(fig: plt.Figure, title: str, subtitle: str) -> None:
    fig.text(0.01, 1.04, title, fontsize=15, fontweight="bold", color=TEXT, ha="left")
    fig.text(0.01, 1.0, subtitle, fontsize=10, color=TEXT2, ha="left")


# =======================================================================================
# Diagrams
# =======================================================================================


def _box(ax, x, y, w, h, text, *, fill=SURFACE, edge=GRID, bold=False, size=9, color=TEXT):  # type: ignore[no-untyped-def]
    ax.add_patch(
        FancyBboxPatch(
            (x - w / 2, y - h / 2),
            w,
            h,
            boxstyle="round,pad=0.01,rounding_size=0.015",
            facecolor=fill,
            edgecolor=edge,
            linewidth=1.2,
        )
    )
    ax.text(
        x,
        y,
        text,
        ha="center",
        va="center",
        fontsize=size,
        color=color,
        fontweight="bold" if bold else "normal",
        linespacing=1.35,
    )


def _arrow(ax, p, q, *, color=TEXT2, dashed=False, rad=0.0):  # type: ignore[no-untyped-def]
    ax.add_patch(
        FancyArrowPatch(
            p,
            q,
            arrowstyle="-|>",
            mutation_scale=11,
            color=color,
            linewidth=1.3,
            linestyle=(0, (4, 3)) if dashed else "-",
            connectionstyle=f"arc3,rad={rad}",
            shrinkA=2,
            shrinkB=2,
        )
    )


def fig_mindmap() -> None:
    fig, ax = plt.subplots(figsize=(15, 10))
    ax.set_xlim(-1.55, 1.55)
    ax.set_ylim(-1.0, 0.8)
    ax.axis("off")
    fig.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.01)
    _box(
        ax,
        0,
        0,
        0.6,
        0.2,
        "SeqSentinel\nfinds silent errors\nin genomics analyses",
        fill=BLUE,
        edge=BLUE,
        bold=True,
        size=12,
        color="white",
    )

    branches = [
        (
            "THE PROBLEM",
            90,
            [
                "Code runs, output looks fine,",
                "conclusion is wrong",
                "• normalized counts fed to DESeq2",
                "• samples swapped / mislabeled",
                "• raw p-values, no FDR correction",
                "• gene names turned into dates",
                "• contrast flipped vs the stated goal",
                "• hg19 vs hg38, 0- vs 1-based",
            ],
        ),
        (
            "HOW IT CHECKS\n(3 layers)",
            30,
            [
                "1  Code checks: trace which file",
                "    reaches which model; pattern rules",
                "2  Data checks: raw vs normalized,",
                "    sex genes vs metadata, outliers",
                "3  LLM agent: reads goal + code,",
                "    runs checks as tools, explains fix",
            ],
        ),
        (
            "THE BENCHMARK",
            -30,
            [
                "• simulate data with known truth",
                "• plant one bug per copy (injectors)",
                "• run clean + buggy twin",
                "   → is it silent? how much harm?",
                "• score: precision, recall,",
                "   location, false alarms, cost",
            ],
        ),
        (
            "WHAT IT IS\nCOMPARED WITH",
            -90,
            [
                "a  plain LLM reads the code",
                "b  LLM agent that browses code",
                "c  rules only (no LLM)",
                "d  hybrid: LLM + data + checks",
            ],
        ),
        (
            "FIRST RESULTS\n(184 cases)",
            -150,
            [
                "• rules catch raw-p, normalized counts,",
                "   genes→dates, batch, dropped pairing",
                "• rules miss every flipped contrast",
                "   (needs the README): LLM test case",
                "• rounded CPM loses ~half the hits",
                "   at real depth; rounded DESeq2-",
                "   normalized counts are harmless",
                "• same-sex swaps: weak signal only",
                "• 36 real-data cases (pasilla): 0 false",
                "   alarms, same bugs caught as simulated",
            ],
        ),
        (
            "WHY IT'S NEW",
            150,
            [
                "• code-visible bugs: LLMs already",
                "   ~0.95 F1 (BioSciReview-Bench)",
                "• CLI tool-call guard exists",
                "   (biowarden)",
                "• open: bugs visible only in the",
                "   DATA + benchmark that measures harm",
            ],
        ),
    ]
    for label, ang, leaves in branches:
        a = np.deg2rad(ang)
        bx, by = 0.62 * np.cos(a) * 1.25, 0.52 * np.sin(a) * 1.15
        _arrow(ax, (0.3 * np.cos(a), 0.1 * np.sin(a)), (bx * 0.86, by * 0.86), color=NEUTRAL)
        emph = label.startswith("FIRST RESULTS")
        _box(
            ax,
            bx,
            by,
            0.42,
            0.13,
            label,
            fill=BLUE_PALE if not emph else "#fde3d4",
            edge=BLUE_LIGHT if not emph else ORANGE,
            bold=True,
            size=10,
        )
        lx = bx + (0.0 if abs(np.cos(a)) < 0.3 else 0.26 * np.sign(np.cos(a)))
        ha = "center" if abs(np.cos(a)) < 0.3 else ("left" if np.cos(a) > 0 else "right")
        ly = by + (0.1 if np.sin(a) > 0.5 else -0.1 if np.sin(a) < -0.5 else 0.0)
        va = "bottom" if np.sin(a) > 0.5 else "top" if np.sin(a) < -0.5 else "center"
        if ha != "center":
            lx = bx + 0.23 * np.sign(np.cos(a))
        ax.text(lx, ly, "\n".join(leaves), ha=ha, va=va, fontsize=9.5, color=TEXT, linespacing=1.45)
    _title(
        fig,
        "SeqSentinel at a glance",
        "What problem it solves, how it works, how it is evaluated, and what we found so far",
    )
    fig.savefig(OUT / "01_project_mindmap.png")
    plt.close(fig)


def fig_flow() -> None:
    fig, ax = plt.subplots(figsize=(16, 9.5))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 9.3)
    ax.axis("off")
    fig.subplots_adjust(left=0.0, right=1.0, top=0.94, bottom=0.0)

    # lane backgrounds
    for y0, h, name in [
        (5.2, 4.0, "A · CHECKING ONE ANALYSIS"),
        (0.2, 4.6, "B · BENCHMARK: PLANT BUGS, MEASURE HARM, SCORE DETECTORS"),
    ]:
        ax.add_patch(
            FancyBboxPatch(
                (0.15, y0),
                15.7,
                h,
                boxstyle="round,pad=0,rounding_size=0.12",
                facecolor="#f7f7f7",
                edgecolor="none",
            )
        )
        ax.text(0.4, y0 + h - 0.3, name, fontsize=10, fontweight="bold", color=TEXT2)

    W, H = 2.3, 1.05
    # --- lane A
    _box(
        ax,
        1.7,
        7.1,
        W,
        1.3,
        "Analysis folder\ncode (.py / .ipynb)\ndata (counts, sample sheet)\nREADME = stated goal",
        size=8.5,
    )
    _box(
        ax,
        5.0,
        8.3,
        W + 0.4,
        H,
        "Code checks\ntrace: which file reaches DESeq2?\nrule: thresholds on raw p?",
        fill=BLUE_PALE,
        edge=BLUE_LIGHT,
        size=8.5,
    )
    _box(
        ax,
        5.0,
        7.0,
        W + 0.4,
        H,
        "Data checks\nraw vs normalized counts\nsex genes vs metadata\ngene IDs that look like dates",
        fill=BLUE_PALE,
        edge=BLUE_LIGHT,
        size=8.5,
    )
    _box(
        ax,
        5.0,
        5.75,
        W + 0.4,
        H,
        "LLM agent (Claude)\nreads goal + code + data\ncalls checks as tools",
        fill="#fde3d4",
        edge=ORANGE,
        size=8.5,
    )
    _box(
        ax,
        8.9,
        7.65,
        W + 0.6,
        1.25,
        "Rule engine\nrun data checks only on files\nthat actually reach the model\n(normalized heatmap file ≠ bug)",
        size=8.5,
    )
    _box(
        ax,
        12.9,
        7.0,
        W + 1.0,
        1.5,
        "Findings\nerror type · severity · confidence\nfile + line / sample ID\nevidence · suggested fix",
        fill=BLUE,
        edge=BLUE,
        size=9,
        color="white",
        bold=True,
    )
    _arrow(ax, (2.85, 7.4), (3.8, 8.2))
    _arrow(ax, (2.85, 7.05), (3.8, 7.0))
    _arrow(ax, (2.85, 6.7), (3.8, 5.85))
    _arrow(ax, (6.2, 8.2), (7.6, 7.85))
    _arrow(ax, (6.2, 7.05), (7.6, 7.45))
    _arrow(ax, (10.2, 7.55), (11.25, 7.2))
    _arrow(ax, (6.2, 5.7), (11.25, 6.6), rad=0.12)
    _arrow(ax, (6.2, 5.95), (6.2, 6.85), dashed=True, color=ORANGE, rad=-0.6)
    ax.text(6.55, 6.4, "uses the checks\nas tools", fontsize=8, color=TEXT2, va="center")

    # --- lane B
    yb1, yb2 = 3.35, 1.35
    _box(
        ax,
        1.7,
        yb1,
        W,
        H,
        "Seeds: simulator (KNOWN\ntrue DE genes) + real\npasilla counts",
        size=8.5,
    )
    _box(
        ax, 4.7, yb1, W, H, "Clean analysis\ntemplate A (dev)\ntemplate B (held-out test)", size=8.5
    )
    _box(
        ax,
        7.7,
        yb1,
        W,
        H,
        "Bug injectors\nnormalized counts · raw p\nswaps · genes→dates\nflipped contrast · batch",
        fill="#fde3d4",
        edge=ORANGE,
        size=8.5,
    )
    _box(ax, 10.7, yb1, W, H, "Execute both twins\n(pydeseq2)\nsilent? how much harm?", size=8.5)
    _box(ax, 13.8, yb1, W + 0.3, H, "Hidden labels\nbug type · location\nmeasured effect", size=8.5)
    _box(ax, 4.7, yb2, W, H, "Cases folder\n184 analyses\n(26 clean controls)", size=8.5)
    _box(
        ax,
        7.7,
        yb2,
        W,
        H,
        "Systems (= the checkers\nfrom lane A)\nrules · plain LLM\ncode agent · hybrid",
        fill=BLUE_PALE,
        edge=BLUE_LIGHT,
        size=8.5,
    )
    _box(ax, 10.7, yb2, W, H, "Predictions\none report per case\n(+ tokens, cost)", size=8.5)
    _box(
        ax,
        13.8,
        yb2,
        W + 0.3,
        H + 0.1,
        "Scorer → Scoreboard\nprecision · recall · CIs\nlocation · false alarms",
        fill=BLUE,
        edge=BLUE,
        size=8.5,
        color="white",
        bold=True,
    )
    for x0, x1 in [(2.85, 3.55), (5.85, 6.55), (8.85, 9.55), (11.85, 12.5)]:
        _arrow(ax, (x0, yb1), (x1, yb1))
    _arrow(ax, (4.7, yb1 - 0.53), (4.7, yb2 + 0.53))
    _arrow(ax, (7.7, yb1 - 0.53), (5.85, yb2 + 0.3))
    for x0, x1 in [(5.85, 6.55), (8.85, 9.55), (11.85, 12.5)]:
        _arrow(ax, (x0, yb2), (x1, yb2))
    _arrow(ax, (13.8, yb1 - 0.53), (13.8, yb2 + 0.58))
    ax.text(13.95, (yb1 + yb2) / 2, "ground truth", fontsize=8, color=TEXT2, va="center")

    _title(
        fig,
        "How SeqSentinel works",
        "A: the checker on one analysis.  B: the benchmark that plants known bugs and measures detectors.",
    )
    fig.savefig(OUT / "02_how_it_works.png")
    plt.close(fig)


def fig_prior_work() -> None:
    cols = [
        "Bugs visible\nin code",
        "Bugs visible\nonly in data",
        "Whole analyses\n(scripts, notebooks)",
        "Measures how much\neach bug hurts",
        "LLM reasoning\nover goal + code",
        "Checks false alarms\non correct analyses",
    ]
    rows = [
        "BioSciReview-Bench\n(2026, snippets)",
        "biowarden\n(2026, CLI tool calls)",
        "RBioBench\n(2026, R generation)",
        "SeqSentinel\n(this project)",
    ]
    # 2 = yes, 1 = partial, 0 = no, -1 = not applicable
    grid = np.array(
        [
            [2, 0, 0, 0, 2, 1],
            [1, 2, 0, 1, 0, 2],
            [-1, -1, 2, 2, -1, -1],
            [2, 2, 2, 2, 1, 2],
        ]
    )
    notes = {
        (0, 5): "50% buggy",
        (1, 0): "CLI args",
        (1, 3): "agent outcome",
        (2, 2): "generates",
        (3, 4): "built, not\nyet run",
    }
    fills = {2: BLUE, 1: BLUE_LIGHT, 0: "#f2f2f2", -1: SURFACE}
    marks = {2: "yes", 1: "partly", 0: "no", -1: "n/a"}
    fig, ax = plt.subplots(figsize=(13, 4.6))
    ax.set_xlim(0, len(cols))
    ax.set_ylim(0, len(rows))
    ax.invert_yaxis()
    ax.axis("off")
    for i in range(len(rows)):
        for j in range(len(cols)):
            v = grid[i, j]
            ax.add_patch(
                plt.Rectangle(
                    (j + 0.03, i + 0.05),
                    0.94,
                    0.9,
                    facecolor=fills[v],
                    edgecolor=GRID if v == -1 else "none",
                )
            )
            txt = marks[v] + ("\n" + notes[(i, j)] if (i, j) in notes else "")
            ax.text(
                j + 0.5,
                i + 0.5,
                txt,
                ha="center",
                va="center",
                fontsize=9,
                color="white" if v == 2 else TEXT,
            )
    for j, c in enumerate(cols):
        ax.text(j + 0.5, -0.12, c, ha="center", va="bottom", fontsize=9, color=TEXT2)
    for i, r in enumerate(rows):
        ax.text(
            -0.08,
            i + 0.5,
            r,
            ha="right",
            va="center",
            fontsize=9.5,
            fontweight="bold" if i == 3 else "normal",
        )
    _title(
        fig,
        "Where SeqSentinel fits",
        "Closest prior work vs. what each covers. The open gap: bugs visible only in the data, in whole analyses, with measured harm.",
    )
    fig.savefig(OUT / "03_prior_work_gap.png")
    plt.close(fig)


# =======================================================================================
# Data figures
# =======================================================================================

GROUPS = [
    ("clean", "Correct analysis (control)", NEUTRAL),
    ("normalized_counts:cpm_rounded", "Normalized counts: CPM, rounded", BLUE),
    ("normalized_counts:mor_rounded", "Normalized counts: DESeq2-normalized, rounded", BLUE),
    ("normalized_counts:log2cpm_rounded", "Normalized counts: log2-CPM, rounded", BLUE),
    ("raw_pvalue_threshold:padj_to_pvalue", "Raw p-value instead of FDR", ORANGE),
    ("sample_swap:sex_discordant", "One sample pair swapped (different sex)", AQUA),
    ("sample_swap:sex_concordant", "One sample pair swapped (same sex)", AQUA),
    ("gene_date_conversion:excel_display", "Gene names → dates (2-Sep)", YELLOW),
    ("gene_date_conversion:iso_date", "Gene names → dates (2026-09-02)", YELLOW),
    ("flipped_contrast:swap_levels", "Contrast flipped vs README", MAGENTA),
    ("paired_ignored:drop_donor_term", "Paired design analysed as unpaired", MAGENTA),
    ("batch:confounded", "Batch confounded with condition", GREEN),
    ("batch:unmodeled", "Strong batch effect not modelled", GREEN),
]


def _key(lab) -> str:  # type: ignore[no-untyped-def]
    if lab.is_control:
        return "clean"
    e = lab.injected[0]
    return f"{e.injector}:{e.variant}"


REAL_TAG = "real:pasilla"


def _sim_labels(bench: Path) -> dict:  # type: ignore[type-arg]
    return {c: lab for c, lab in load_labels(bench).items() if REAL_TAG not in lab.tags}


def fig_consequences(bench: Path) -> None:
    labels = _sim_labels(bench)
    metrics = [
        (
            "jaccard_vs_clean",
            "Overlap with the correct result\n(Jaccard of significant genes; 1 = identical)",
            (0, 1.05),
        ),
        (
            "empirical_fdr",
            "False discovery rate\n(share of called genes that are not truly DE)",
            (0, 0.6),
        ),
        ("recall_of_true_de", "Recall of truly DE genes\n(share of true DE genes found)", (0, 1.0)),
        (
            "lfc_sign_agreement_vs_clean",
            "Fold-change direction agrees\nwith the correct result",
            (0, 1.05),
        ),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(19, 8.0), sharey=True)
    rng = np.random.default_rng(0)
    for ax, (m, xlabel, xlim) in zip(axes, metrics, strict=True):
        for gi, (key, _name, color) in enumerate(GROUPS):
            vals = [
                getattr(lab.effect, m)
                for lab in labels.values()
                if _key(lab) == key and lab.effect and getattr(lab.effect, m) is not None
            ]
            if not vals:
                ax.text(
                    0.02,
                    gi,
                    ("n/a (no twin to compare)" if key == "clean" else "n/a (nothing significant)")
                    if m in ("jaccard_vs_clean", "lfc_sign_agreement_vs_clean")
                    else "",
                    va="center",
                    fontsize=8,
                    color=TEXT2,
                )
                continue
            y = gi + rng.uniform(-0.18, 0.18, len(vals))
            ax.scatter(vals, y, s=40, color=color, edgecolor=SURFACE, linewidth=1.2, zorder=3)
            med = float(np.median(vals))
            ax.plot(
                [med, med],
                [gi - 0.32, gi + 0.32],
                color=TEXT,
                linewidth=2,
                zorder=4,
                solid_capstyle="round",
            )
        if m == "empirical_fdr":
            ax.axvline(0.05, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5, zorder=1)
            ax.text(0.055, -0.75, "target FDR 5%", fontsize=8, color=TEXT2)
        ax.set_xlim(*xlim)
        ax.set_xlabel(xlabel, fontsize=9)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(GROUPS)), [g[1] for g in GROUPS])
    axes[0].set_ylim(len(GROUPS) - 0.5, -1)
    fig.text(
        0.99,
        -0.04,
        "Each dot = one analysis (simulated data, 20 datasets). Black tick = median. Date-converted genes count as misses: the hit exists but under a wrong name.",
        ha="right",
        fontsize=8.5,
        color=TEXT2,
    )
    _title(
        fig,
        "Why measure harm: not every 'bug' changes the answer",
        "Raw p-values and confounded batches inflate false discoveries; swaps and dropped pairing lose true hits; a flipped contrast keeps the genes but reverses every direction; rounded DESeq2-normalized counts are harmless.",
    )
    fig.tight_layout()
    fig.savefig(OUT / "04_bug_consequences.png")
    plt.close(fig)


def fig_detection(bench: Path, preds_path: Path) -> None:
    labels = _sim_labels(bench)
    preds = load_predictions(preds_path)
    b_all = score(labels, preds, min_confidence=0.0)
    b_hi = score(labels, preds, min_confidence=0.5)
    n_ctrl = sum(lab.is_control for lab in labels.values())
    names = {
        "missing_multiple_testing": "Raw p-value instead of FDR",
        "normalized_input_to_count_model": "Normalized counts into DESeq2",
        "sample_label_mismatch": "Swapped samples",
        "identifier_corruption": "Gene names turned into dates",
        "design_mismatches_stated_goal": "Design ≠ stated goal\n(flipped contrast, pairing dropped)",
        "batch_confounded_or_unmodeled": "Batch confounded / not modelled",
    }
    types = [t.error_type for t in b_all.per_type]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.6), gridspec_kw={"width_ratios": [3, 2]})
    y = np.arange(len(types))
    h = 0.2
    for off, board, color, lab in [
        (-h / 2 - 0.02, b_all, BLUE, "all findings"),
        (h / 2 + 0.02, b_hi, ORANGE, "only confident findings (≥ 0.5)"),
    ]:
        rec = [next(t for t in board.per_type if t.error_type == ty).recall or 0 for ty in types]
        ax1.barh(y + off, rec, height=h, color=color, label=lab, zorder=3)
        for yi, r in zip(y + off, rec, strict=True):
            ax1.text(r + 0.01, yi, f"{r:.2f}", va="center", fontsize=9, color=TEXT)
    ax1.set_yticks(y, [names[t] for t in types])
    ax1.set_ylim(len(types) - 0.4, -0.6)
    ax1.set_xlim(0, 1.12)
    ax1.set_xlabel("Recall: share of planted bugs found", fontsize=9)
    ax1.grid(axis="y", visible=False)
    ax1.legend(loc="lower right", frameon=False, fontsize=9)

    fa = [b_all.control_false_alarm_rate, b_hi.control_false_alarm_rate]
    ax2.barh([0, 1], fa, height=0.2, color=[BLUE, ORANGE], zorder=3)
    for yi, v in enumerate(fa):
        ax2.text(v + 0.01, yi, f"{v:.0%}", va="center", fontsize=9)
    ax2.set_yticks([0, 1], ["all findings", "confident only"])
    ax2.set_ylim(1.5, -0.5)
    ax2.set_xlim(0, 0.5)
    ax2.set_xlabel(f"False alarms: share of the {n_ctrl} correct analyses flagged", fontsize=9)
    ax2.grid(axis="y", visible=False)
    _title(
        fig,
        f"Rules-only results on the simulated cases ({len(labels)} analyses)",
        "Rules never catch a flipped contrast (no rule reads the README): that is where an LLM must prove itself. The weak swap signal finds every swap but flags correct analyses.",
    )
    fig.tight_layout()
    fig.savefig(OUT / "05_detection_results.png")
    plt.close(fig)


def fig_count_state(bench: Path) -> None:
    labels = _sim_labels(bench)
    pts: dict[str, list[tuple[float, float]]] = {}
    for lab in labels.values():
        key = _key(lab)
        if not key.startswith(("clean", "normalized_counts")):
            continue
        t = TEMPLATES[lab.template]
        mat, _ = as_feature_by_sample(read_table(bench / "cases" / lab.case_id / t.counts_file))
        st = count_matrix_state(mat)
        if st.log2_size_factor_sd is None:
            continue
        if key == "clean":
            key = "clean_equal" if "hard_negative:equal_library_sizes" in lab.tags else "clean"
        pts.setdefault(key, []).append(
            (max(st.column_sum_cv, 1e-6), max(st.log2_size_factor_sd, 1e-4))
        )
    series = [
        ("clean", "Raw counts (correct)", NEUTRAL, "o", True),
        (
            "clean_equal",
            "Raw counts, near-equal library sizes (hard negative)",
            NEUTRAL,
            "o",
            False,
        ),
        ("normalized_counts:cpm_rounded", "CPM, rounded (bug)", BLUE, "s", True),
        ("normalized_counts:mor_rounded", "DESeq2-normalized, rounded (bug)", ORANGE, "D", True),
    ]
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.axvspan(1e-6, 0.005, color="#f2f2f2", zorder=0)
    ax.axhspan(1e-4, 0.01, color="#f2f2f2", zorder=0)
    ax.axvline(0.005, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5)
    ax.axhline(0.01, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5)
    ax.text(
        0.0055, 1.6, "column-sum CV < 0.005\n→ 'normalized'", fontsize=8.5, color=TEXT2, va="top"
    )
    ax.text(
        1.2,
        0.0085,
        "size-factor SD < 0.01 → 'normalized'",
        fontsize=8.5,
        color=TEXT2,
        ha="right",
        va="top",
    )
    for key, name, color, marker, filled in series:
        xy = np.array(pts.get(key, []))
        if not len(xy):
            continue
        ax.scatter(
            xy[:, 0],
            xy[:, 1],
            s=60,
            marker=marker,
            facecolor=color if filled else SURFACE,
            edgecolor=color if not filled else SURFACE,
            linewidth=1.8 if not filled else 1.2,
            label=f"{name} (n={len(xy)})",
            zorder=3,
        )
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(1e-6, 1.5)
    ax.set_ylim(1e-4, 2)
    ax.set_xlabel(
        "Spread of library sizes across samples (coefficient of variation, log scale)", fontsize=9
    )
    ax.set_ylabel("Spread of DESeq2 size factors (SD of log2, log scale)", fontsize=9)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left", bbox_to_anchor=(0.0, 1.0))
    _title(
        fig,
        "How the data check tells raw from normalized counts",
        "Normalized matrices have identical library sizes (CPM) or size factors of ~1 (DESeq2-normalized). Raw counts never do, even when libraries are similar.",
    )
    fig.text(
        0.99,
        -0.03,
        "log2-CPM matrices (max value < 30) are caught by value range and are not shown. Grey band = flagged region.",
        ha="right",
        fontsize=8.5,
        color=TEXT2,
    )
    fig.savefig(OUT / "06_why_normalized_detection_works.png")
    plt.close(fig)


def fig_sex_check(bench: Path) -> None:
    labels = _sim_labels(bench)
    picks = {}
    for lab in sorted(labels.values(), key=lambda lab: lab.case_id):
        k = _key(lab)
        if k.startswith("sample_swap") and k not in picks and lab.template == "A":
            picks[k] = lab
    order = ["sample_swap:sex_discordant", "sample_swap:sex_concordant"]
    titles = [
        "Swap between a female and a male sample → caught",
        "Swap between two samples of the same sex → invisible to this check",
    ]
    fig, axes = plt.subplots(1, 2, figsize=(15, 5), sharey=True)
    for ax, k, ttl in zip(axes, order, titles, strict=True):
        lab = picks[k]
        t = TEMPLATES[lab.template]
        case = bench / "cases" / lab.case_id
        mat, _ = as_feature_by_sample(read_table(case / t.counts_file))
        meta = read_table(case / t.metadata_file)
        res = sex_concordance(mat, meta)
        swapped = set(lab.injected[0].params["samples"])  # type: ignore[arg-type]
        samples = list(res.scores)
        x = np.arange(len(samples))
        for xi, s in zip(x, samples, strict=True):
            rep = res.reported.get(s)
            color = ORANGE if rep == "M" else BLUE
            ax.scatter(
                xi, res.scores[s], s=80, color=color, edgecolor=SURFACE, linewidth=1.5, zorder=3
            )
            if s in swapped:
                ax.scatter(
                    xi,
                    res.scores[s],
                    s=320,
                    facecolor="none",
                    edgecolor=TEXT,
                    linewidth=1.5,
                    zorder=2,
                )
        ax.axhline(2, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5)
        ax.axhline(-2, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5)
        ax.text(
            len(samples) - 0.5, 2.4, "expression says male", ha="right", fontsize=8.5, color=TEXT2
        )
        ax.text(
            len(samples) - 0.5,
            -2.4,
            "expression says female",
            ha="right",
            va="top",
            fontsize=8.5,
            color=TEXT2,
        )
        conds = [meta.loc[s, "condition"] for s in samples]
        ax.set_xticks(x, [f"{s}\n{c}" for s, c in zip(samples, conds, strict=True)], fontsize=8)
        ax.set_title(ttl, fontsize=10, loc="left", color=TEXT)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("chrY genes minus XIST (log2 CPM)", fontsize=9)
    from matplotlib.lines import Line2D

    handles = [
        Line2D(
            [],
            [],
            marker="o",
            linestyle="",
            markersize=8,
            color=BLUE,
            label="sample sheet says female",
        ),
        Line2D(
            [],
            [],
            marker="o",
            linestyle="",
            markersize=8,
            color=ORANGE,
            label="sample sheet says male",
        ),
        Line2D(
            [],
            [],
            marker="o",
            linestyle="",
            markersize=13,
            markerfacecolor="none",
            markeredgecolor=TEXT,
            label="the two swapped samples",
        ),
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.0),
        frameon=False,
        ncol=3,
        fontsize=9,
    )
    _title(
        fig,
        "How swapped samples are caught: expressed sex vs the sample sheet",
        "A swapped female/male pair contradicts the sheet (dots on the wrong side). Same-sex swaps leave no trace here, so they need other evidence.",
    )
    fig.tight_layout()
    fig.savefig(OUT / "07_how_swap_detection_works.png")
    plt.close(fig)


def fig_depth(csv: Path) -> None:
    """Depth experiment (scripts/depth_experiment.py): when does rounded CPM hurt?"""
    import pandas as pd

    if not csv.exists():
        return
    df = pd.read_csv(csv)
    series = [
        ("raw", "Raw counts (correct)", NEUTRAL, "o"),
        ("mor_rounded", "DESeq2-normalized, rounded", ORANGE, "D"),
        ("cpm_rounded", "CPM, rounded", BLUE, "s"),
    ]
    panels = [
        ("recall", "Recall of truly DE genes", (0, 0.8)),
        ("jaccard_vs_raw", "Overlap with the correct result (Jaccard)", (0, 1.05)),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    for ax, (metric, ylabel, ylim) in zip(axes, panels, strict=True):
        for key, name, color, marker in series:
            if metric == "jaccard_vs_raw" and key == "raw":
                continue
            g = df[df.variant == key].groupby("depth_scale")
            x = g["equiv_reads_per_sample"].median() / 1e6
            med, lo, hi = g[metric].median(), g[metric].quantile(0.25), g[metric].quantile(0.75)
            ax.fill_between(x, lo, hi, color=color, alpha=0.15, linewidth=0, zorder=1)
            ax.plot(
                x,
                med,
                color=color,
                linewidth=2,
                marker=marker,
                markersize=8,
                markeredgecolor=SURFACE,
                markeredgewidth=1.5,
                label=name,
                linestyle=(0, (4, 3)) if key == "raw" else "-",
                zorder=4 if key == "raw" else 3,
            )
            if metric == "jaccard_vs_raw":  # the left panel overlaps; it carries the legend
                ax.text(x.iloc[-1] * 1.12, med.iloc[-1], name, va="center", fontsize=9, color=TEXT)
        ax.set_xscale("log")
        ax.set_xlim(0.7, 140)
        ax.set_xticks([1, 4, 15, 37], ["1M", "4M", "15M", "37M"])
        ax.minorticks_off()
        ax.set_ylim(*ylim)
        ax.set_xlabel("Reads per sample (on a 20k-gene transcriptome)", fontsize=9)
        ax.set_ylabel(ylabel, fontsize=9)
        ax.grid(axis="x", visible=False)
    axes[0].legend(loc="lower left", frameon=False, fontsize=9)
    n_seeds = df["seed"].nunique()
    fig.text(
        0.99,
        -0.03,
        f"Simulated, 4 vs 4 samples, {n_seeds} datasets per depth. Line = median, band = interquartile range.",
        ha="right",
        fontsize=8.5,
        color=TEXT2,
    )
    _title(
        fig,
        "Rounded CPM throws away about half the real hits at realistic depth",
        "CPM caps every gene at ~50 counts per million, so deeper sequencing does not help. Rounded DESeq2-normalized counts stay on the count scale and are harmless.",
    )
    fig.tight_layout()
    fig.savefig(OUT / "08_depth_experiment.png")
    plt.close(fig)


def fig_real(bench: Path, preds_path: Path) -> None:
    """Real seeds (pasilla): consequence of each bug and whether the rules caught it."""
    labels = {c: lab for c, lab in load_labels(bench).items() if REAL_TAG in lab.tags}
    if not labels:
        return
    preds = load_predictions(preds_path)
    rows = [
        ("raw_pvalue_threshold:padj_to_pvalue", "Raw p-value instead of FDR", ORANGE),
        (
            "batch_term_dropped:drop_batch_term",
            "Library-type term dropped\nfrom ~batch + condition",
            GREEN,
        ),
        ("flipped_contrast:swap_levels", "Contrast flipped vs README", MAGENTA),
        ("normalized_counts:cpm_rounded", "Normalized counts: CPM, rounded", BLUE),
        ("normalized_counts:log2cpm_rounded", "Normalized counts: log2-CPM, rounded", BLUE),
        ("normalized_counts:mor_rounded", "Normalized counts: DESeq2-normalized,\nrounded", BLUE),
        ("sample_swap:sex_concordant", "One sample pair swapped\n(no sex column to check)", AQUA),
    ]

    def caught(cid: str, min_conf: float) -> bool:
        return any(f.confidence >= min_conf for f in preds[cid].findings)

    fig, ax = plt.subplots(figsize=(12.5, 6.4))
    rng = np.random.default_rng(1)
    for yi, (key, _name, color) in enumerate(rows):
        cases = [(c, lab) for c, lab in labels.items() if not lab.is_control and _key(lab) == key]
        xs = [lab.effect.jaccard_vs_clean or 0.0 for _, lab in cases]  # type: ignore[union-attr]
        hit = [caught(c, 0.5) for c, _ in cases]
        y = yi + rng.uniform(-0.16, 0.16, len(cases))
        for x, yy, h in zip(xs, y, hit, strict=True):
            ax.scatter(
                x,
                yy,
                s=70,
                facecolor=color if h else SURFACE,
                edgecolor=color if not h else SURFACE,
                linewidth=2 if not h else 1.2,
                zorder=3,
            )
        n_hi = sum(hit)
        n_lo = sum(caught(c, 0.0) for c, _ in cases)
        note = f"rules: {n_hi}/{len(cases)}"
        if n_lo > n_hi:
            note += f"  ({n_lo}/{len(cases)} at low confidence 0.3)"
        ax.text(1.08, yi, note, va="center", fontsize=9, color=TEXT)
        if key.startswith("flipped"):
            ax.text(
                0.97,
                yi + 0.36,
                "same genes, every direction reversed",
                ha="right",
                fontsize=8,
                color=TEXT2,
                bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 1.5},
            )
        if key.startswith("sample_swap"):
            ax.text(0.03, yi + 0.36, "581–1,551 significant genes → 0–1", fontsize=8, color=TEXT2)
    ctrl = [c for c, lab in labels.items() if lab.is_control]
    n_fa = sum(caught(c, 0.0) for c in ctrl)
    yc = len(rows)
    ax.text(
        0.0,
        yc,
        f"No twin to compare with. Rules flagged {n_fa} of {len(ctrl)}, at any confidence.",
        va="center",
        fontsize=9,
        color=TEXT2,
    )
    ax.axvline(0.8, color=TEXT2, linestyle=(0, (6, 4)), linewidth=1.5, zorder=1)
    ax.text(0.79, -0.75, "consequential below 0.8", ha="right", fontsize=8, color=TEXT2)
    ax.set_yticks(range(yc + 1), [r[1] for r in rows] + ["Correct analysis (control)"])
    ax.set_ylim(yc + 0.6, -1)
    ax.set_xlim(-0.03, 1.05)
    ax.set_xlabel(
        "Overlap with the correct analysis of the same data (Jaccard of significant genes; 1 = identical)",
        fontsize=9,
    )
    ax.grid(axis="y", visible=False)
    ax.scatter(
        [], [], s=70, facecolor=TEXT2, edgecolor=SURFACE, label="caught by rules (confidence ≥ 0.5)"
    )
    ax.scatter([], [], s=70, facecolor=SURFACE, edgecolor=TEXT2, linewidth=2, label="missed")
    ax.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=2, frameon=False, fontsize=9)
    fig.text(
        0.99,
        -0.03,
        "Real data: pasilla (Brooks et al. 2011), 7 Drosophila samples; 6 seeds = full data, one sample left out, or reads thinned. "
        "Seeds share samples, so they are not independent.",
        ha="right",
        fontsize=8.5,
        color=TEXT2,
    )
    _title(
        fig,
        "On real data the rules stay silent on correct analyses and catch the same bugs as in simulation",
        "Flipped contrasts are still invisible to rules. A single swapped pair erases the whole result, and only a low-confidence check notices.",
    )
    fig.tight_layout()
    fig.savefig(OUT / "09_real_data.png")
    plt.close(fig)


def main() -> None:
    bench = Path(sys.argv[1] if len(sys.argv) > 1 else "benchmarks/bulk_de_v3")
    preds = Path(sys.argv[2] if len(sys.argv) > 2 else "results/rules_v3.jsonl")
    OUT.mkdir(parents=True, exist_ok=True)
    fig_mindmap()
    fig_flow()
    fig_prior_work()
    fig_consequences(bench)
    fig_detection(bench, preds)
    fig_count_state(bench)
    fig_sex_check(bench)
    fig_depth(Path("results/depth_experiment.csv"))
    fig_real(bench, preds)
    print("\n".join(sorted(str(p) for p in OUT.glob("*.png"))))


if __name__ == "__main__":
    main()
