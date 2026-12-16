import unittest

from effective_constraints import preserved_constraints


class EffectiveConstraintsTest(unittest.TestCase):
    def test_clock_and_pblock_changes_and_lost_route_lock_are_rejected(self):
        old = (
            "create_clock -period 10.000 -name sys_clk [get_ports clk]\n"
            "add_cells_to_pblock [get_pblocks owned_a] [get_cells -quiet [list u_a]]\n"
        )
        new = old.replace("10.000", "20.000").replace("[list u_a]", "[list u_b]")
        old_route = "net\tclk_IBUF_BUFG\t1\n"
        new_route = old_route.replace("\t1", "\t0")
        issues = preserved_constraints(old, new, old_route, new_route, {"u_b"})
        self.assertCountEqual(issues, [
            "clocks sys_clk clk: 10.0 -> 20.0",
            "members u_a owned_a: True -> None",
            "members u_b owned_a: None -> True",
            "Predecessor route lock lost: clk_IBUF_BUFG",
        ])

    def test_existing_port_constraint_spelling_normalizes_and_new_port_can_be_added(self):
        old = "set_property PACKAGE_PIN U16 [get_ports a_out]\n"
        new = ("set_property -dict {PACKAGE_PIN U16} [get_ports a_out]\n"
               "set_property -dict {PACKAGE_PIN E19 IOSTANDARD LVCMOS33} [get_ports b_out]\n")
        self.assertFalse(preserved_constraints(old, new, "", "", {"b_out"}))
        with self.assertRaisesRegex(ValueError, "Unreviewed effective command"):
            preserved_constraints(old, new + "set_false_path -to [get_ports a_out]\n", "", "", {"b_out"})
