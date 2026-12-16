from __future__ import annotations

from pathlib import Path

import pytest

from seqsentinel.bench.build import build, default_specs
from seqsentinel.bench.simulate import DatasetSpec, SimulatedDataset, simulate


@pytest.fixture(scope="session")
def sim() -> SimulatedDataset:
    return simulate(DatasetSpec("T0", seed=7, template="A", n_per_group=5))


@pytest.fixture(scope="session")
def small_bench(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("bench") / "b"
    build(out, default_specs(n_per_template=5, seed=3), execute=False, seed=3)
    return out
