"""Regression controls for comparisons between consecutive implementations."""

import unittest

from physical_inventory import Inventory, Net
from transition_audit import placement_issues, routing_issues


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


if __name__ == "__main__":
    unittest.main()
