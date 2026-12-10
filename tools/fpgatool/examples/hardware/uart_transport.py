# pyright: reportInvalidTypeForm=none
# pyright: reportUndefinedVariable=none
"""Board-independent UART mechanism: 100 MHz, 115200 baud, 8-N-1.

RX publishes the latest byte with an 8-bit sequence (high byte of a
16-bit word). TX accepts the same mailbox format: hold it unchanged until
its sequence is acknowledged. Sequence zero is the initialized empty value;
sequences wrap naturally. No automatic echo or board pin knowledge.
"""
from pypeline import *
from hardware.uart_rx import make_uart_rx
from hardware.uart_tx import make_uart_tx_step, uart_tx_line

CLOCK_HZ = 100_000_000
BAUD = 115200
BAUD_DIV = round(CLOCK_HZ / BAUD)

_receive = make_uart_rx(CLOCK_HZ / 1_000_000, BAUD)
_transmit = make_uart_tx_step(BAUD_DIV)


@struct
class uart_transport_t(NamedTuple):
    tx: uint1_t
    received: uint16_t
    accepted: uint8_t


@hw_func
def uart_transport(rx: uint1_t, request: uint16_t) -> uart_transport_t:
    # The receiver already contains the two-flop RX synchronizer.
    sampled_request: Reg[uint16_t] = 0
    received: Reg[uint16_t] = 0
    accepted: Reg[uint8_t] = 0
    tx_line: Reg[uint1_t] = 1
    tx_state: Reg[uint2_t] = 0
    tx_timer: Reg[uint16_t] = 0
    tx_bit: Reg[uint3_t] = 0
    tx_shift: Reg[uint8_t] = 0

    result = uart_transport_t(tx=tx_line, received=received, accepted=accepted)
    incoming = _receive(rx)
    if incoming.valid:
        sequence: uint8_t = uint8_t(received >> 8) + 1
        received = (uint16_t(sequence) << 8) | uint16_t(incoming.data)

    # Preserve the registered launch and sampled-request ABI.
    tx_line = uart_tx_line(tx_state, tx_shift)
    launch: uint1_t = (tx_state == 0) & (uint8_t(sampled_request >> 8) != accepted)
    if launch:
        accepted = uint8_t(sampled_request >> 8)
    step = _transmit(tx_state, tx_timer, tx_bit, tx_shift, launch, uint8_t(sampled_request))
    tx_state = step.phase_value
    tx_timer = step.ticks_value
    tx_bit = step.index_value
    tx_shift = step.payload_value
    sampled_request = request
    return result
