"""Exercise the prefill permission boundary with controllable completions.

No packet data is displayed in these tests. Actual dual-clock memory and
pixel output are independently qualified by the generated-HDL driver.
"""
import unittest
from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base

if AVAILABLE:
    import pypeline as p
    from vga.types import vga_pos_t,vga_timing_signals_t,uint12_t
    from firmware.fpga.moving_scanout import make_moving_scanout,schedule_moving_frame
    from fpga.pingpong import schedule_timing_t
    from fpga.moving_scene_lease import scene_lease


@unittest.skipUnless(AVAILABLE,'requires pinned native runtime')
class MovingScanoutHardwareTests(unittest.TestCase):
    setUp=_Base.setUp

    def configure(self):
        self.scan=make_moving_scanout(tuple(range(64)))
        self.completed=0
        self.permit=1

    def step(self,y,x):
        sig=p.sim_zero(vga_timing_signals_t)._replace(
            pos=vga_pos_t(x=uint12_t(x),y=uint12_t(y)))
        return p.sim_call(self.scan,sig,self.permit,self.completed,1)

    def interval(self,y,first=0,count=12):
        return [self.step(y,x) for x in range(first,first+count)]

    def test_late_initial_permission_waits_for_early_blank(self):
        self.configure()
        self.permit=0
        self.interval(1080)
        self.permit=1
        for status in self.interval(1085)+self.interval(1122):
            self.assertFalse(status.enabled)
            self.assertEqual(int(status.request.token),0)
        started=self.interval(1080)
        self.assertTrue(started[-1].enabled)
        self.assertEqual(int(started[-1].request.token),1)

    def test_withdrawn_permission_finishes_every_admitted_row(self):
        completed=0
        def tick(blank=0,permit=0,**changes):
            return p.sim_call(schedule_moving_frame,
                p.sim_zero(schedule_timing_t)._replace(**changes),
                blank,permit,completed,1)
        tick(blank=1,permit=1)
        initial=tick()
        self.assertTrue(initial.live)
        self.assertEqual(int(initial.request.token),1)
        token=1
        for row in range(1080):
            completed=token
            claimed=tick(handoff=1,claim=1,wanted=row,
                following=row+1,start_next=int(row<1079))
            self.assertTrue(claimed.rendering and claimed.live)
            self.assertFalse(claimed.deadline)
            if row<1079:
                token^=1
                following=tick()
                self.assertEqual(int(following.request.token),token)
                self.assertEqual(int(following.request.row),row+1)
        retired=tick(handoff=1,end_frame=1)
        self.assertFalse(retired.live or retired.rendering or retired.deadline)
        for _ in range(8):
            stopped=tick(blank=1)
            self.assertFalse(stopped.live)
            self.assertEqual(int(stopped.request.token),token)
        tick(blank=1,permit=1)
        restarted=tick()
        self.assertTrue(restarted.live)
        self.assertEqual(int(restarted.request.row),0)
        self.assertEqual(int(restarted.request.token),token^1)

    def test_missed_deadline_never_restarts_automatically(self):
        self.configure()
        self.interval(1080)
        # Row zero is deliberately still outstanding at its handoff.
        failed=self.interval(1124,1926,12)
        self.assertTrue(failed[-1].deadline)
        self.completed=1
        self.permit=0
        self.interval(1080)
        self.permit=1
        for status in self.interval(1080)+self.interval(1124,1926,12):
            self.assertTrue(status.deadline)
            self.assertFalse(status.rendering)
            self.assertEqual(int(status.request.token),1)

    def test_lease_cannot_accept_stale_idle_acknowledgement(self):
        def tick(want=0,generation=7,ack=0):
            return p.sim_call(scene_lease,want,generation,ack)
        self.assertFalse(tick().held)
        self.assertTrue(tick(want=1).held)
        # Withdraw before the grant has crossed to the pixel domain.
        for _ in range(8):
            s=tick(generation=8)
            self.assertTrue(s.held and s.permit)
            self.assertEqual(int(s.generation),7)
        for _ in range(8):s=tick(ack=1,generation=8)
        self.assertTrue(s.held)
        self.assertFalse(s.permit)
        for _ in range(8):
            s=tick(ack=1,want=1,generation=8)
            self.assertTrue(s.held)
            self.assertFalse(s.permit)
            self.assertEqual(int(s.generation),7)
        for _ in range(8):s=tick(ack=0,want=1,generation=8)
        self.assertTrue(s.held and s.permit)
        self.assertEqual(int(s.generation),8)

    def test_qualification_probe_completes_only_after_acknowledged_cycles(self):
        from fpga.lease_cycle_probe import make_lease_probe
        actor = make_lease_probe(on_clocks=3, off_clocks=4, rounds=2, timeout_clocks=32)
        def tick(held=1, permit=1, visible=1, ack=1, writes=0, fault=0):
            status = p.sim_call(actor, 1, held, permit, visible, ack, writes, fault)
            self.assertFalse(status.failed)
            return status
        for n in range(2):
            for _ in range(10):
                status = tick()
                if not status.want:
                    break
            else:
                self.fail('never withdrew permission')
            self.assertEqual(int(status.cycles), n)
            for _ in range(6):
                status = tick(permit=0)
                self.assertFalse(status.want or status.passed)
            for _ in range(12):
                status = tick(held=0, permit=0, visible=0, ack=0)
                if status.want:
                    break
            else:
                self.fail('never reacquired permission')
            self.assertEqual(int(status.cycles), n)
            for _ in range(3):
                status = tick(visible=0)
                self.assertEqual(int(status.cycles), n)
            status = tick()
            status = tick()
            self.assertEqual(int(status.cycles), n+1)
        for _ in range(10):
            status = tick()
            self.assertTrue(status.passed and status.want)
            self.assertEqual(int(status.cycles), 2)

    def test_qualification_probe_reports_post_admission_write(self):
        from fpga.lease_cycle_probe import make_lease_probe
        actor = make_lease_probe(on_clocks=3, off_clocks=4, rounds=2, timeout_clocks=32)
        for _ in range(2):
            p.sim_call(actor, 1, 1, 1, 1, 1, 0, 0)
        p.sim_call(actor, 1, 1, 1, 1, 1, 1, 0)
        for _ in range(5):
            status = p.sim_call(actor, 1, 1, 1, 1, 1, 0, 0)
            self.assertTrue(status.failed)
            self.assertFalse(status.passed)

    def test_scene_switch_probe_automatic_then_manual(self):
        from fpga.scene_switch_probe import make_scene_switch
        actor=make_scene_switch(dwell_clocks=5, automatic_switches=2, timeout_clocks=80)
        def tick(pressed=0, paused=0, busy=0, done=0, ready=1, held=1, permit=1, visible=1, ack=1, writes=0, fault=0):
            status=p.sim_call(actor,pressed,paused,busy,done,ready,held,permit,visible,ack,writes,fault)
            self.assertFalse(status.failed)
            return status
        def copy():
            for mask in (1,2,4,8,16):
                tick(busy=1,ready=0,held=0,permit=0,visible=0,ack=0,writes=mask)
            tick(done=1,busy=1,visible=0)
            for _ in range(4):status=tick()
            return status
        def launch(pressed=0):
            status=tick(pressed=pressed)
            for _ in range(12):
                if status.reload:return status
                status=tick()
            self.fail('no reload pulse')
        status=copy()
        self.assertEqual(int(status.completed),0)
        for number in (1,2):
            status=launch()
            self.assertEqual(int(status.selection),number%2)
            status=copy()
            self.assertEqual(int(status.completed),number)
        self.assertTrue(status.automatic_done)
        for _ in range(15):
            status=tick()
            self.assertFalse(status.reload or status.switching)
        status=launch(pressed=1)
        self.assertEqual(int(status.selection),1)
        status=copy()
        self.assertEqual(int(status.completed),3)
        self.assertTrue(status.automatic_done)

    def test_scene_switch_probe_rejects_write_while_held(self):
        from fpga.scene_switch_probe import make_scene_switch
        actor=make_scene_switch(dwell_clocks=5, automatic_switches=2, timeout_clocks=80)
        p.sim_call(actor,0,0,1,0,0,1,0,0,0,1,0)
        for _ in range(4):
            status=p.sim_call(actor,0,0,0,0,0,0,0,0,0,0,0)
            self.assertTrue(status.failed)
            self.assertFalse(status.reload)

    def test_scene_switch_uses_one_debounced_press_per_hold(self):
        from hardware.buttons import make_button
        button=make_button(DEBOUNCE_CYCLES=4,REPEAT_DELAY_CYCLES=7,REPEAT_INTERVAL_CYCLES=3)
        sequence=[0]*8+[1,0,1,0]+[1]*40+[0,1,0,1]+[0]*12+[1]*20+[0]*12
        results=[p.sim_call(button,raw) for raw in sequence]
        self.assertEqual(sum(int(r.pressed) for r in results),2)
        self.assertGreater(sum(int(r.repeat) for r in results),2)
