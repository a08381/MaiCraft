import importlib.util
import logging
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def built_worker(tmp_path_factory):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("maicraft_worker_build", root / "plugin" / "worker_build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data_dir = tmp_path_factory.mktemp("maicraft-worker-data")
    runtime_root = module.prepare_worker(root, data_dir, logger=logging.getLogger("maicraft-test"))
    return runtime_root, data_dir


@pytest.fixture
def prepared_worker(built_worker):
    for filename in ("task-checkpoint.json", "worker-statistics.json"):
        (built_worker[1] / filename).unlink(missing_ok=True)
    return built_worker
