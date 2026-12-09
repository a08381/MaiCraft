from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess


def prepare_worker(
    source_root: Path,
    data_dir: Path,
    *,
    auto_build: bool = True,
    logger: logging.Logger | None = None,
) -> Path:
    """Copy and optionally build the worker in MaiBot's data directory."""
    source_root = source_root.resolve()
    cache_root = (data_dir / "MaiCraft" / "runtime-cache").resolve()
    if cache_root.is_relative_to(source_root):
        raise RuntimeError("ctx.paths.data_dir 必须位于插件源码目录之外；worker 依赖和构建产物不能写入插件仓库")
    inputs: list[Path] = []
    for base in (source_root / "worker", source_root / "protocol"):
        if base.is_symlink():
            raise RuntimeError(f"Worker 源码目录不能是符号链接: {base}")
        if not base.is_dir():
            raise FileNotFoundError(f"Worker 源码目录不存在: {base}")
        for current, directories, filenames in os.walk(base, followlinks=False):
            current_path = Path(current)
            relative_dir = current_path.relative_to(source_root)
            if relative_dir == Path("worker"):
                for generated in ("node_modules", "dist"):
                    generated_path = current_path / generated
                    if generated_path.is_symlink():
                        raise RuntimeError(f"Worker 源码目录不能包含符号链接: {generated_path.relative_to(source_root)}")
                directories[:] = [name for name in directories if name not in {"node_modules", "dist"}]
            for name in directories:
                path = current_path / name
                if path.is_symlink():
                    raise RuntimeError(f"Worker 源码包含符号链接，无法安全准备运行目录: {path.relative_to(source_root)}")
            for name in filenames:
                path = current_path / name
                if path.is_symlink():
                    raise RuntimeError(f"Worker 源码包含符号链接，无法安全准备运行目录: {path.relative_to(source_root)}")
                inputs.append(path)
    inputs.sort(key=lambda path: path.relative_to(source_root).as_posix())
    digest = hashlib.sha256()
    for path in inputs:
        relative = path.relative_to(source_root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    source_hash = digest.hexdigest()

    node = shutil.which("node")
    if node is None:
        raise FileNotFoundError("启用 Minecraft 连接需要 Node.js >=22；请安装 Node.js 并确认 node 位于 MaiBot Runner 的 PATH 中")

    runtime_root = cache_root / source_hash
    marker = runtime_root / ".maicraft-worker-cache.json"
    worker_path = runtime_root / "worker" / "dist" / "index.js"
    if marker.is_file() and worker_path.is_file():
        try:
            cached = json.loads(marker.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cached = {}
        if cached.get("source_hash") == source_hash:
            return runtime_root

    if not auto_build:
        raise RuntimeError(
            "data_dir 中没有与当前 worker 源码匹配的已构建缓存；请启用 worker.auto_build，"
            "或先使用发布包内的运行时准备流程生成缓存"
        )

    npm = shutil.which("npm.cmd") if os.name == "nt" else shutil.which("npm")
    if npm is None:
        raise FileNotFoundError("worker.auto_build=true 需要 npm；请安装 Node.js/npm 并确认 npm 位于 MaiBot Runner 的 PATH 中")
    npm_path = Path(npm)
    npm_cli = npm_path.parent / "node_modules" / "npm" / "bin" / "npm-cli.js" if npm_path.suffix.lower() in {".cmd", ".ps1", ".bat"} else npm_path.resolve()
    if not npm_cli.is_file():
        raise FileNotFoundError(f"找不到 npm CLI: {npm_cli}；请检查 Node.js/npm 安装")

    if runtime_root.is_symlink():
        raise RuntimeError(f"运行缓存路径不能是符号链接: {runtime_root}")
    if runtime_root.exists():
        shutil.rmtree(runtime_root)
    (runtime_root / "worker").mkdir(parents=True)
    (runtime_root / "protocol").mkdir()
    for source in inputs:
        relative = source.relative_to(source_root)
        destination = runtime_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

    worker_dir = runtime_root / "worker"
    commands = (
        (node, str(npm_cli), "ci", "--include=dev", "--ignore-scripts", "--no-audit", "--no-fund", "--install-links=true"),
        (node, str(npm_cli), "run", "build"),
    )
    for command in commands:
        try:
            subprocess.run(command, cwd=worker_dir, check=True, shell=False, capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or "").strip()
            if logger is not None:
                logger.error("worker 构建命令失败 command=%s exit=%s: %s", " ".join(command[1:]), exc.returncode, detail)
            action = "npm ci" if command[2] == "ci" else "npm run build"
            suffix = f": {detail[-2000:]}" if detail else ""
            raise RuntimeError(f"Node worker 构建失败（{action}，退出码 {exc.returncode}）{suffix}") from exc

    if not worker_path.is_file():
        raise RuntimeError("Node worker 构建命令已结束，但未生成 worker/dist/index.js")
    marker.write_text(json.dumps({"source_hash": source_hash}, indent=2) + "\n", encoding="utf-8")
    return runtime_root
