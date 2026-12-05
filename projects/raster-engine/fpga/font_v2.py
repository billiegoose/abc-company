"""Host RFV2 validation/layout adapter, matching anana-regular/src/v2{,_tools}.py.

The binary is an independent user-data asset, never part of the scene image.
Hardware decoding and boot/reload use fpgatool's hardware.font_v2 package.
"""
from pathlib import Path
import struct
import json

HEADER_WORDS = 40
FONT_FLASH_BASE = 0x220000
SCENE_FLASH_BASE = 0x230000
FONT_FILENAME = 'Anana-Regular-v2.bin'
SCENE_FILENAME = 'scene.bin'
DEFAULT_FONT = Path(__file__).resolve().parents[1]/'fonts/Anana-Regular-v2.bin'
SCENE_FONT_METRICS = json.loads((Path(__file__).resolve().parents[1] / 'scene-font-metrics.json').read_text())
SCENE_FONTS = tuple(SCENE_FONT_METRICS)

def scene_font_name(scene):
    name = scene.get('font', DEFAULT_FONT.name)
    if not isinstance(name, str) or name not in SCENE_FONTS:
        raise ValueError('Unknown scene font')
    return name

def load_scene_font(scene):
    return load_font(DEFAULT_FONT.parent / scene_font_name(scene))


def validate_image(data):
    if len(data) != 4256:
        raise ValueError('font v2 image requires a 4256-byte font v2 image')
    words = struct.unpack('<1064I', data)
    if words[:4] != (0x32564652, 2, 160, 1024) or sum(words) & 0xffffffff:
        raise ValueError('invalid font v2 header or checksum')
    used, meta, crop, rows, kern, patterns = words[4:10]
    glyphs, crops, row_bytes, pattern_count, spacing, pages = words[10:16]
    limit = used // 4
    valid = (512 <= used <= 4096 and not used & 3
        and 1 <= glyphs <= 256 and meta + glyphs <= limit
        and 1 <= crops <= 32 and crop + (crops + 1)//2 <= limit
        and row_bytes <= 2048 and rows < limit and rows + (row_bytes + 3)//4 <= limit
        and kern + 128 <= limit and 1 <= pattern_count <= 512
        and patterns + pattern_count <= limit and spacing <= 31 and 1 <= pages <= 8
        and not any(words[17:24]))
    prefixes = set()
    for i in range(8):
        a, b = words[24 + 2*i:26 + 2*i]
        if i >= pages:
            valid = valid and not (a or b)
            continue
        prefix, base, overlay = a & 0xffff, (a >> 16) & 1023, (a >> 26) & 1
        first, count = b & 255, (b >> 8) & 511
        valid = (valid and not a >> 27 and prefix <= 0x10ff and prefix not in prefixes
            and base + (256 if overlay else 64) <= limit and not b >> 17
            and first > 0 and 1 <= count <= 255 and first + count <= glyphs)
        prefixes.add(prefix)
    if not valid:
        raise ValueError('invalid font v2 table bounds or Unicode directory')



class FontImage:
    """Independent binary decoder used to validate pixels, maps and row bounds."""
    def __init__(self, binary, *, line_height=32):
        validate_image(binary)
        if type(line_height) is not int or not 1 <= line_height <= 32:
            raise ValueError('Font line height must be 1..32 pixels')
        self.line_height = line_height
        words = struct.unpack('<1064I', binary)
        self.binary = bytes(binary)
        self.header, payload = words[:HEADER_WORDS], words[HEADER_WORDS:]
        meta, crop_base, rows, kern, patterns = words[5:10]
        self.payload = payload
        self.spacing = words[14]
        self.metadata = payload[meta:meta+words[10]]
        self.rows = []
        for descriptor in self.metadata:
            crop_id = (descriptor >> 11) & 31
            if crop_id >= words[11] or ((descriptor >> 26) & 31) > 21:
                raise ValueError('font v2 glyph has an invalid crop class or width')
            crop = (payload[crop_base+crop_id//2] >> (16*(crop_id%2))) & 65535
            top, height, mirror = crop & 31, (crop >> 5) & 63, bool(crop & 2048)
            stored = (height+1)//2 if mirror else height
            base, bank = descriptor & 2047, descriptor >> 31
            if crop >> 12 or top+height > 32 or base+stored > words[12]:
                raise ValueError('font v2 glyph has invalid vertical or row-pool bounds')
            decoded = [0]*32
            for y in range(height):
                offset = base + (min(y, height-1-y) if mirror else y)
                row_id = (payload[rows+offset//4] >> (8*(offset%4))) & 255
                index = bank*256+row_id
                if index >= words[13]:
                    raise ValueError('font v2 row references a pattern outside its dictionary')
                decoded[top+y] = payload[patterns+index] & ((1 << 21)-1)
            if any(decoded[self.line_height:]):
                raise ValueError('Font ink exceeds its declared line height')
            self.rows.append(tuple(decoded))
        self.kerning = tuple((payload[kern+i//8] >> (4*(i%8))) & 15 for i in range(1024))
        self.mapping = {}
        for page in range(words[15]):
            a, b = words[24+2*page:26+2*page]
            prefix, base, overlay = a & 65535, (a >> 16) & 1023, (a >> 26) & 1
            first, count = b & 255, (b >> 8) & 511
            for low in range(256):
                local = ((payload[base+low] >> 21) & 255 if overlay else
                         (payload[base+low//4] >> (8*(low%4))) & 255)
                if local < count:
                    self.mapping[prefix << 8 | low] = first+local

    def advance(self, left, right, spacing):
        a, b = self.metadata[left], self.metadata[right]
        return ((a >> 26) & 31) + spacing - self.kerning[((a >> 16) & 31)*32+((b >> 21) & 31)]



def load_font(path=None, *, line_height=None):
    path = Path(path or DEFAULT_FONT)
    if line_height is None:
        line_height = SCENE_FONT_METRICS.get(path.name, {}).get('lineHeight', 32)
    return FontImage(path.read_bytes(), line_height=line_height)
