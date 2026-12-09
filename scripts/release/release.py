from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[2]
PREFIX = "maicraft/"


def verify(archive: Path) -> dict[str, object]:
    with zipfile.ZipFile(archive) as package:
        metadata = json.loads(package.read(PREFIX + "release-manifest.json"))
        if metadata.get("tag") not in {metadata["version"], f"v{metadata['version']}"}:
            raise ValueError("Release tag must match the manifest version, with an optional v prefix")
        if json.loads(package.read(PREFIX + "_manifest.json"))["version"] != metadata["version"]:
            raise ValueError("Release metadata version differs from _manifest.json")
        expected = {PREFIX + name for name in metadata["files"]} | {PREFIX + "release-manifest.json"}
        names = package.namelist()
        if len(names) != len(expected) or set(names) != expected:
            raise ValueError("Archive members differ from the release manifest")
        for entry in package.infolist():
            if entry.external_attr >> 16 & 0o170000 == 0o120000:
                raise ValueError(f"Archive contains a symlink: {entry.filename}")
        for name, digest in metadata["files"].items():
            path = Path(name)
            if path.is_absolute() or path.drive or ".." in path.parts or "\\" in name:
                raise ValueError("Archive contains an unsafe path")
            if name == "config.toml" or any(part in {"node_modules", "dist"} for part in path.parts):
                raise ValueError(f"Archive contains a build artifact or local configuration: {name}")
            if hashlib.sha256(package.read(PREFIX + name)).hexdigest() != digest:
                raise ValueError(f"Release checksum mismatch: {name}")
        return {"version": metadata["version"], "files": len(metadata["files"]), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}


def assert_clean_source_tree() -> None:
    for path in (ROOT / "worker" / "node_modules", ROOT / "worker" / "dist", ROOT / "config.toml"):
        if path.exists() or path.is_symlink():
            raise ValueError(f"Release source tree must not contain {path.relative_to(ROOT)}")
    for directory, subdirectories, filenames in os.walk(ROOT, followlinks=False):
        current = Path(directory)
        relative = current.relative_to(ROOT)
        if relative.parts and relative.parts[0] == ".git":
            subdirectories[:] = []
            continue
        for name in [*subdirectories, *filenames]:
            path = current / name
            if path.is_symlink():
                raise ValueError(f"Release source tree contains a symlink: {path.relative_to(ROOT)}")


def build(output: Path, tag: str | None = None) -> Path:
    if output.resolve().is_relative_to(ROOT):
        raise ValueError("Release output must be outside the plugin source tree")
    assert_clean_source_tree()
    version = json.loads((ROOT / "_manifest.json").read_text(encoding="utf-8"))["version"]
    tag = tag or f"v{version}"
    if tag not in {version, f"v{version}"}:
        raise ValueError(f"Release tag {tag!r} does not match manifest version {version!r}")
    if version != tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]:
        raise ValueError("Python and manifest versions differ")
    if version != json.loads((ROOT / "worker/package.json").read_text(encoding="utf-8"))["version"]:
        raise ValueError("Worker and manifest versions differ")
    required = [
        "_manifest.json", "LICENSE", "plugin.py", "pyproject.toml", "uv.lock", "config.example.toml",
        "README.md", "TODO.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md",
        "worker/package.json", "worker/package-lock.json", "worker/.npmrc", "worker/tsconfig.json",
        "protocol/bridge.schema.json", "blueprints/signal-lamp.json",
        "plugin/automation.py", "plugin/telemetry.py",
    ]
    files = {name: (ROOT / name).read_bytes() for name in required}
    selections = {
        "plugin": {".py"}, "protocol": {".json"}, "blueprints": {".json"},
        "docs": {".md"}, "scripts/release": {".py"}, "worker/src": {".ts"},
        "worker/scripts": {".mjs", ".ps1"},
        "worker/vendor": None,
    }
    for directory, extensions in selections.items():
        for path in (ROOT / directory).rglob("*"):
            relative = path.relative_to(ROOT)
            if path.is_symlink():
                raise ValueError(f"Release input is a symlink: {relative}")
            if not path.is_file() or any(part in {"__pycache__", "node_modules", "dist", "tests"} for part in relative.parts):
                continue
            if relative.as_posix().startswith(("worker/src/scripts/", "worker/dist/scripts/")) or path.name == "acceptance-vanilla.mjs":
                continue
            if not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"Release input is outside the project: {relative}")
            if extensions is None or path.suffix in extensions:
                files[relative.as_posix()] = path.read_bytes()
    metadata = {"format": 1, "version": version, "tag": tag, "distribution": "maibot-plugin-marketplace", "files": {
        name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())
    }}
    files["release-manifest.json"] = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"MaiCraft-{version}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            package.writestr(entry, data, compresslevel=9)
    result = verify(archive)
    (output / "SHA256SUMS").write_text(f"{result['sha256']}  {archive.name}\n", encoding="utf-8")
    print(json.dumps({"archive": str(archive), **result}, ensure_ascii=False))
    return archive


