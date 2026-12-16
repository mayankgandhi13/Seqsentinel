"""Tools exposed to LLM reviewers. Tool sets differ per baseline; everything else is shared."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from seqsentinel.bundle import AnalysisBundle
from seqsentinel.checks import code as code_checks
from seqsentinel.checks import data as data_checks
from seqsentinel.checks.engine import EngineContext, run_rules
from seqsentinel.llm.base import ToolSpec
from seqsentinel.models import ErrorType, Severity

MAX_READ_LINES = 400

FINDING_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "error_type",
        "severity",
        "confidence",
        "message",
        "evidence",
        "locations",
        "suggested_fix",
    ],
    "properties": {
        "error_type": {"type": "string", "enum": [e.value for e in ErrorType]},
        "severity": {"type": "string", "enum": [s.value for s in Severity]},
        "confidence": {"type": "number", "description": "0..1"},
        "message": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "locations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["file", "line", "entity"],
                "properties": {
                    "file": {"type": "string", "description": "path relative to analysis root"},
                    "line": {"type": ["integer", "null"]},
                    "entity": {"type": ["string", "null"], "description": "e.g. a sample ID"},
                },
            },
        },
        "suggested_fix": {"type": "string"},
    },
}

SUBMIT = ToolSpec(
    "submit_findings",
    "Submit the final review. Call exactly once, at the end. Use an empty list if the analysis "
    "has no scientific-validity problem.",
    {
        "type": "object",
        "additionalProperties": False,
        "required": ["findings"],
        "properties": {"findings": {"type": "array", "items": FINDING_SCHEMA}},
    },
)

_NO_ARGS: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {},
    "required": [],
}


def _path_arg(desc: str) -> dict[str, Any]:
    return {"type": "string", "description": desc}


@dataclass
class Toolbox:
    bundle: AnalysisBundle
    allow_data: bool
    allow_checks: bool

    def specs(self) -> list[ToolSpec]:
        specs = [
            ToolSpec(
                "list_files", "List code, documentation and data files in the analysis.", _NO_ARGS
            ),
            ToolSpec(
                "read_file",
                "Read a text file with line numbers. Data files show only the first lines."
                if self.allow_data
                else "Read a code or documentation file with line numbers.",
                {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["path", "start_line"],
                    "properties": {
                        "path": _path_arg("relative path"),
                        "start_line": {"type": "integer"},
                    },
                },
            ),
        ]
        if self.allow_checks:
            specs += [
                ToolSpec(
                    "check_count_matrix",
                    "Infer whether a matrix file holds raw integer counts or normalized/log "
                    "values (integrality, range, library-size spread, size factors).",
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["path"],
                        "properties": {"path": _path_arg("matrix file")},
                    },
                ),
                ToolSpec(
                    "check_sample_identity",
                    "Compare expression-inferred sex (XIST vs chrY genes) with metadata, and "
                    "flag samples that correlate better with another group.",
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["matrix_path", "metadata_path", "group_column"],
                        "properties": {
                            "matrix_path": _path_arg("matrix file"),
                            "metadata_path": _path_arg("sample sheet"),
                            "group_column": {"type": "string"},
                        },
                    },
                ),
                ToolSpec(
                    "trace_data_flow",
                    "Static provenance: which data files reach count-based model calls and "
                    "which code transformations are applied on the way.",
                    _NO_ARGS,
                ),
                ToolSpec(
                    "run_rule_checks",
                    "Run seqsentinel's deterministic code+data rules and return their findings. "
                    "Rules can be wrong; verify before reporting.",
                    _NO_ARGS,
                ),
            ]
        return [*specs, SUBMIT]

    def handlers(self) -> dict[str, Callable[[dict[str, Any]], str]]:
        h: dict[str, Callable[[dict[str, Any]], str]] = {
            "list_files": lambda a: json.dumps(
                {
                    "code": self.bundle.code_files,
                    "docs": self.bundle.doc_files,
                    "data": self.bundle.data_files,
                }
            ),
            "read_file": self._read_file,
        }
        if self.allow_checks:
            h |= {
                "check_count_matrix": self._check_counts,
                "check_sample_identity": self._check_identity,
                "trace_data_flow": self._trace,
                "run_rule_checks": lambda a: json.dumps(
                    [f.model_dump(mode="json") for f in run_rules(self.bundle, EngineContext())]
                ),
            }
        return h

    # -- handlers --------------------------------------------------------------
    def _read_file(self, a: dict[str, Any]) -> str:
        path = str(a["path"])
        start = max(1, int(a.get("start_line") or 1))
        is_data = path in self.bundle.data_files
        if path not in self.bundle.code_files + self.bundle.doc_files + (
            self.bundle.data_files if self.allow_data else []
        ):
            raise ValueError(f"not readable with this tool set: {path}")
        lines = self.bundle.read_text(path).splitlines()
        limit = 30 if is_data else MAX_READ_LINES
        chunk = lines[start - 1 : start - 1 + limit]
        body = "\n".join(f"{start + i:5d}  {ln[:300]}" for i, ln in enumerate(chunk))
        more = len(lines) - (start - 1 + len(chunk))
        return body + (f"\n... ({more} more lines)" if more > 0 else "")

    def _matrix(self, path: str) -> Any:
        df = data_checks.read_table(self.bundle.root / path)
        mat, orient = data_checks.as_feature_by_sample(df)
        return mat, orient

    def _check_counts(self, a: dict[str, Any]) -> str:
        mat, orient = self._matrix(str(a["path"]))
        res = data_checks.count_matrix_state(mat).to_dict()
        res["orientation_on_disk"] = orient
        return json.dumps(res)

    def _check_identity(self, a: dict[str, Any]) -> str:
        mat, _ = self._matrix(str(a["matrix_path"]))
        meta = data_checks.read_table(self.bundle.root / str(a["metadata_path"]))
        return json.dumps(
            {
                "sex": data_checks.sex_concordance(mat, meta).to_dict(),
                "group_correlation": data_checks.group_correlation_outliers(
                    mat, meta, str(a["group_column"])
                ).to_dict(),
            }
        )

    def _trace(self, a: dict[str, Any]) -> str:
        out = []
        for cf in self.bundle.code_files:
            if cf.endswith(".py"):
                prov = code_checks.analyze_provenance(
                    cf, self.bundle.read_text(cf), set(self.bundle.data_files)
                )
                for s in prov.sinks:
                    out.append(
                        {
                            "call": f"{s.file}:{s.line} {s.func}",
                            "counts_from_files": s.counts.files,
                            "code_transforms_on_counts": s.counts.transforms,
                            "metadata_from_files": s.metadata.files,
                        }
                    )
        return json.dumps(out or "no count-model calls found")
