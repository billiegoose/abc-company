from pypeline import *
from hardware.uart_echo_policy import uart_echo_policy

PART('xc7a35tcpg236-1')
received: Input[uint16_t]
accepted: Input[uint8_t]
request: Output[uint16_t]


@MAIN(100.0)
def run():
    request = uart_echo_policy(received, accepted)
