from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[2]
PREFIX = "maicraft/"


def verify(archive: Path) -> dict[str, object]:
    with zipfile.ZipFile(archive) as package:
        metadata = json.loads(package.read(PREFIX + "release-manifest.json"))
        expected = {PREFIX + name for name in metadata["files"]} | {PREFIX + "release-manifest.json"}
        names = package.namelist()
        if len(names) != len(expected) or set(names) != expected:
            raise ValueError("Archive members differ from the release manifest")
        for name, digest in metadata["files"].items():
            path = Path(name)
            if path.is_absolute() or path.drive or ".." in path.parts or "\\" in name:
                raise ValueError("Archive contains an unsafe path")
            if hashlib.sha256(package.read(PREFIX + name)).hexdigest() != digest:
                raise ValueError(f"Release checksum mismatch: {name}")
        return {"version": metadata["version"], "files": len(metadata["files"]), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}


def build(output: Path) -> Path:
    version = json.loads((ROOT / "_manifest.json").read_text(encoding="utf-8"))["version"]
    if version != tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]:
        raise ValueError("Python and manifest versions differ")
    if version != json.loads((ROOT / "worker/package.json").read_text(encoding="utf-8"))["version"]:
        raise ValueError("Worker and manifest versions differ")
    required = [
        "_manifest.json", "LICENSE", "plugin.py", "pyproject.toml", "uv.lock", "config.example.toml",
        "README.md", "TODO.md", "CHANGELOG.md", "THIRD_PARTY_NOTICES.md",
        "worker/package.json", "worker/package-lock.json", "worker/.npmrc", "worker/tsconfig.json",
        "worker/dist/index.js", "protocol/bridge.schema.json", "blueprints/signal-lamp.json",
        "plugin/automation.py", "plugin/telemetry.py",
    ]
    files = {name: (ROOT / name).read_bytes() for name in required}
    selections = {
        "plugin": {".py"}, "protocol": {".json"}, "blueprints": {".json"},
        "docs": {".md"}, "scripts/release": {".py"}, "worker/src": {".ts"},
        "worker/dist": {".js", ".map"}, "worker/scripts": {".mjs", ".ps1"},
        "worker/vendor": None,
    }
    for directory, extensions in selections.items():
        for path in (ROOT / directory).rglob("*"):
            relative = path.relative_to(ROOT)
            if not path.is_file() or any(part in {"__pycache__", "node_modules", "tests"} for part in relative.parts):
                continue
            if relative.as_posix().startswith(("worker/src/scripts/", "worker/dist/scripts/")) or path.name == "acceptance-vanilla.mjs":
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
                raise ValueError(f"Release input is outside the project: {relative}")
            if extensions is None or path.suffix in extensions:
                files[relative.as_posix()] = path.read_bytes()
    metadata = {"format": 1, "version": version, "distribution": "local-candidate", "files": {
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
    result = verify(archive)
    directory.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as package:
        metadata = json.loads(package.read(PREFIX + "release-manifest.json"))
        package.extractall(directory)
    project = directory / "maicraft"
    environment = {key: value for key, value in os.environ.items() if key not in {"UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "PYTHONPATH", "MAICRAFT_WORKER_CONFIG"}}
    commands = [
        [shutil.which("uv"), "sync", "--frozen", "--no-dev", "--python", sys.executable, *(["--offline"] if offline else [])],
        [shutil.which("npm"), "--prefix", "worker", "ci", "--ignore-scripts", "--no-audit", "--no-fund", *(["--offline"] if offline else [])],
        [shutil.which("npm"), "--prefix", "worker", "run", "build"],
        [shutil.which("npm"), "--prefix", "worker", "run", "check:protocol"],
        [shutil.which("npm"), "--prefix", "worker", "run", "check:native"],
    ]
    for command in commands:
        subprocess.run(command, cwd=project, env=environment, check=True)
    rebuilt = {
        path.relative_to(project).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (project / "worker/dist").rglob("*") if path.is_file()
    }
    expected = {name: digest for name, digest in metadata["files"].items() if name.startswith("worker/dist/")}
    generated = project / "worker/src/generated/protocol.ts"
    if rebuilt != expected or hashlib.sha256(generated.read_bytes()).hexdigest() != metadata["files"]["worker/src/generated/protocol.ts"]:
        raise RuntimeError("Clean build differs from packaged worker or generated protocol")
    interpreter = project / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    check = """
import importlib.util, json, sys, tomllib
from pathlib import Path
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
plans = sys.modules['maicraft_release.plugin.automation'].AutomationPlans(root)
assert set(plans.blueprints) == {'signal-lamp'}
print(json.dumps({'sdk_entrypoint': True, 'default_gates_disabled': True, 'installed_blueprint': True}))
"""
    subprocess.run([str(interpreter), "-c", check], cwd=project, env=environment, check=True)
    connection = tomllib.loads((project / "config.example.toml").read_text(encoding="utf-8"))["connection"]
    worker = {key: connection[key] for key in ("host", "port", "username", "auth", "version", "edition", "release", "experimental", "chat_cooldown_ms")}
    worker["profiles_folder"] = str(directory / "profiles")
    worker["version"] = "26.3"
    worker["experimental"] = False
    environment["MAICRAFT_WORKER_CONFIG"] = json.dumps(worker)
    process = subprocess.run([shutil.which("node"), "worker/dist/index.js"], cwd=project, env=environment, capture_output=True, text=True, encoding="utf-8", timeout=15)
    frames = [json.loads(line) for line in process.stdout.splitlines()]
    if process.returncode != 1 or len(frames) != 1 or frames[0]["payload"]["code"] != "unsupported_minecraft_version":
        raise RuntimeError("Clean worker version gate did not reject before connection")
    report = {**result, "python_dependencies": True, "node_dependencies": True, "build": True, "reproducible_worker": True, "protocol": True, "native_vectors": True, "sdk_entrypoint": True, "default_gates_disabled": True, "installed_blueprint": True, "worker_version_gate": True, "offline": offline}
    (directory / "smoke-results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build, verify, or clean-install a deterministic MaiCraft local release candidate.")
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("build")
    package.add_argument("--output", type=Path, default=ROOT / ".minecraft/releases")
    check = commands.add_parser("verify")
    check.add_argument("archive", type=Path)
    install = commands.add_parser("smoke")
    install.add_argument("archive", type=Path)
    install.add_argument("--directory", type=Path, required=True)
    install.add_argument("--offline", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "build":
        build(arguments.output.resolve())
        return
    if arguments.command == "verify":
        print(json.dumps(verify(arguments.archive.resolve())))
        return
    smoke(arguments.archive.resolve(), arguments.directory.resolve(), arguments.offline)


if __name__ == "__main__":
    main()
