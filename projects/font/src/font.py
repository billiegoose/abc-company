#!/usr/bin/env python3
"""Export Aseprite slices and render text using available glyphs."""
import argparse
from pathlib import Path
import subprocess
from .paths import ROOT, DEFAULT_SOURCE
from .defaults import SPACING, KERNING_SLACK, WIDEN_PAIRS
from .glyphs import (AutoKerning, GlyphCollection, compose, compose_pairs, contours,
    export_kerning_csv, horizontal_ink_metrics, layout_line, load_glyphs,
    parse_slice_codepoint, parse_slice_userdata, validate_slices)
from .pipeline import prepare_font

def render(text, source, output, aseprite, spacing=SPACING, layer="Glyphs", pairs=False,
           kerning_slack=KERNING_SLACK, widen_pairs=WIDEN_PAIRS):
    glyphs = load_glyphs(source, aseprite, layer)
    if kerning_slack or widen_pairs:
        kerning = prepare_font(glyphs, spacing, kerning_slack, widen_pairs).kerning
    else:
        kerning = AutoKerning(glyphs, spacing)
    # c=0 is the reserved missing-glyph artwork, not a mapped text character.
    # Keep it available for normal rendering but omit it from pair samples/CSV.
    sample_glyphs = (GlyphCollection(
        {code: image for code, image in glyphs.items() if code != 0},
        fixed_advances=getattr(glyphs, "fixed_advances", {}),
    ) if pairs else glyphs)
    image = compose_pairs(sample_glyphs, kerning) if pairs else compose(text, glyphs, kerning)
    image.save(output, format="PNG")
    if pairs:
        alphabet = [chr(code) for code in sorted(sample_glyphs)]
        csv_path = Path(output).with_name("kerning_pairs.csv")
        count = export_kerning_csv(csv_path, alphabet, sample_glyphs, kerning)
        print(f"Saved {csv_path} ({count} nonzero kerning pairs)")
    return image.size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "text",
        nargs="?",
        default="",
        help="Text to render; unsupported characters use .notdef (or are skipped if absent)",
    )
    parser.add_argument(
        "--source", type=Path, default=DEFAULT_SOURCE
    )
    parser.add_argument("--output", type=Path, default=Path("output.png"))
    parser.add_argument(
        "--aseprite",
        default="aseprite",
        help="Aseprite executable (default: aseprite on PATH)",
    )
    parser.add_argument("--pairs", action="store_true", help="Render every ordered pair of available glyphs")
    parser.add_argument("--spacing", type=int, default=SPACING,
                        help=f"Target edge gap and vertical search radius in pixels (default: {SPACING})")
    parser.add_argument("--kerning-slack", type=int, default=KERNING_SLACK, metavar="N",
                        help=f"Allow up to N extra pixels per pair to reduce classes (default: {KERNING_SLACK})")
    parser.add_argument("--widen-pairs", action="store_true", default=WIDEN_PAIRS,
                        help="Require adjacent-pair placement (default: off)")
    parser.add_argument("--layer", default="Glyphs", help="Artwork layer to export (default: Glyphs)")
    args = parser.parse_args()
    if args.spacing < 0 or args.kerning_slack < 0:
        parser.error("--spacing and --kerning-slack must be nonnegative")
    try:
        width, height = render(args.text, args.source, args.output, args.aseprite,
                               args.spacing, args.layer, args.pairs, args.kerning_slack, args.widen_pairs)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Saved {args.output} ({width}x{height})")


if __name__ == "__main__":
    main()
