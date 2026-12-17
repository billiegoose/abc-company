#!/bin/bash
# Reuse Swift Testing bundled with standalone Apple Command Line Tools.
set -euo pipefail
cd "$(dirname "$0")/.."
flags=()
developer=$(/usr/bin/xcode-select -p)
frameworks="$developer/Library/Developer/Frameworks"
libraries="$developer/Library/Developer/usr/lib"
if [[ -f "$frameworks/Testing.framework/Testing" && -f "$libraries/lib_TestingInterop.dylib" ]]; then
    flags=(-Xswiftc -F -Xswiftc "$frameworks"
           -Xlinker -L -Xlinker "$libraries"
           -Xlinker -rpath -Xlinker "$frameworks"
           -Xlinker -rpath -Xlinker "$libraries")
fi
log=$(mktemp "${TMPDIR:-/tmp}/applepie-swift-test.XXXXXXXX")
trap 'rm -f "$log"' EXIT
# SwiftPM can otherwise exit successfully without executing Swift Testing.
swift test --jobs 2 ${flags[@]+"${flags[@]}"} 2>&1 | tee "$log"
if ! grep -Eq 'Test run with [1-9][0-9]* tests? .*passed' "$log"; then
    echo "ERROR: Swift Testing did not report a successful nonempty test run." >&2
    exit 1
fi
