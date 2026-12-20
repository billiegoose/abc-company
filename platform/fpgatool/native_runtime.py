"""Patched native simulator runtime; independent of CLI orchestration."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

def prepare_native_runtime(pipelinec: Path, *, state_dir: Path, toolchain_dir: Path) -> Path:
    """Prepare the same patched runtime for native simulation and development."""
    modules = ("pypeline.py", "PY_TO_LOGIC.py", "OPEN_TOOLS.py", "pypeline_sim.py",
               "AUTO_PIPELINE.py", "VHDL.py")
    patches = (
        "pypeline-native-clock-wires.patch",
        "pypeline-sim-factory-annotations.patch",
        "pypeline-boolop-instance-names.patch",
        "pipelinec-timing-snapshot-memory.patch",
        "pipelinec-shared-wire-reader-order.patch",
    )
    sources = [pipelinec / "src" / name for name in modules]
    patch_files = [toolchain_dir / "patches" / name for name in patches]
    digest = hashlib.sha256()
    for path in sources + patch_files:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    fingerprint = digest.hexdigest()
    compat = state_dir / "sim-runtime"
    stamp = compat / "fingerprint"
    if (stamp.is_file() and stamp.read_text() == fingerprint
            and all((compat / "src" / name).is_file() for name in modules)):
        return compat / "src"

    state_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=state_dir) as temp:
        staging = Path(temp)
        (staging / "src").mkdir()
        for source in sources:
            shutil.copy2(source, staging / "src" / source.name)
        for patch in patch_files:
            with (staging / f"{patch.stem}.log").open("w") as log:
                subprocess.run(["patch", "--batch", "--forward", "-p1", "-d", str(staging),
                                "-i", str(patch)], stdout=log, stderr=subprocess.STDOUT, check=True)
        # Drop old bytecode as well as sources when the toolchain or patches change.
        if compat.exists():
            shutil.rmtree(compat)
        staging.rename(compat)
    stamp.write_text(fingerprint)
    return compat / "src"
