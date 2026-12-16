"""Resource names from the pinned nextpnr Himbächel Xilinx chip database."""

from functools import lru_cache
import hashlib
import re
import struct


class ChipResources:
    def __init__(self, chipdb, constids, expected_digest):
        # The fingerprint gates the packed layouts from this revision's
        # himbaechel/chipdb.h and himbaechel/uarch/xilinx/extra_data.h.
        self.blob = chipdb.read_bytes()
        if hashlib.sha256(self.blob).hexdigest() != expected_digest:
            raise ValueError("OpenXC7 chip database differs from the specimen")
        chip = self.pointer(0)
        magic, _, self.width, _ = self.read("<4i", chip)
        if magic != 0x00CA7CA7 or self.string(self.pointer(chip + 16)) != "xilinx":
            raise ValueError("Expected a Himbächel Xilinx chip database")
        id_table = self.pointer(chip + 76)
        self.ids = [""] + re.findall(r"^\s*X\((\w+)\)", constids, re.M)
        if len(self.ids) != self.read("<i", id_table)[0]:
            raise ValueError("Constids differ from the OpenXC7 database")
        self.ids += [self.string(self.pointer(offset)) for offset in self.rows(id_table + 4, 4)]
        self.tile_types = self.rows(chip + 28, 40)
        self.tile_instances = self.rows(chip + 36, 16)
        self.tile_shapes = self.rows(chip + 52, 12)
        self.tiles = {self.tile_name(tile): tile for tile in range(len(self.tile_instances))}
        self.sites = {
            site: (tile, index)
            for tile in range(len(self.tile_instances))
            for index, site in enumerate(self.tile_sites(tile))
        }
        package, = (row for row in self.rows(chip + 60, 16)
                    if self.name(row).lower() == "cpg236")
        self.package = {}
        for row in self.rows(package + 4, 28):
            pin, tile, bel = self.read("<3i", row)
            self.package[self.ids[pin]] = (self.tiles[self.ids[tile]], self.ids[bel])

    def read(self, fmt, offset):
        return struct.unpack_from(fmt, self.blob, offset)

    def pointer(self, offset):
        return offset + self.read("<i", offset)[0]

    def rows(self, offset, size):
        displacement, count = self.read("<2i", offset)
        start = offset + displacement
        return range(start, start + size * count, size)

    def string(self, offset):
        return self.blob[offset:self.blob.index(b"\0", offset)].decode()

    def name(self, offset):
        return self.ids[self.read("<i", offset)[0]]

    @lru_cache(maxsize=None)
    def tile_sites(self, tile):
        extra = self.pointer(self.tile_instances[tile] + 12)
        sites = []
        for row in self.rows(extra + 8, 24):
            name, x, y = self.read("<ihh", row)
            sites.append(f"{self.ids[name]}_X{x}Y{y}")
        return tuple(sites)

    def tile_name(self, tile):
        return f"{self.name(self.tile_instances[tile])}X{tile % self.width}Y{tile // self.width}"

    def type_row(self, tile):
        return self.tile_types[self.read("<i", self.tile_instances[tile] + 4)[0]]

    @lru_cache(maxsize=None)
    def tile_wires(self, tile):
        return tuple(self.name(row) for row in self.rows(self.type_row(tile) + 12, 48))

    def wire_name(self, tile, wire):
        shape = self.read("<i", self.tile_instances[tile] + 8)[0]
        mapping = self.rows(self.tile_shapes[shape], 6)
        if wire < len(mapping):
            dx, dy, index = self.read("<hhH", mapping[wire])
            # MODE_TILE_WIRE and MODE_IS_ROOT keep this wire's identity.
            if dx not in (0x7000, 0x7001):
                tile, wire = tile + dy * self.width + dx, index
        row = self.rows(self.type_row(tile) + 12, 48)[wire]
        _, kind, _, _, site = self.read("<5i", row)
        name = self.name(row)
        if self.ids[kind] in ("INTENT_SITE_WIRE", "INTENT_SITE_GND") and 0 <= site < len(self.tile_sites(tile)):
            return f"SITEWIRE/{self.tile_sites(tile)[site]}/{name.split('.', 1)[-1]}"
        return f"{self.tile_name(tile)}/{name}"

    def edge(self, pip):
        tile, source, dest = self.pip_wires(pip)
        return self.wire_name(tile, source), self.wire_name(tile, dest)

    def pip_wires(self, pip):
        tile_name, dest, source, *_ = pip.split("/")
        tile = self.tiles[tile_name]
        wires = self.tile_wires(tile)
        return tile, wires.index(source), wires.index(dest)

    @lru_cache(maxsize=None)
    def pip_site_keys(self, type_row):
        keys = {}
        for row in self.rows(type_row + 20, 24):
            source, dest = self.read("<2i", row)
            site_key, = self.read("<i", self.pointer(row + 20))
            if site_key >= 0:
                keys.setdefault((source, dest), set()).add((site_key >> 8) & 0xFFFF)
        return keys

    def pip_sites(self, pip):
        tile, source, dest = self.pip_wires(pip)
        # A LUT route-through has a site key even when both endpoints are
        # fabric wires. Site entrances/exits can lack a key but expose their
        # site in a canonical SITEWIRE endpoint.
        sites = {self.tile_sites(tile)[key]
                 for key in self.pip_site_keys(self.type_row(tile)).get((source, dest), ())}
        wires = (self.wire_name(tile, source), self.wire_name(tile, dest))
        sites.update(wire.split("/")[1] for wire in wires if wire.startswith("SITEWIRE/"))
        return sites

    def bel(self, name):
        site, bel = name.split("/")
        tile, index = self.sites[site]
        row, = (row for row in self.rows(self.type_row(tile) + 4, 36)
                if (self.read("<i", row + 16)[0] >> 8) & 0xFFFF == index
                and self.name(self.pointer(row + 32)) == bel)
        return tile, row

    def bel_site(self, name):
        prefix, bel = name.split("/")
        if prefix in self.sites:
            return prefix
        tile = self.tiles[prefix]
        row, = (row for row in self.rows(self.type_row(tile) + 4, 36) if self.name(row) == bel)
        index = (self.read("<i", row + 16)[0] >> 8) & 0xFFFF
        sites = self.tile_sites(tile)
        return sites[index] if index < len(sites) else None

    def pin_wire(self, bel, pin):
        tile, row = self.bel(bel)
        wire, = (self.read("<i", entry + 4)[0] for entry in self.rows(row + 24, 12)
                 if self.name(entry) == pin)
        return self.wire_name(tile, wire)

    def package_site(self, pin):
        tile, bel = self.package[pin]
        row, = (row for row in self.rows(self.type_row(tile) + 4, 36) if self.name(row) == bel)
        site = (self.read("<i", row + 16)[0] >> 8) & 0xFFFF
        return self.tile_sites(tile)[site]
