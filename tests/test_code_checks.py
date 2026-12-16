from __future__ import annotations

from seqsentinel.bench.templates import TEMPLATES, render
from seqsentinel.checks.code import analyze_provenance, rule_raw_pvalue_threshold


def test_mtc_rule_fires_on_raw_pvalue_threshold() -> None:
    src = 'sig = res[res["pvalue"] < 0.05]\n'
    f = rule_raw_pvalue_threshold("a.py", src)
    assert len(f) == 1 and f[0].locations[0].line == 1


def test_mtc_rule_fires_on_query_and_reversed_compare() -> None:
    assert rule_raw_pvalue_threshold("a.py", 'hits = t.query("pvalue < 0.05")\n')
    assert rule_raw_pvalue_threshold("a.py", "hits = t[0.01 > t.pval]\n")


def test_mtc_rule_ignores_correct_and_plotting_code() -> None:
    src = (
        'res["neg_log10_p"] = -np.log10(res["pvalue"])\n'
        'sig = res[res["padj"] < 0.05]\n'
        'both = res[(res["padj"] < 0.1) & (res["pvalue"] < 0.01)]\n'
        'hits = t.query("padj < 0.05")\n'
    )
    assert rule_raw_pvalue_threshold("a.py", src) == []


def test_clean_templates_trigger_no_code_rule() -> None:
    for t in TEMPLATES.values():
        for heat in (False, True):
            assert rule_raw_pvalue_threshold(t.code_file, render(t, heat)) == []


def test_provenance_links_counts_file_to_deseq_in_both_templates() -> None:
    for t in TEMPLATES.values():
        files = {t.counts_file, t.metadata_file, t.normalized_file}
        prov = analyze_provenance(t.code_file, render(t, heatmap=True), files)
        assert len(prov.sinks) == 1
        sink = prov.sinks[0]
        assert set(sink.counts.files) == {t.counts_file}, t.name
        assert set(sink.metadata.files) == {t.metadata_file}, t.name
        # the normalized heatmap matrix must NOT be considered a model input
        assert t.normalized_file not in sink.counts.files
        assert sink.counts.transforms == []


def test_provenance_detects_in_code_normalization() -> None:
    src = (
        "import numpy as np, pandas as pd\n"
        'c = pd.read_csv("counts.csv", index_col=0)\n'
        "c = (c / c.sum(axis=0) * 1e6).round()\n"
        'm = pd.read_csv("meta.csv", index_col=0)\n'
        "dds = DeseqDataSet(counts=c.T, metadata=m)\n"
    )
    prov = analyze_provenance("a.py", src, {"counts.csv", "meta.csv"})
    assert prov.sinks[0].counts.transforms
    assert prov.sinks[0].counts.transforms[0][0] == 3


def test_design_formula_is_captured() -> None:
    from seqsentinel.checks.code import design_terms

    for t in TEMPLATES.values():
        files = {t.counts_file, t.metadata_file}
        for paired, expected in ((False, "~condition"), (True, "~donor + condition")):
            sink = analyze_provenance(t.code_file, render(t, False, paired=paired), files).sinks[0]
            assert sink.design == expected
    assert design_terms("~ donor + condition") == {"donor", "condition"}
    assert design_terms("~C(batch) + condition") == {"batch", "condition"}
