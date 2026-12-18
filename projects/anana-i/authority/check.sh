#!/bin/sh
# Offline, software-only, per-process deadlines; no package installation.
set -eu
cd "$(dirname "$0")"
exec python3 check.py "$@"
