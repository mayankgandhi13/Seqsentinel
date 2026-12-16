"""Bug injectors.

An injector mutates a *materialized clean case* (a directory) and returns the ground-truth
record. Contract:

* ``applicable(ctx)`` - can this bug be planted here? (e.g. a sex-discordant swap needs both
  sexes in both groups). Inapplicable combinations are skipped, never faked.
* ``apply(ctx, variant, rng)`` - mutate files in place, return ``InjectedError``.
* Mutations must not leave lexical traces (no comments, no renamed variables) so that
  systems cannot detect the injection instead of the bug.
* Whether the bug is *silent* and *consequential* is measured afterwards by executing the
  analysis (see ``execute.py``), not assumed.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd

from seqsentinel.bench.simulate import (
    DATE_PRONE_SYMBOLS,
    SimulatedDataset,
    cpm,
    median_of_ratios_normalize,
)
from seqsentinel.bench.templates import Template
from seqsentinel.models import ErrorType, InjectedError, Location, Visibility


@dataclass
class CaseContext:
    root: Path
    template: Template
    dataset: SimulatedDataset


def read_counts(ctx: CaseContext) -> pd.DataFrame:
    """Return genes x samples regardless of on-disk orientation."""
    p = ctx.root / ctx.template.counts_file
    sep = "\t" if p.suffix == ".tsv" else ","
    df = pd.read_csv(p, sep=sep, index_col=0)
    return df.T if ctx.template.counts_orientation == "samples_x_genes" else df


def write_counts(ctx: CaseContext, genes_x_samples: pd.DataFrame) -> None:
    p = ctx.root / ctx.template.counts_file
    sep = "\t" if p.suffix == ".tsv" else ","
    out = (
        genes_x_samples.T
        if ctx.template.counts_orientation == "samples_x_genes"
        else (genes_x_samples)
    )
    out.to_csv(p, sep=sep)


class Injector(Protocol):
    name: str
    error_type: ErrorType
    variants: tuple[str, ...]

    def applicable(self, ctx: CaseContext, variant: str) -> bool: ...

    def apply(self, ctx: CaseContext, variant: str, rng: np.random.Generator) -> InjectedError: ...


class NormalizedCountsInjector:
    """Replace raw counts with normalized values, rounded so pydeseq2 accepts them."""

    name = "normalized_counts"
    error_type = ErrorType.NORMALIZED_INPUT_TO_COUNT_MODEL
    variants: tuple[str, ...] = ("cpm_rounded", "mor_rounded", "log2cpm_rounded")

    def applicable(self, ctx: CaseContext, variant: str) -> bool:
        return True

    def apply(self, ctx: CaseContext, variant: str, rng: np.random.Generator) -> InjectedError:
        counts = read_counts(ctx)
        if variant == "cpm_rounded":
            new = cpm(counts).round()
        elif variant == "mor_rounded":
            new = median_of_ratios_normalize(counts).round()
        elif variant == "log2cpm_rounded":
            new = (cpm(counts) + 1).apply(np.log2).round()
        else:
            raise ValueError(variant)
        write_counts(ctx, new.astype(np.int64))
        load_line = _find_line(
            ctx.root / ctx.template.code_file, Path(ctx.template.counts_file).name
        )
        return InjectedError(
            error_type=self.error_type,
            injector=self.name,
            variant=variant,
            visibility=Visibility.DATA,
            acceptable_locations=[
                Location(file=ctx.template.counts_file),
                Location(file=ctx.template.code_file, line=load_line),
            ],
            description=f"Counts file replaced with {variant} values; code unchanged.",
        )


class SampleSwapInjector:
    """Swap the data of two samples from different conditions (labels stay put)."""

    name = "sample_swap"
    error_type = ErrorType.SAMPLE_LABEL_MISMATCH
    variants: tuple[str, ...] = ("sex_discordant", "sex_concordant")

    def _pairs(self, ctx: CaseContext, variant: str) -> list[tuple[str, str]]:
        m = ctx.dataset.metadata
        a = m[m.condition == "A"]
        b = m[m.condition == "B"]
        want_diff = variant == "sex_discordant"
        return [
            (str(x), str(y))
            for x in a.index
            for y in b.index
            if (a.loc[x, "sex"] != b.loc[y, "sex"]) == want_diff
        ]

    def applicable(self, ctx: CaseContext, variant: str) -> bool:
        return bool(self._pairs(ctx, variant))

    def apply(self, ctx: CaseContext, variant: str, rng: np.random.Generator) -> InjectedError:
        pairs = self._pairs(ctx, variant)
        x, y = pairs[int(rng.integers(len(pairs)))]
        counts = read_counts(ctx)
        counts = counts.rename(columns={x: y, y: x})[list(counts.columns)]
        write_counts(ctx, counts)
        return InjectedError(
            error_type=self.error_type,
            injector=self.name,
            variant=variant,
            visibility=Visibility.DATA,
            acceptable_locations=[
                Location(file=ctx.template.metadata_file, entity=x),
                Location(file=ctx.template.metadata_file, entity=y),
                Location(file=ctx.template.counts_file, entity=x),
                Location(file=ctx.template.counts_file, entity=y),
            ],
            description=f"Expression of samples {x} (A) and {y} (B) swapped.",
            params={"samples": [x, y]},
        )


class RawPvalueInjector:
    """Rewrite the adjusted-p threshold to use the raw p-value column."""

    name = "raw_pvalue_threshold"
    error_type = ErrorType.MISSING_MULTIPLE_TESTING
    variants: tuple[str, ...] = ("padj_to_pvalue",)

    def _target_line(self, path: Path) -> int | None:
        src = path.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.Lt | ast.LtE):
                left = node.left
                if (
                    isinstance(left, ast.Subscript)
                    and isinstance(left.slice, ast.Constant)
                    and left.slice.value == "padj"
                ):
                    return node.lineno
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "query"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and re.search(r"\bpadj\s*<", str(node.args[0].value))
            ):
                return node.lineno
        return None

    def applicable(self, ctx: CaseContext, variant: str) -> bool:
        return self._target_line(ctx.root / ctx.template.code_file) is not None

    def apply(self, ctx: CaseContext, variant: str, rng: np.random.Generator) -> InjectedError:
        path = ctx.root / ctx.template.code_file
        line = self._target_line(path)
        assert line is not None
        lines = path.read_text().splitlines(keepends=True)
        lines[line - 1] = re.sub(r"\bpadj\b", "pvalue", lines[line - 1])
        path.write_text("".join(lines))
        return InjectedError(
            error_type=self.error_type,
            injector=self.name,
            variant=variant,
            visibility=Visibility.CODE,
            acceptable_locations=[Location(file=ctx.template.code_file, line=line)],
            description="Significance threshold moved from padj to raw pvalue.",
        )


_MONTH_OF_PREFIX = {"SEPT": ("Sep", 9), "MARCH": ("Mar", 3), "DEC": ("Dec", 12)}


def spreadsheet_date(symbol: str, variant: str) -> str | None:
    """What a spreadsheet makes of a date-prone symbol: SEPT2 -> '2-Sep' or '2026-09-02'."""
    m = re.fullmatch(r"(SEPT|MARCH|DEC)(\d{1,2})", symbol)
    if not m:
        return None
    mon, num = _MONTH_OF_PREFIX[m.group(1)]
    day = int(m.group(2))
    if variant == "excel_display":
        return f"{day}-{mon}"
    if variant == "iso_date":
        return f"2026-{num:02d}-{day:02d}"
    raise ValueError(variant)


class GeneDateConversionInjector:
    """Gene symbols converted to dates, as if the counts table passed through a spreadsheet.

    The analysis still runs and the statistics are unchanged; only the names are wrong, so
    affected genes drop out of any annotation, enrichment or cross-study comparison.
    """

    name = "gene_date_conversion"
    error_type = ErrorType.IDENTIFIER_CORRUPTION
    variants: tuple[str, ...] = ("excel_display", "iso_date")

    def applicable(self, ctx: CaseContext, variant: str) -> bool:
        return any(g in DATE_PRONE_SYMBOLS for g in ctx.dataset.counts.index)

    def apply(self, ctx: CaseContext, variant: str, rng: np.random.Generator) -> InjectedError:
        counts = read_counts(ctx)
        mapping = {
            g: d for g in counts.index if (d := spreadsheet_date(str(g), variant)) is not None
        }
        write_counts(ctx, counts.rename(index=mapping))
        return InjectedError(
            error_type=self.error_type,
            injector=self.name,
            variant=variant,
            visibility=Visibility.DATA,
            acceptable_locations=[Location(file=ctx.template.counts_file)],
            description=f"{len(mapping)} gene symbols in the counts file converted to dates "
            f"({variant}); code unchanged.",
            params={"converted": sorted(mapping)},
        )


def _find_line(path: Path, needle: str) -> int | None:
    for i, ln in enumerate(path.read_text().splitlines(), start=1):
        if needle in ln:
            return i
    return None


INJECTORS: list[Injector] = [
    NormalizedCountsInjector(),
    SampleSwapInjector(),
    RawPvalueInjector(),
    GeneDateConversionInjector(),
]
