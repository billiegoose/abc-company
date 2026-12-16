# FPGA compiler toolchain

This directory owns the pinned compiler environment, compiler patches, synthesis and implementation stages, and compiler-side transformations. Host orchestration lives in `platform/fpgatool`; the root `./fpga` and `./setup` commands remain the supported workspace interfaces.

The typed Nix registry remains under `nix/targets`. Compiler source selections must remain explicit and independent of host orchestration, generated artifacts, and private lab state.
