"""Read host configuration without importing the command dispatcher."""
from pathlib import Path
import tomllib
from .errors import FPGAToolError


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def board_config(workspace: Path, name: str) -> dict:
    from .nix_boards import BoardError, board_config as evaluate_board
    try:
        return evaluate_board(workspace, name)
    except BoardError as exc:
        raise FPGAToolError(str(exc)) from exc
