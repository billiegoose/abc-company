#!/usr/bin/env python3
"""Build the enhanced compiler from a Git checkout without changing that checkout."""

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path

from pipelinec_toolchain import (
    DEFAULT_PIPELINEC_ROOT,
    MANIFEST,
    PIPELINEC_PATCHES,
    PROFILE_ROOT,
    REPO_ROOT,
    verify_enhanced_compiler,
)


def managed_checkout(revision: str) -> Path:
    """Materialize only the manifest's base, without depending on a sibling clone."""
    cache = REPO_ROOT.parent.parent / ".cache" / "upstreams" / "PipelineC.git"
    if not cache.exists():
        cache.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "--bare", "--quiet", str(cache)], check=True)
    present = subprocess.run(
        ["git", "-C", str(cache), "cat-file", "-e", revision + "^{commit}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if present.returncode:
        lock = tomllib.loads((PROFILE_ROOT / "toolchain.lock.toml").read_text())
        subprocess.run([
            "git", "-C", str(cache), "fetch", "--depth", "1", "--no-tags",
            lock["pipelinec"]["repo"], revision,
        ], check=True)
    subprocess.run(
        ["git", "-C", str(cache), "update-ref", "refs/pins/asgard", revision], check=True
    )
    return cache


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", type=Path,
        help="explicit Git object database; defaults to the workspace's pinned managed cache",
    )
    args = parser.parse_args()
    root = DEFAULT_PIPELINEC_ROOT
    if root.exists():
        print(f"{verify_enhanced_compiler(root)}: {root}")
        return
    manifest = json.loads(MANIFEST.read_text())
    patches = []
    for entry in manifest["patches"]:
        patch = PIPELINEC_PATCHES / entry["file"]
        if not patch.is_file():
            raise SystemExit(
                f"missing compiler patch: {patch}; "
                "restore the tracked toolchains/asgard profile"
            )
        if hashlib.sha256(patch.read_bytes()).hexdigest() != entry["sha256"]:
            raise SystemExit(f"compiler patch checksum mismatch: {patch}")
        patches.append(patch)
    checkout = (
        args.checkout if args.checkout is not None
        else managed_checkout(manifest["base_revision"])
    )
    archive = subprocess.check_output(
        ["git", "-C", str(checkout), "archive", manifest["base_revision"]]
    )
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pipelinec-", dir=root.parent) as tmp:
        stage = Path(tmp) / "compiler"
        stage.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as contents:
            contents.extractall(stage, filter="data")
        for patch in patches:
            subprocess.run(["git", "apply", str(patch)], cwd=stage, check=True)
        identity = verify_enhanced_compiler(stage)
        shutil.move(stage, root)
    print(f"{identity}: {root}")


if __name__ == "__main__":
    main()
