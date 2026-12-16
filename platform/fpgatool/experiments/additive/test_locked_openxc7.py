import unittest
from copy import deepcopy

from locked_openxc7 import compare, omit_clock_root, preserves_parent, triplets


class FixtureResources:
    sites = {"SLICE_X0Y0": (0, 0), "SLICE_X0Y1": (0, 1)}
    tiles = {"X0Y0": 0}

    def bel(self, name):
        return 0, name.replace("/", ".")

    def tile_name(self, tile):
        return "X0Y0"

    def name(self, row):
        return row

    def tile_wires(self, tile):
        return ["SLICE_X0Y0.AQ"]

    def wire_name(self, tile, index):
        return "SITEWIRE/SLICE_X0Y0/AQ"

    def bel_site(self, name):
        _, label = name.split("/")
        return label.split(".")[0]


class LockedReplayTest(unittest.TestCase):
    chip = FixtureResources()

    def test_compare_detects_changed_io_standard(self):
        parent = {
            "cells": {"a_out": {"type": "PAD", "connections": {},
                               "attributes": {"NEXTPNR_BEL": "X0Y0/IOB_X0Y3.PAD",
                                              "IOSTANDARD": "LVCMOS33"}}},
            "ports": {},
            "netnames": {},
        }
        candidate = deepcopy(parent)
        candidate["cells"]["a_out"]["attributes"]["IOSTANDARD"] = "LVCMOS18"
        self.assertEqual(compare(parent, candidate, self.chip)["cells"], {"a_out": ["attributes"]})

    def test_compare_matches_site_and_tile_names(self):
        parent = {
            "cells": {"ff": {"type": "SLICE_FFX", "connections": {},
                             "attributes": {"NEXTPNR_BEL": "SLICE_X0Y0/AFF"}}},
            "ports": {},
            "netnames": {"net": {"bits": [1], "attributes": {"ROUTING": "SITEWIRE/SLICE_X0Y0/AQ;;5"}}},
        }
        candidate = deepcopy(parent)
        candidate["cells"]["ff"]["attributes"]["NEXTPNR_BEL"] = "X0Y0/SLICE_X0Y0.AFF"
        candidate["netnames"]["net"]["attributes"]["ROUTING"] = "X0Y0/SLICE_X0Y0.AQ;;5"
        self.assertFalse(any(compare(parent, candidate, self.chip).values()))
        self.assertFalse(any(compare(candidate, parent, self.chip).values()))

        candidate["cells"]["same_site"] = {
            "type": "SLICE_FFX", "connections": {}, "attributes": {"NEXTPNR_BEL": "X0Y0/SLICE_X0Y0.BFF"},
        }
        candidate["cells"]["other_site"] = {
            "type": "SLICE_FFX", "connections": {}, "attributes": {"NEXTPNR_BEL": "X0Y0/SLICE_X0Y1.AFF"},
        }
        diff = compare(parent, candidate, self.chip)
        self.assertEqual(diff["new_cells_in_parent_sites"], {"same_site": "X0Y0/SLICE_X0Y0.BFF"})

    def test_route_encoding_distinguishes_empty_and_malformed(self):
        self.assertEqual(triplets({"attributes": {"ROUTING": " "}}), [])
        with self.assertRaises(ValueError):
            triplets({"attributes": {"ROUTING": "wire;pip"}})

    def test_clock_control_keeps_every_arc(self):
        net = {"attributes": {"ROUTING": "root;;5;next;pip;5;last;second-pip;5"}}
        omit_clock_root({"netnames": {"u_a.clk": net}})
        self.assertEqual(triplets(net), [("next", "pip", "5"), ("last", "second-pip", "5")])

    def test_resume_requires_bound_routes_and_restricts_extensions(self):
        route = {"present": True, "added_bindings": [("sink", "pip")], "removed_bindings": [],
                 "added_pins": ["new_ff.D"], "removed_pins": []}
        changes = {"cells": {}, "ports": {}, "routes": {"u_a.data_out": route}, "new_cells_in_parent_sites": {}}
        self.assertTrue(preserves_parent(changes, "b"))
        self.assertFalse(preserves_parent(changes))
        self.assertFalse(preserves_parent(changes, "c"))
        route["removed_bindings"].append(("old_sink", "old_pip"))
        self.assertFalse(preserves_parent(changes, "b"))

    def test_compare_resolves_signal_ids_and_detects_predecessor_changes(self):
        def fixture(bit):
            return {
                "cells": {"ff": {"type": "SLICE_FFX", "parameters": {"INIT": "0"},
                                 "connections": {"Q": [bit]}, "port_directions": {"Q": "output"},
                                 "attributes": {"NEXTPNR_BEL": "SLICE_X0Y0/AFF"}}},
                "ports": {"a_out": {"bits": [bit], "direction": "output"}},
                "netnames": {"a_out": {"bits": [bit], "attributes": {"ROUTING": "root;;5;dst;pip;5"}}},
            }

        parent, reopened = fixture(2), fixture(6)
        self.assertFalse(any(compare(parent, reopened, self.chip).values()))
        reopened["cells"]["ff"]["parameters"]["INIT"] = "1"
        reopened["ports"].clear()
        reopened["netnames"]["a_out"]["attributes"]["ROUTING"] = "root;;5"
        diff = compare(parent, reopened, self.chip)
        self.assertEqual(diff["cells"], {"ff": ["parameters"]})
        self.assertEqual(diff["ports"], {"a_out": None})
        self.assertEqual(diff["routes"]["a_out"]["removed_bindings"], [("dst", "pip")])
