import importlib.util
import os
from pathlib import Path
import subprocess

import pytest


@pytest.fixture
def builder():
    spec = importlib.util.spec_from_file_location(
        "maicraft_worker_build_tests", Path(__file__).resolve().parents[1] / "plugin" / "worker_build.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def worker_source(tmp_path):
    source = tmp_path / "source"
    for name, contents in {
        "worker/package.json": "{}\n",
        "worker/package-lock.json": "{}\n",
        "worker/.npmrc": "install-links=true\n",
        "worker/tsconfig.json": "{}\n",
        "worker/src/index.ts": "export {}\n",
        "worker/vendor/local-package/index.js": "module.exports = {}\n",
        "protocol/bridge.schema.json": "{}\n",
    }.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return source


@pytest.fixture
def node_tools(tmp_path, monkeypatch, builder):
    node = tmp_path / "node"
    npm = tmp_path / ("npm.cmd" if os.name == "nt" else "npm")
    node.touch()
    npm.touch()
    npm_cli = npm.parent / "node_modules" / "npm" / "bin" / "npm-cli.js" if os.name == "nt" else npm
    npm_cli.parent.mkdir(parents=True, exist_ok=True)
    npm_cli.touch()
    monkeypatch.setattr(builder.shutil, "which", lambda name: str(node if name == "node" else npm))
    return node, npm_cli


def test_build_cache_tracks_lock_sources_vendor_and_protocol(tmp_path, monkeypatch, builder, worker_source, node_tools):
    commands = []

    def run(command, *, cwd, check, shell, capture_output, text):
        commands.append((command, cwd, shell))
        if command[2] == "run":
            output = cwd / "dist" / "index.js"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("process.exit(0)\n", encoding="utf-8")

    monkeypatch.setattr(builder.subprocess, "run", run)
    data_dir = tmp_path / "data"
    runtime_root = builder.prepare_worker(worker_source, data_dir)
    assert runtime_root.parent == data_dir / "MaiCraft" / "runtime-cache"
    assert (runtime_root / "worker" / "vendor" / "local-package" / "index.js").is_file()
    assert (runtime_root / "protocol" / "bridge.schema.json").is_file()
    assert [command[0] for command in commands] == [
        (str(node_tools[0]), str(node_tools[1]), "ci", "--include=dev", "--ignore-scripts", "--no-audit", "--no-fund", "--install-links=true"),
        (str(node_tools[0]), str(node_tools[1]), "run", "build"),
    ]
    assert all(command[1] == runtime_root / "worker" and command[2] is False for command in commands)
    assert not (worker_source / "worker" / "node_modules").exists()
    assert not (worker_source / "worker" / "dist").exists()
    assert builder.prepare_worker(worker_source, data_dir) == runtime_root
    assert len(commands) == 2
    assert builder.prepare_worker(worker_source, data_dir, auto_build=False) == runtime_root
    assert len(commands) == 2

    for name in ("worker/package-lock.json", "worker/src/index.ts", "worker/vendor/local-package/index.js", "protocol/bridge.schema.json"):
        path = worker_source / name
        path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
        updated = builder.prepare_worker(worker_source, data_dir)
        assert updated != runtime_root
        runtime_root = updated
    assert len(commands) == 10


def test_missing_tools_and_disabled_build_report_actionable_errors(tmp_path, monkeypatch, builder, worker_source):
    monkeypatch.setattr(builder.shutil, "which", lambda name: None)
    with pytest.raises(FileNotFoundError, match="Node.js >=22"):
        builder.prepare_worker(worker_source, tmp_path / "data")
    monkeypatch.setattr(builder.shutil, "which", lambda name: "node" if name == "node" else None)
    with pytest.raises(FileNotFoundError, match="npm"):
        builder.prepare_worker(worker_source, tmp_path / "data")
    with pytest.raises(RuntimeError, match="worker.auto_build"):
        builder.prepare_worker(worker_source, tmp_path / "data", auto_build=False)


def test_build_failure_is_not_cached(tmp_path, monkeypatch, builder, worker_source, node_tools):
    def fail(command, **kwargs):
        raise subprocess.CalledProcessError(1, command, stderr="dependency installation failed")

    monkeypatch.setattr(builder.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="npm ci.*dependency installation failed"):
        builder.prepare_worker(worker_source, tmp_path / "data")
    assert not list((tmp_path / "data").rglob(".maicraft-worker-cache.json"))


def test_runtime_cache_cannot_be_inside_source(tmp_path, builder, worker_source):
    with pytest.raises(RuntimeError, match="data_dir.*源码目录之外"):
        builder.prepare_worker(worker_source, worker_source / "data")


def test_worker_symlink_is_rejected(tmp_path, builder, worker_source):
    link = worker_source / "worker" / "src" / "linked"
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("creating symlinks is unavailable")
    with pytest.raises(RuntimeError, match="符号链接"):
        builder.prepare_worker(worker_source, tmp_path / "data")
