# RECT/TEXT intermediate representation

The application-level graphics IR is independent of the Neo Y and X instruction sets. JSON editor scenes are normalized into this IR, then lowered into Y instructions and resources. The IR does not contain editor IDs, folders, or UI state.

## Instructions

Each instruction is exactly 16 bytes, little-endian. Bit offsets are measured from the least significant bit of the first byte.

| Field | Bit offset | Width |
|---|---:|---:|
| Opcode (RECT=0, TEXT=1; others reserved) | 0 | 2 |
| Layer | 2 | 6 |
| X (two's complement) | 8 | 16 |
| Y (two's complement) | 24 | 16 |
| Width | 40 | 16 |
| Height | 56 | 16 |

RECT suffix:

| Field | Bit offset | Width |
|---|---:|---:|
| Top-left radius | 72 | 12 |
| Top-right radius | 84 | 12 |
| Bottom-right radius | 96 | 12 |
| Bottom-left radius | 108 | 12 |
| Reserved (zero) | 120 | 8 |

TEXT suffix:

| Field | Bit offset | Width |
|---|---:|---:|
| Font index | 72 | 8 |
| UTF-8 byte offset | 80 | 24 |
| UTF-8 byte length | 104 | 24 |

RECT radii are normalized before encoding. Adjacent radius sums must not exceed their corresponding side. TEXT offsets refer to an immutable byte pool; identical snapshots are deduplicated. Malformed UTF-8 bytes retain the existing renderer's skip semantics. Text has transparent background. Higher layer indices win; layer zero is background. Geometry may extend beyond the viewport and is clipped during lowering.

## Resources

The in-memory SceneIR has dimensions, instruction bytes, RGB444 palette values (u16 when serialized), text bytes, and a font table. Font entries currently identify existing RFV2 font files by name; a content-addressed font identity and serialized resource/container ABI are deliberately not specified here. The current compiler supports up to 1920×1080, 64 palette entries, and 256 font indices. The editor JSON remains the authoring format.

Implementation: tools/rect_text.py; lowering: tools/translate_scene.py. Run `python3 tools/test_rect_text.py` for binary IR tests and `bun test tests/scene-frame.test.ts` for pixel equivalence.
