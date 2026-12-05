"""Regression controls for comparisons between consecutive implementations."""

import unittest
from unittest.mock import Mock

from openxc7_resources import ChipResources
from physical_inventory import Inventory, Net, vivado_inventory
from transition_audit import placement_issues, routing_issues, unattributed_vivado_routes


class TransitionAuditTest(unittest.TestCase):
    def test_later_cell_cannot_share_relocated_earlier_site(self):
        old = Inventory("A", cells={"count": ("FDRE", "old_slice", "old_slice/FF1")})
        new = Inventory("AB", cells={
            "count": ("FDRE", "new_slice", "new_slice/FF1"),
            "capture": ("FDRE", "new_slice", "new_slice/FF2"),
        })
        early = {"count": ("u_a.count[0]", "A")}
        late = {**early, "capture": ("u_b.sampled", "B")}
        issues = list(placement_issues(old, new, early, late, "B", old.occupied, {}))
        self.assertIn("u_a.count[0]: predecessor placement old_slice/FF1 changed to new_slice/FF1", issues)
        self.assertIn("new_slice: layer B cell capture shares a site with earlier layer A cell count", issues)

    def test_anonymous_lut_cannot_fill_a_spare_predecessor_bel(self):
        old = Inventory("A", cells={
            "count": ("FDRE", "a_slice", "a_slice/FF"),
            "a_glue": ("LUT1", "a_slice", "a_slice/LUT1"),
        })
        new = Inventory(
            "AB",
            cells={
                **old.cells,
                "capture": ("FDRE", "b_slice", "b_slice/FF"),
                "b_glue": ("LUT1", "b_slice", "b_slice/LUT1"),
            },
            nets={"capture_input": Net({"lut_out", "capture_in"}, {"to_capture"})},
            pins={
                ("b_glue", "O"): ("capture_input", "OUT"),
                ("capture", "D"): ("capture_input", "IN"),
            },
        )
        early = {"count": ("u_a.count[0]", "A")}
        late = {**early, "capture": ("u_b.sampled", "B")}
        self.assertEqual(list(placement_issues(old, new, early, late, "B", old.occupied, {})), [])

        new.cells["b_glue"] = ("LUT1", "a_slice", "a_slice/LUT2")
        self.assertEqual(list(routing_issues(old, new, early, late, "B", {}, {})), [])
        issues = list(placement_issues(old, new, early, late, "B", old.occupied, {}))
        self.assertIn("a_slice/LUT2: cell b_glue newly occupies a BEL in predecessor site a_slice", issues)

    def test_routed_addition_preserves_prior_pips_and_checks_ownership(self):
        old = Inventory("A", nets={"led": Net({"root", "tap", "led_node"}, {"trunk", "to_led"})},
                        pins={("launch", "Q"): ("led", "OUT")})
        new = Inventory("AB", nets={
            "led": Net({"root", "tap", "led_node", "capture"}, {"trunk", "to_led", "branch"}),
        }, pins={("launch", "Q"): ("led", "OUT"), ("capture", "D"): ("led", "IN")})
        labels = {"launch": ("u_a.data_out", "A"), "capture": ("u_b.sampled", "B")}
        allowed = {"led": {("node", "capture"), ("pip", "branch"), ("sink", "capture/D")}}
        self.assertEqual(list(routing_issues(old, new, labels, labels, "B", {}, allowed)), [])

        new.nets["led"].pips.remove("to_led")
        new.nets["intruder"] = Net({"tap"}, {"to_led"})
        new.pins["capture", "Q"] = ("intruder", "OUT")
        issues = list(routing_issues(old, new, labels, labels, "B", {}, allowed))
        self.assertIn("led: removed 1 predecessor PIPs (to_led)", issues)
        self.assertIn("intruder: newly uses predecessor pip to_led from led", issues)

    def test_openxc7_site_routing_requires_an_exact_attachment(self):
        chip = Mock(spec=ChipResources)
        chip.pip_sites.return_value = {"a_slice"}
        wire = "SITEWIRE/a_slice/spare"
        reserved_wire = "SITEWIRE/spare_slice/local"
        pip = "tile/to/from"
        old = Inventory("A", chip=chip, cells={"count": ("FDRE", "a_slice", "a_slice/FF")})
        new = Inventory(
            "AB", chip=chip,
            cells={**old.cells, "capture": ("FDRE", "b_slice", "b_slice/FF")},
            nets={"later": Net({wire, reserved_wire}, {pip})},
            pins={("capture", "Q"): ("later", "OUT")},
        )
        early = {"count": ("u_a.count[0]", "A")}
        late = {**early, "capture": ("u_b.sampled", "B")}
        reserved = {("site", "spare_slice"): ("A", None, "site", "spare_slice")}
        self.assertEqual(list(placement_issues(old, new, early, late, "B", old.occupied, reserved)), [])

        wire_claims = {("wire", wire), ("wire", reserved_wire)}
        issues = list(routing_issues(old, new, early, late, "B", reserved, {"other": wire_claims}))
        self.assertIn(f"later: newly uses wire {wire} in protected site a_slice", issues)
        self.assertIn(f"later: newly uses wire {reserved_wire} in protected site spare_slice", issues)
        self.assertIn(f"later: newly uses pip {pip} in protected site a_slice", issues)
        partial = list(routing_issues(old, new, early, late, "B", reserved, {"later": wire_claims}))
        self.assertEqual(partial, [f"later: newly uses pip {pip} in protected site a_slice"])
        self.assertEqual(list(routing_issues(
            old, new, early, late, "B", reserved, {"later": wire_claims | {("pip", pip)}},
        )), [])

    def test_vivado_reports_changes_to_used_pips_in_a_frozen_site(self):
        base = (
            b"device\tpart\n"
            b"cell\tcount\tFDRE\ta_slice\tFF\t1\t1\n"
        )
        old = vivado_inventory(base + b"site_pip\ta_slice/old:IN\ta_slice\n", "part")
        new = vivado_inventory(
            base + b"cell\tcapture\tFDRE\tb_slice\tFF\t0\t0\n"
            b"site_pip\ta_slice/new:IN\ta_slice\n"
            b"net\tlater\t0\tsite_node\t\tcapture/Q\n"
            b"route_site\tnode\tsite_node\ta_slice\n"
            b"pin\tcapture/Q\tlater\tOUT\tsite_node\n",
            "part",
        )
        issues = list(routing_issues(old, new, {}, {}, "B", {}, {}))
        self.assertIn("a_slice: removed predecessor site PIP a_slice/old:IN", issues)
        self.assertIn("a_slice: newly uses site PIP a_slice/new:IN in protected site", issues)
        self.assertIn("later: newly uses node site_node in protected site a_slice", issues)

    def test_duplicate_route_listing_requires_a_native_sink_endpoint(self):
        old = vivado_inventory(
            b"device\tpart\n"
            b"net\told_ce\t1\tconstant leaf\ttrunk\told_vcc/P old_ff/CE\n"
            b"pin\told_vcc/P\told_ce\tOUT\t\n"
            b"pin\told_ff/CE\told_ce\tIN\t\n",
            "part",
        )
        new = vivado_inventory(
            b"device\tpart\n"
            b"net\told_ce\t1\tconstant leaf\ttrunk\told_vcc/P old_ff/CE\n"
            b"pin\told_vcc/P\told_ce\tOUT\t\n"
            b"pin\told_ff/CE\told_ce\tIN\t\n"
            b"net\tnew_ce\t1\tconstant leaf\ttrunk\tnew_vcc/P new_ff/CE\n"
            b"pin\tnew_vcc/P\tnew_ce\tOUT\t\n"
            b"pin\tnew_ff/CE\tnew_ce\tIN\t\n",
            "part",
        )
        unattributed = unattributed_vivado_routes(old, new)
        self.assertEqual(unattributed["new_ce"]["same_report_as"], ["old_ce"])
        self.assertEqual(unattributed["new_ce"]["sinks_without_fabric_nodes"], ["new_ff/CE"])
        self.assertEqual(list(routing_issues(old, new, {}, {}, "B", {}, {}, unattributed=unattributed)), [])

        new.pin_nodes["new_ff", "CE"] = {"leaf"}
        unattributed = unattributed_vivado_routes(old, new)
        self.assertFalse(unattributed)
        issues = list(routing_issues(old, new, {}, {}, "B", {}, {}, unattributed=unattributed))
        self.assertIn("new_ce: newly uses predecessor pip trunk from old_ce", issues)

    def test_vivado_preserves_internal_leaf_bindings_with_no_fabric_route(self):
        def inventory(sink):
            return vivado_inventory(
                (
                    "device\tpart\n"
                    "cell\tsource\tLUT1\ta_slice\tL1\t1\t1\n"
                    "cell\tcapture\tFDRE\ta_slice\tFF1\t1\t1\n"
                    "cell\tother\tFDRE\ta_slice\tFF2\t1\t1\n"
                    "site_pip\ta_slice/shared:IN\ta_slice\n"
                    f"net\tlocal_d\t0\t\t\tsource/O {sink}\n"
                    "pin\tsource/O\tlocal_d\tOUT\t\n"
                    f"pin\t{sink}\tlocal_d\tIN\t\n"
                ).encode(),
                "part",
            )

        old = inventory("capture/D")
        unchanged = inventory("capture/D")
        rewired = inventory("other/D")
        self.assertEqual(old.site_pips, rewired.site_pips)
        self.assertEqual(list(routing_issues(old, unchanged, {}, {}, "B", {}, {})), [])
        issues = list(routing_issues(old, rewired, {}, {}, "B", {}, {}))
        self.assertIn("local_d: removed 1 predecessor sinks (capture/D)", issues)
        self.assertIn("local_d: added 1 resources outside declared attachments (including sink other/D)", issues)


if __name__ == "__main__":
    unittest.main()
