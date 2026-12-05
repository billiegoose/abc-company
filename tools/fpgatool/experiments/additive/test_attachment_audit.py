import unittest

from audit_locked_vivado import audit_attachments
from physical_inventory import Inventory, Net
from transition_audit import placement_issues, routing_issues


class AttachmentAuditTest(unittest.TestCase):
    def fixture(self):
        contract = {
            "prefix_order": ["A", "AB"],
            "interfaces": {"AB": {"driver": "u_a.data_out", "sink_register": "u_b.sampled",
                                  "reserve_at_prefix": "A"}},
            "clocks": {},
        }
        schedule = {
            "wire_kind": "node",
            "reserved_sites": {"A": ["SPARE"]},
            "bindings": [{"net": "AB", "consumer": "B", "physical_net": "donor_data",
                          "tap_wire": "tap", "sinks": ["u_b/sampled_reg/D"],
                          "branch": [{"pip": "grant", "wire": "new_sink"}]}],
        }
        driver = "u_a/data_out_reg", "Q"
        sink = "b_capture", "D"
        before = Inventory("A", cells={driver[0]: ("FDRE", "OLD", "OLD/AFF")},
                           nets={"predecessor_data": Net({"launch", "tap"}, {"trunk"})},
                           pins={driver: ("predecessor_data", "OUT")},
                           edges={"trunk": ("launch", "tap")}, pin_nodes={driver: {"launch"}})
        after = Inventory("AB", cells={**before.cells, sink[0]: ("FDRE", "NEW", "NEW/BFF")},
                          nets={"candidate_data": Net({"launch", "tap", "new_sink"}, {"trunk", "grant"})},
                          pins={driver: ("candidate_data", "OUT"), sink: ("candidate_data", "IN")},
                          edges={**before.edges, "grant": ("tap", "new_sink")},
                          pin_nodes={**before.pin_nodes, sink: {"new_sink"}},
                          register_overrides={"u_b.sampled": sink[0]})
        return contract, schedule, before, after

    def test_exact_branch_is_allowed_and_unused_site_is_reserved(self):
        contract, schedule, before, after = self.fixture()
        active, ext, report = audit_attachments(contract, schedule, {"A": before}, after)
        self.assertEqual(report["verified_attachments"], [("B", "AB", "attach", "tap")])
        self.assertEqual(ext["candidate_data"], {("pip", "grant"), ("node", "new_sink"), ("sink", "b_capture/D")})
        old = {"u_a/data_out_reg": ("launch", "A")}
        new = {**old, "b_capture": ("capture", "B")}
        self.assertEqual(list(routing_issues(before, after, old, new, "B", active, ext)), [])
        after.cells["b_capture"] = ("FDRE", "SPARE", "SPARE/BFF")
        issues = list(placement_issues(before, after, old, new, "B", before.occupied, active))
        self.assertIn("SPARE: layer B claims a site reserved for A", issues)

    def test_bound_tap_must_be_reachable_and_branch_must_end_at_declared_sink(self):
        contract, schedule, before, after = self.fixture()
        before.edges["trunk"] = ("isolated", "tap")
        _, ext, report = audit_attachments(contract, schedule, {"A": before}, after)
        self.assertFalse(ext)
        self.assertEqual(report["unbound_taps"], ["AB tap tap is disconnected in frozen A"])
        before.edges["trunk"] = ("launch", "tap")
        schedule["bindings"][0]["sinks"] = ["u_b/sampled_reg/C"]
        _, ext, report = audit_attachments(contract, schedule, {"A": before}, after)
        self.assertFalse(ext)
        self.assertIn("declared sinks differ", report["unverified_branches"][0])

    def test_unoccupied_future_clock_branch_is_reserved(self):
        contract, schedule, before, after = self.fixture()
        contract["clocks"]["sys_clk"] = {"reserve_at_prefix": "A"}
        schedule["bindings"].append({"net": "sys_clk", "consumer": "C",
                                     "tap_wire": "clock_tap", "sinks": ["u_c/sampled_reg/C"],
                                     "branch": [{"pip": "clock_branch", "wire": "future_clock_node"}]})
        after.nets["candidate_data"].wires.add("future_clock_node")
        active, ext, _ = audit_attachments(contract, schedule, {"A": before}, after)
        issues = list(routing_issues(before, after, {}, {}, "B", active, ext))
        self.assertIn("candidate_data: newly uses node future_clock_node reserved for C", issues)
