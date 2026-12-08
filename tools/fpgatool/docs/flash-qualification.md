# Basys 3 flash transport qualification

Candidate targets: flash-spi-read, flash-spi-write, flash-dspi-read,
flash-qspi-read and flash-qspi-write. Build admission is not permission to
access a board. Physical qualification and exact-artifact evidence are separate.

**Safety boundary:** the final sector at 0x3f0000 is inside the current MFS1
allocation region. Historical examples call it reserved, but the allocator
makes no such guarantee. Do not erase it or load write-capable firmware until
a current complete flash backup, journal audit and explicit authorization
establish the safe operation and restoration plan. The text at 0x3e0000
may already be an indexed ebook; do not overwrite it to prepare a read test.
QSPI boot can conditionally set nonvolatile CR[1]; that is a separate effect
requiring prior authorization. Do not persist any qualification bitstream
in the configuration region.
