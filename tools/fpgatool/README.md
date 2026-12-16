# Compatibility boundary

The maintained host implementation is now `platform/fpgatool`, and compiler inputs live in `toolchains/fpgatool`.

This directory retains only the legacy Asgard-facing entry point and lab documentation link. Existing ignored build evidence and caches remain at their original paths. Recovery and reclamation recognize both storage generations; no automatic migration or deletion is required.

Run `./setup` from the workspace root to initialize the new native development environment.
