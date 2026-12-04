import unittest
from copy import deepcopy

from locked_openxc7 import compare, omit_clock_root, triplets


class LockedReplayTest(unittest.TestCase):
    def test_compare_detects_changed_io_standard(self):
        parent = {
            "cells": {"a_out": {"type": "PAD", "connections": {},
                               "attributes": {"NEXTPNR_BEL": "IOB_X0Y3/IOB33S.PAD",
                                              "IOSTANDARD": "LVCMOS33"}}},
            "ports": {},
            "netnames": {},
        }
        candidate = deepcopy(parent)
        candidate["cells"]["a_out"]["attributes"]["IOSTANDARD"] = "LVCMOS18"
        self.assertEqual(compare(parent, candidate)["cells"], {"a_out": ["attributes"]})

    def test_route_encoding_distinguishes_empty_and_malformed(self):
        self.assertEqual(triplets({"attributes": {"ROUTING": " "}}), [])
        with self.assertRaises(ValueError):
            triplets({"attributes": {"ROUTING": "wire;pip"}})

    def test_clock_control_keeps_every_arc(self):
        net = {"attributes": {"ROUTING": "root;;5;next;pip;5;last;second-pip;5"}}
        omit_clock_root({"netnames": {"u_a.clk": net}})
        self.assertEqual(triplets(net), [("next", "pip", "5"), ("last", "second-pip", "5")])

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
        self.assertFalse(any(compare(parent, reopened).values()))
        reopened["cells"]["ff"]["parameters"]["INIT"] = "1"
        reopened["ports"].clear()
        reopened["netnames"]["a_out"]["attributes"]["ROUTING"] = "root;;5"
        diff = compare(parent, reopened)
        self.assertEqual(diff["cells"], {"ff": ["parameters"]})
        self.assertEqual(diff["ports"], {"a_out": None})
        self.assertEqual(diff["routes"]["a_out"]["removed_bindings"], [("dst", "pip")])
