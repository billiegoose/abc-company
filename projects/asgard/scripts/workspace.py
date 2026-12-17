"""First-party host tools and the independently pinned Asgard backend profile."""
from pathlib import Path


def toolchain_root(repo: Path) -> Path:
    profile = repo.parent.parent / 'toolchains/asgard'
    if (profile / 'toolchain.lock.toml').is_file():
        return profile
    return repo / 'tools/fpgatool'


def fpgatool_script(repo: Path) -> Path:
    shared = repo.parent.parent / 'platform/fpgatool/fpgatool.py'
    return shared if shared.is_file() else repo / 'tools/fpgatool/fpgatool.py'
