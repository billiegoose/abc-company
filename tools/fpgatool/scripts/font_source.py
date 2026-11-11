"""Locate the workspace type foundry while retaining standalone checkout use."""
from pathlib import Path


def default_font_dir(tool_root: Path) -> Path:
    workspace_font = tool_root.parent.parent / 'libs' / 'red2-font'
    if (workspace_font / 'generate_font.py').is_file():
        return workspace_font
    return tool_root.parent / 'red2-font'
