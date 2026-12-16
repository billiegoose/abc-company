#!/usr/bin/env python3
"""Compatibility entry point for scripts.import_chikarego2."""
import sys
from scripts import import_chikarego2 as _implementation

if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
