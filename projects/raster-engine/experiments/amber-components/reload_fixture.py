"""Construct distinct valid RDC1 files with provably identical visible pixels."""
from dataclasses import replace
import hashlib
import struct

from scripts.rounded_pixel_reference import RoundedPixelReference


def equivalent_files(image, scene, font):
    reference = RoundedPixelReference(scene, font)
    visible = set()
    for row in range(1080):
        visible.update(reference.render(row))
    unused = sorted(set(range(1, 64)) - visible)
    if not unused:
        raise ValueError('No invisible non-background palette entry for reload isolation')
    index = unused[-1]
    palette = list(image.palette)
    palette[index] ^= 1
    alternate = replace(image, palette=tuple(palette))
    a, b = image.to_bytes(), alternate.to_bytes()
    assert len(a) == len(b) and a != b
    assert a[0x200:] == b[0x200:]
    assert all(image.palette[layer] == alternate.palette[layer] for layer in visible)
    assert struct.unpack_from('<I', a, 24) != struct.unpack_from('<I', b, 24)
    assert hashlib.blake2s(a, digest_size=16).digest() != hashlib.blake2s(b, digest_size=16).digest()
    return a, b, index
