"""Exercise the actual packaged pixel functions and PS/2 boundary."""
import sys
from pathlib import Path
import unittest

try:
    import pypeline as p
except ImportError:
    p = None

if p:
    sys.path[:0] = [str(Path(__file__).resolve().parents[1].parent.parent / p) for p in ("hardware/python", "hardware/boards/basys3/python", "platform/fpgatool/examples")]
    from hardware.video_1080p import make_video_generator, black
    from hardware.vga_test_bars import make_vga_test_bars
    from hardware.mouse_video_1080p import make_mouse_video
    from vga.timing import VGA_1920_1080


@unittest.skipUnless(p, 'requires Pypeline')
class VideoComponents(unittest.TestCase):
    def setUp(self):
        p.sim_reset()

    def test_generator_wrap_and_pause(self):
        for draw in (black, make_vga_test_bars(VGA_1920_1080)):
            p.sim_reset()
            gen = make_video_generator(draw)
            p.sim_call(gen, 1)
            regs = next(v for v in p._sim_reg_state.values() if 'h_cntr' in v)
            for x,y in ((1919,1079),(2007,1083),(2008,1084),(2051,1088),(2052,1089),(2199,1124)):
                regs.update(h_cntr=x,v_cntr=y)
                p.sim_call(gen,1)
                s=p.sim_call(gen,0)
                self.assertEqual((s.x,s.y,s.active,s.hs,s.vs),(x,y,int(x<1920 and y<1080),int(not 2008<=x<2052),int(not 1084<=y<1089)))
                self.assertEqual(p.sim_call(gen,0),s)
                self.assertEqual((regs['h_cntr'],regs['v_cntr']),((x+1)%2200,(y+(x==2199))%1125))

    def test_mouse_packets_buttons_alignment_and_release(self):
        mouse=make_mouse_video()
        def tick(clk=1,data=1,x=960,y=540,active=1,hs=1,vs=0,enable=1):
            return p.sim_call(mouse,enable,clk,data,x,y,active,3,4,5,hs,vs)
        tick()
        regs=next(v for v in p._sim_reg_state.values() if 'clk_meta' in v)
        regs.update(state=9)
        def byte(value):
            for bit in [0]+[(value>>i)&1 for i in range(8)]+[1^(value.bit_count()&1),1]:
                for clk in (1,0):
                    for _ in range(5): tick(clk,bit)
            for _ in range(5): tick()
        for button,color in ((1,(15,0,0)),(4,(0,15,0)),(2,(0,0,15)),(0,(15,15,15))):
            for value in (8|button,1,0): byte(value)
            for _ in range(4): result=tick(x=regs['x'],y=540)
            self.assertEqual(tuple(result)[:5],(*color,1,0))
        self.assertEqual((regs['x'],regs['y']),(964,540))
        queue=[tuple(result)[:5]]*3
        for i in range(12):
            result=tick(x=0,y=0,hs=i%2,vs=(i//2)%2)
            self.assertEqual(tuple(result)[:5],queue.pop(0))
            queue.append((3,4,5,i%2,(i//2)%2))
        regs.update(state=1)
        self.assertEqual(tick().clk_release,0)
        frozen=tick(enable=0)
        self.assertEqual((frozen.clk_release,frozen.data_release),(1,1))
        self.assertEqual(tick(enable=0),frozen)
