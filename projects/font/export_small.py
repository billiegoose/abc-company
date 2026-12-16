#!/usr/bin/env python3
"""Compatibility entry point for scripts.export_small."""
import sys
from scripts import export_small as _implementation

if __name__ == "__main__":
    _implementation.export_small()
else:
    sys.modules[__name__] = _implementation
