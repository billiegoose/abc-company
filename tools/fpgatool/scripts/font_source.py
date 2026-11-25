"""Locate the workspace type foundry while retaining standalone checkout use."""
from pathlib import Path


def default_font_dir(tool_root: Path) -> Path:
    workspace_font = tool_root.parent.parent / 'libs' / 'anana-regular'
    if (workspace_font / 'generate_font.py').is_file():
        return workspace_font
    return tool_root.parent / 'anana-regular'
