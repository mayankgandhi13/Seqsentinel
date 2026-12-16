"""Load an analysis directory into a typed bundle (code, data, prose)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

CODE_SUFFIXES = {".py", ".r", ".R", ".ipynb", ".smk", ".nf"}
DATA_SUFFIXES = {".csv", ".tsv", ".txt", ".bed", ".vcf", ".gtf", ".gff", ".h5ad", ".mtx"}
DOC_NAMES = {"readme.md", "readme.txt", "readme"}
SKIP_DIRS = {"outputs", ".git", "__pycache__", ".ipynb_checkpoints"}


@dataclass
class AnalysisBundle:
    root: Path
    code_files: list[str] = field(default_factory=list)
    data_files: list[str] = field(default_factory=list)
    doc_files: list[str] = field(default_factory=list)

    @classmethod
    def from_dir(cls, root: str | Path) -> AnalysisBundle:
        root = Path(root).resolve()
        b = cls(root=root)
        for p in sorted(root.rglob("*")):
            if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
                continue
            rel = p.relative_to(root).as_posix()
            if p.name.lower() in DOC_NAMES or p.suffix.lower() == ".md":
                b.doc_files.append(rel)
            elif p.suffix in CODE_SUFFIXES or p.suffix.lower() in CODE_SUFFIXES:
                b.code_files.append(rel)
            elif p.suffix.lower() in DATA_SUFFIXES:
                b.data_files.append(rel)
        return b

    def read_text(self, rel: str) -> str:
        path = (self.root / rel).resolve()
        if self.root not in path.parents and path != self.root:
            raise ValueError(f"path escapes analysis root: {rel}")
        if path.suffix == ".ipynb":
            return notebook_to_source(path)
        return path.read_text(encoding="utf-8", errors="replace")

    def stated_goal(self) -> str:
        return "\n\n".join(self.read_text(d) for d in self.doc_files)


def notebook_to_source(path: Path) -> str:
    """Flatten a notebook to text, keeping markdown as comments so line numbers are stable."""
    nb = json.loads(path.read_text(encoding="utf-8"))
    out: list[str] = []
    for i, cell in enumerate(nb.get("cells", [])):
        src = cell.get("source", "")
        text = "".join(src) if isinstance(src, list) else src
        out.append(f"# %% cell {i} [{cell.get('cell_type')}]")
        if cell.get("cell_type") == "markdown":
            out.extend("# " + ln for ln in text.splitlines())
        else:
            out.extend(text.splitlines())
    return "\n".join(out) + "\n"
