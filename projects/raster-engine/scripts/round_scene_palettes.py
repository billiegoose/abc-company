#!/usr/bin/env python3
"""Round saved scene palette colors to the nearest RGB444 values."""
import argparse
import json
from pathlib import Path
import re

SCENES = Path(__file__).resolve().parents[1] / 'scenes'
HEX_COLOR = re.compile(r'#[0-9a-fA-F]{6}')



CALIBRATION_FIXTURES = {
    f"calibration-rgb444-v1-{name}.json"
    for name in ("red", "green", "blue", "neutral", "mixed", "validation")
}

def round_rgb444(color):
    if not isinstance(color, str) or not HEX_COLOR.fullmatch(color):
        raise ValueError(f'Expected #rrggbb color, got {color!r}')
    # RGB444 expands each nibble to an eight-bit channel by repeating it.
    # For integer inputs, (channel + 8) // 17 rounds to the nearest nibble.
    rounded = '#' + ''.join(f'{((int(color[i:i+2], 16) + 8) // 17) * 17:02x}'
                            for i in (1, 3, 5))
    return color if rounded == color.lower() else rounded


def round_scene(scene):
    changed = 0

    def update(container, key):
        nonlocal changed
        old = container[key]
        new = round_rgb444(old)
        if new != old:
            container[key] = new
            changed += 1

    for index in range(len(scene.get('palette', []))):
        update(scene['palette'], index)
    for layer in scene.get('layers', []):
        if layer.get('kind') != 'group':
            update(layer, 'color')
    for event in scene.get('paletteEvents', []):
        update(event, 'color')
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='report changes without writing')
    args = parser.parse_args()
    updates = []
    for path in sorted(SCENES.rglob('*.json')):
        # Preserve canonical calibration stimuli and their versioned digital references.
        if path.name in CALIBRATION_FIXTURES:
            continue
        original = path.read_text(encoding='utf-8')
        scene = json.loads(original)
        count = round_scene(scene)
        if not count:
            continue
        # Preserve the original formatting when only standalone color literals
        # change. Verify against the structurally edited scene before writing;
        # otherwise serialize the targeted edit instead of changing other data.
        text = re.sub(r'"(#[0-9a-fA-F]{6})"',
                      lambda m: '"' + round_rgb444(m.group(1)) + '"', original)
        if json.loads(text) != scene:
            text = json.dumps(scene, indent=2, ensure_ascii=False) + ('\n' if original.endswith('\n') else '')
        updates.append((path, text, count))
    for path, text, count in updates:
        print(f'{path.relative_to(SCENES)}: {count} palette colors {"would change" if args.dry_run else "rounded"}')
        if not args.dry_run:
            path.write_text(text, encoding='utf-8')
    print(f'{sum(count for _, _, count in updates)} colors in {len(updates)} scenes')


if __name__ == '__main__':
    main()
