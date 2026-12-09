import importlib.util
import json
import zipfile
from pathlib import Path

import pytest


@pytest.fixture
def release(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    spec = importlib.util.spec_from_file_location(
        "maicraft_release_test", Path(__file__).resolve().parents[1] / "scripts/release/release.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", source)
    files = {
        "_manifest.json": '{"version":"0.1.0"}',
        "pyproject.toml": '[project]\nversion = "0.1.0"\n',
        "worker/package.json": '{"version":"0.1.0"}',
        "worker/package-lock.json": '{"lockfileVersion":3}',
        "worker/.npmrc": "install-links=true\n",
        "worker/tsconfig.json": "{}",
        "worker/src/index.ts": "export {};\n",
        "worker/vendor/package/index.js": "export {};\n",
        "worker/src/tests/worker.test.ts": "test source excluded\n",
        "worker/src/scripts/test-server.ts": "test server excluded\n",
        "worker/scripts/generate-protocol.mjs": "export {};\n",
        "protocol/bridge.schema.json": "{}",
        "blueprints/signal-lamp.json": "{}",
        "plugin.py": "",
        "plugin/automation.py": "",
        "plugin/telemetry.py": "",
        "plugin/worker_build.py": "",
        "LICENSE": "MIT\n",
        "uv.lock": "version = 1\n",
        "config.example.toml": "[connection]\nenabled = false\n",
        "README.md": "MaiCraft\n",
        "TODO.md": "",
        "CHANGELOG.md": "",
        "THIRD_PARTY_NOTICES.md": "",
    }
    for name, contents in files.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    return module


@pytest.mark.parametrize("tag", ["0.1.0", "v0.1.0"])
def test_release_archive_contains_only_source_and_matches_manifest(release, tmp_path, tag):
    archive = release.build(tmp_path / "output", tag)
    result = release.verify(archive)
    assert result["version"] == "0.1.0"
    with zipfile.ZipFile(archive) as package:
        metadata = json.loads(package.read("maicraft/release-manifest.json"))
        assert metadata["tag"] == tag
        assert metadata["distribution"] == "maibot-plugin-marketplace"
        assert {
            "worker/src/index.ts", "worker/package-lock.json", "worker/.npmrc",
            "worker/vendor/package/index.js", "protocol/bridge.schema.json", "plugin/worker_build.py",
        } <= metadata["files"].keys()
        assert not any("/tests/" in name or "test-server" in name for name in metadata["files"])
        assert all(info.external_attr >> 16 & 0o170000 == 0o100000 for info in package.infolist())
        assert not any(part in {"node_modules", "dist"} for name in metadata["files"] for part in name.split("/"))
    assert (tmp_path / "output/SHA256SUMS").read_text(encoding="utf-8") == f"{result['sha256']}  {archive.name}\n"


def test_release_rejects_a_tag_that_differs_from_manifest(release, tmp_path):
    with pytest.raises(ValueError, match="tag.*does not match"):
        release.build(tmp_path / "output", "v0.2.0")


@pytest.mark.parametrize("artifact", ["worker/node_modules", "worker/dist", "config.toml"])
def test_release_rejects_build_artifacts_and_local_config(release, tmp_path, artifact):
    path = release.ROOT / artifact
    if artifact == "config.toml":
        path.write_text("", encoding="utf-8")
    else:
        path.mkdir()
    with pytest.raises(ValueError, match="must not contain"):
        release.build(tmp_path / "output")


def test_release_rejects_source_symlinks(release, tmp_path):
    link = release.ROOT / "worker/src/linked.ts"
    try:
        link.symlink_to(release.ROOT / "worker/src/index.ts")
    except OSError as error:
        pytest.skip(f"Creating symlinks is unavailable on this host: {error}")
    with pytest.raises(ValueError, match="symlink"):
        release.build(tmp_path / "output")


@pytest.mark.parametrize("member", ["worker/vendor/package/index.js", "release-manifest.json"])
def test_release_verify_rejects_symlink_zip_members(release, tmp_path, member):
    archive = release.build(tmp_path / "output")
    unsafe = tmp_path / "symlink.zip"
    with zipfile.ZipFile(archive) as original, zipfile.ZipFile(unsafe, "w") as changed:
        for entry in original.infolist():
            if entry.filename == f"maicraft/{member}":
                entry.create_system = 3
                entry.external_attr = 0o120777 << 16
            changed.writestr(entry, original.read(entry.filename))
    with pytest.raises(ValueError, match="symlink"):
        release.verify(unsafe)
