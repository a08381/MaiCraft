"""Run worker tests in an isolated copy outside the plugin checkout."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def npm_cli_path(node: Path, npm: Path) -> Path | None:
    node_dir = node.resolve().parent
    npm_path = npm.resolve()
    candidates = (
        node_dir / "node_modules" / "npm" / "bin" / "npm-cli.js",
        npm_path if npm_path.suffix.lower() == ".js" else Path(),
        npm_path.parent / "node_modules" / "npm" / "bin" / "npm-cli.js",
        npm_path.parent.parent / "node_modules" / "npm" / "bin" / "npm-cli.js",
    )
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def main() -> int:
    node_command = shutil.which("node")
    npm_command = shutil.which("npm")
    if not node_command or not npm_command:
        print("MaiCraft worker tests require both Node.js and npm on PATH.", file=sys.stderr)
        return 2

    node = Path(node_command)
    npm = Path(npm_command)
    npm_cli = npm_cli_path(node, npm)
    if npm_cli is None:
        print(f"Could not locate npm-cli.js for {npm}.", file=sys.stderr)
        return 2

    worker_source = ROOT / "worker"
    protocol_source = ROOT / "protocol"
    with tempfile.TemporaryDirectory(prefix="maicraft-worker-tests-") as temporary:
        workspace = Path(temporary).resolve()
        if workspace == ROOT or ROOT in workspace.parents:
            print("The system temporary directory must be outside the MaiCraft checkout.", file=sys.stderr)
            return 2

        worker_copy = workspace / "worker"
        shutil.copytree(
            worker_source,
            worker_copy,
            ignore=lambda directory, names: (
                {name for name in names if name in {"node_modules", "dist"}}
                if Path(directory).resolve() == worker_source.resolve()
                else set()
            ),
        )
        shutil.copytree(protocol_source, workspace / "protocol")

        for arguments in (("ci",), ("test",)):
            completed = subprocess.run(
                [str(node), str(npm_cli), *arguments],
                cwd=worker_copy,
                check=False,
                shell=False,
            )
            if completed.returncode != 0:
                print(f"npm {' '.join(arguments)} failed with exit code {completed.returncode}.", file=sys.stderr)
                return completed.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
