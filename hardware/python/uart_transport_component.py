from pypeline import *
from hardware.uart_transport import uart_transport

PART('xc7a35tcpg236-1')
rx: Input[uint1_t]
request: Input[uint16_t]
tx: Output[uint1_t]
received: Output[uint16_t]
accepted: Output[uint8_t]


@MAIN(100.0)
def run():
    result = uart_transport(rx, request)
    tx = result.tx
    received = result.received
    accepted = result.accepted
