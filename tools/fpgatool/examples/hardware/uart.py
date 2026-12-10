"""Compatibility import only; the UART framing engines live in uart_rx and uart_tx."""
from hardware.uart_mailbox import BAUD_DIV, uart_echo, uart_echo_t

HALF_BAUD_DIV = BAUD_DIV // 2
