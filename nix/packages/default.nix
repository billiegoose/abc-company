{ toolchain, system }:
# Re-export the original derivations, not wrappers or a second toolchain.
toolchain.packages.${system}
