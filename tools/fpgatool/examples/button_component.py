"""100 MHz specialization of the authoritative button library."""
from pypeline import *
from hardware.buttons import make_button

CLOCK_HZ = 100_000_000
PART('xc7a35tcpg236-1')
raw: Input[uint1_t]
level: Output[uint1_t]
pressed: Output[uint1_t]
released: Output[uint1_t]
repeat: Output[uint1_t]
_button = make_button()


@MAIN(CLOCK_HZ / 1_000_000)
def run():
    result = _button(raw)
    level = result.level
    pressed = result.pressed
    released = result.released
    repeat = result.repeat
