# pyright: reportInvalidTypeForm=none
"""Legacy-compatible queued echo / external request policy over shared UART framing."""
from pypeline import *
from hardware.uart_rx import make_uart_rx_divisor
from hardware.uart_tx import make_uart_tx_step, uart_tx_line

BAUD_DIV = 868


@struct
class uart_echo_t(NamedTuple):
    tx: uint1_t
    last_rx_byte: uint8_t
    accepted_seq: uint8_t


def make_uart_echo(divisor=BAUD_DIV):
    receive = make_uart_rx_divisor(divisor, legacy_phase=True)
    transmit = make_uart_tx_step(divisor)

    @hw_func
    def echo(rx: uint1_t, request_data: uint8_t, request_seq: uint8_t) -> uart_echo_t:
        rx_byte: Reg[uint8_t] = 0
        rx_pending: Reg[uint1_t] = 0
        tx_state: Reg[uint2_t] = 0
        tx_timer: Reg[uint16_t] = 0
        tx_bit: Reg[uint3_t] = 0
        tx_shift: Reg[uint8_t] = 0
        external_seen_seq: Reg[uint8_t] = 0
        out_last_rx_byte: uint8_t = rx_byte
        out_external_seen_seq: uint8_t = external_seen_seq
        incoming = receive(rx)
        if incoming.valid & ~rx_pending:
            rx_byte = incoming.data
            rx_pending = 1
        launch: uint1_t = 0
        data: uint8_t = 0
        if tx_state == 0:
            if rx_pending:
                launch = 1
                data = rx_byte
                rx_pending = 0
            elif request_seq != external_seen_seq:
                launch = 1
                data = request_data
                external_seen_seq = request_seq
        step = transmit(tx_state, tx_timer, tx_bit, tx_shift, launch, data)
        tx_state = step.phase_value
        tx_timer = step.ticks_value
        tx_bit = step.index_value
        tx_shift = step.payload_value
        return uart_echo_t(tx=uart_tx_line(step.phase_value, step.payload_value),
                           last_rx_byte=out_last_rx_byte, accepted_seq=out_external_seen_seq)

    return echo


uart_echo = make_uart_echo()
