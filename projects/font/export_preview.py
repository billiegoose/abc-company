#!/usr/bin/env python3
"""Compatibility entry point for scripts.export_preview."""
import sys
from scripts import export_preview as _implementation

if __name__ == "__main__":
    _implementation.export_preview()
else:
    sys.modules[__name__] = _implementation