def smoke(archive: Path, directory: Path, offline: bool) -> None:
    if directory.resolve().is_relative_to(ROOT):
        raise ValueError("Smoke directory must be outside the plugin source tree")
    result = verify(archive)
    directory.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as package:
        metadata = json.loads(package.read(PREFIX + "release-manifest.json"))
        package.extractall(directory)
    project = directory / "maicraft"
    environment = {key: value for key, value in os.environ.items() if key not in {"UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "PYTHONPATH", "MAICRAFT_WORKER_CONFIG"}}
    environment["UV_PROJECT_ENVIRONMENT"] = str(directory / "python-environment")
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if offline:
        environment["npm_config_offline"] = "true"
    uv = shutil.which("uv")
    if uv is None:
        raise RuntimeError("smoke requires uv on PATH")
    subprocess.run([uv, "sync", "--frozen", "--no-dev", "--python", sys.executable, *(["--offline"] if offline else [])], cwd=project, env=environment, check=True, shell=False)
    interpreter = directory / "python-environment" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    check = """
import asyncio, importlib.util, json, os, sys, tomllib
from pathlib import Path
from maibot_sdk import PluginContext
from maibot_sdk.context import PluginPaths
root = Path.cwd()
spec = importlib.util.spec_from_file_location('maicraft_release', root / 'plugin.py', submodule_search_locations=[str(root)])
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
plugin = module.create_plugin()
config = tomllib.loads((root / 'config.example.toml').read_text(encoding='utf-8'))
assert config == plugin.get_default_config()
plugin.set_plugin_config(config)
assert not plugin.config.connection.enabled
assert not plugin.config.connection.actions_enabled
assert not plugin.config.models.enabled
assert not plugin.config.automation.enabled
assert all(not value for key, value in config['permissions'].items() if key.startswith('allow_'))
async def disabled_lifecycle():
    async def rpc(method, plugin_id, payload):
        return {'accepted': True}
    plugin._set_context(PluginContext('maicraft.minecraft-adapter', rpc_call=rpc,
        paths=PluginPaths(data_dir=Path(sys.argv[1]), runtime_dir=Path(sys.argv[1]) / 'ipc')))
    original_path = os.environ.get('PATH', '')
    os.environ['PATH'] = ''
    await plugin.on_load()
    assert plugin._worker is None
    await plugin.on_unload()
    os.environ['PATH'] = original_path
asyncio.run(disabled_lifecycle())
plans = sys.modules['maicraft_release.plugin.automation'].AutomationPlans(root)
assert set(plans.blueprints) == {'signal-lamp'}
from maicraft_release.plugin.worker_build import prepare_worker
worker_root = prepare_worker(root, Path(sys.argv[1]), logger=__import__('logging').getLogger('maicraft-release-smoke'))
assert (worker_root / 'worker' / 'dist' / 'index.js').is_file()
assert not (root / 'worker' / 'node_modules').exists()
assert not (root / 'worker' / 'dist').exists()
Path(sys.argv[2]).write_text(str(worker_root), encoding='utf-8')
print(json.dumps({'sdk_entrypoint': True, 'default_gates_disabled': True, 'installed_blueprint': True}))
"""
    data_dir = directory / "data"
    runtime_path_file = directory / "runtime-path.txt"
    subprocess.run([str(interpreter), "-B", "-c", check, str(data_dir), str(runtime_path_file)], cwd=project, env=environment, check=True, shell=False)
    worker_root = Path(runtime_path_file.read_text(encoding="utf-8"))
    connection = tomllib.loads((project / "config.example.toml").read_text(encoding="utf-8"))["connection"]
    worker = {key: connection[key] for key in ("host", "port", "username", "auth", "version", "edition", "release", "experimental", "chat_cooldown_ms")}
    worker["profiles_folder"] = str(directory / "profiles")
    worker["version"] = "26.3"
    worker["experimental"] = False
    environment["MAICRAFT_WORKER_CONFIG"] = json.dumps(worker)
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("smoke requires Node.js on PATH")
    for script, arguments in (("generate-protocol.mjs", ["--check"]), ("check-native-dependencies.mjs", [])):
        subprocess.run([node, str(worker_root / "worker" / "scripts" / script), *arguments], cwd=worker_root / "worker", env=environment, check=True, shell=False)
    worker_path = worker_root / "worker" / "dist" / "index.js"
    process = subprocess.run([node, str(worker_path)], cwd=worker_root / "worker", env=environment, capture_output=True, text=True, encoding="utf-8", timeout=15, shell=False)
    frames = [json.loads(line) for line in process.stdout.splitlines()]
    if process.returncode != 1 or len(frames) != 1 or frames[0]["payload"]["code"] != "unsupported_minecraft_version":
        raise RuntimeError("Clean worker version gate did not reject before connection")
    installed = {path.relative_to(project).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in project.rglob("*") if path.is_file()}
    expected = {**metadata["files"], "release-manifest.json": hashlib.sha256((project / "release-manifest.json").read_bytes()).hexdigest()}
    if installed != expected or any(path.is_symlink() for path in project.rglob("*")):
        raise RuntimeError("Smoke changed the installed plugin source tree or created a symlink")
    report = {**result, "python_dependencies": True, "data_dir_worker_build": True, "source_tree_clean": True, "protocol": True, "native_vectors": True, "sdk_entrypoint": True, "disabled_lifecycle_without_node": True, "default_gates_disabled": True, "installed_blueprint": True, "worker_version_gate": True, "offline": offline}
    (directory / "smoke-results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build, verify, or clean-install a deterministic MaiCraft local release candidate.")
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("build")
    package.add_argument("--output", type=Path, default=Path(tempfile.gettempdir()) / "MaiCraft" / "releases")
    package.add_argument("--tag", help="GitHub release tag (manifest version, optionally prefixed with v)")
    check = commands.add_parser("verify")
    check.add_argument("archive", type=Path)
    install = commands.add_parser("smoke")
    install.add_argument("archive", type=Path)
    install.add_argument("--directory", type=Path, required=True)
    install.add_argument("--offline", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "build":
        build(arguments.output.resolve(), arguments.tag)
        return
    if arguments.command == "verify":
        print(json.dumps(verify(arguments.archive.resolve())))
        return
    smoke(arguments.archive.resolve(), arguments.directory.resolve(), arguments.offline)


if __name__ == "__main__":
    main()
