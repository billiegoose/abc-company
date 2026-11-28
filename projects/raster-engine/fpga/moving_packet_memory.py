# pyright: reportInvalidTypeForm=none
"""Raw packet bytes for the moving renderer's audited BRAM mapping.

The moving physical build pads and checks every BRAM data lane before
routing. No reversible byte transform is needed on the pixel read path.
The legacy split renderer retains its original storage implementation.
"""
from pypeline import *
from hardware.dual_clock_ram import make_dual_clock_ram

# These bridge signals connect the pixel-domain callback to the explicit
# pixel-clock port of each RAM. The compiler sees the containing write-domain
# function, but neither a request nor response is sampled on the write clock.
packet_address: AsyncWire[uint12_t]
packet_enable: AsyncWire[uint1_t]
packet_response_addr: AsyncWire[uint12_t]
packet_response_valid: AsyncWire[uint1_t]
packet_response: AsyncWire[uint24_t]

_packet_low, _packet_out_t = make_dual_clock_ram(uint8_t, 4096, block=True)
_packet_mid, _ = make_dual_clock_ram(uint8_t, 4096, block=True)
_packet_high, _ = make_dual_clock_ram(uint8_t, 4096, block=True)
_packet_in0 = _packet_low.p0_in_t
_packet_in1 = _packet_low.p1_in_t
_packet_out0 = _packet_low.p0_out_t
_packet_out1 = _packet_low.p1_out_t


@hw_func
def packet_low(p0: _packet_in0, p1: _packet_in1) -> _packet_out_t:
    # Scanout requests the three bytes in lockstep. The low reader supplies
    # the shared address and validity to all three physical read ports.
    packet_address = p1.addr
    packet_enable = p1.valid
    return _packet_out_t(
        p0=_packet_out0(addr=0, wr_data=0, wr_en=0, valid=0),
        p1=_packet_out1(addr=packet_response_addr, valid=packet_response_valid,
                        rd_data=uint8_t(packet_response)))


@hw_func
def packet_mid(p0: _packet_in0, p1: _packet_in1) -> _packet_out_t:
    return _packet_out_t(
        p0=_packet_out0(addr=0, wr_data=0, wr_en=0, valid=0),
        p1=_packet_out1(addr=packet_response_addr, valid=packet_response_valid,
                        rd_data=uint8_t(packet_response >> 8)))


@hw_func
def packet_high(p0: _packet_in0, p1: _packet_in1) -> _packet_out_t:
    return _packet_out_t(
        p0=_packet_out0(addr=0, wr_data=0, wr_en=0, valid=0),
        p1=_packet_out1(addr=packet_response_addr, valid=packet_response_valid,
                        rd_data=uint8_t(packet_response >> 16)))


for reader in (packet_low, packet_mid, packet_high):
    reader.p0_in_t = _packet_in0
    reader.p1_in_t = _packet_in1


@hw_func
def write_packets(video_clock: uint1_t, address: uint12_t, data: uint24_t,
                  write_enabled: uint1_t):
    """Write one packet in the producer domain and service pixel-domain reads.

    Call every write clock. The caller owns row-bank publication and must
    release a bank before the producer starts overwriting it.
    """
    request: _packet_in1 = _packet_in1(addr=packet_address, valid=packet_enable)
    low = _packet_low(video_clock,
        _packet_in0(addr=address, wr_data=uint8_t(data),
                    wr_en=write_enabled, valid=write_enabled), request)
    mid = _packet_mid(video_clock,
        _packet_in0(addr=address, wr_data=uint8_t(data >> 8),
                    wr_en=write_enabled, valid=write_enabled), request)
    high = _packet_high(video_clock,
        _packet_in0(addr=address, wr_data=uint8_t(data >> 16),
                    wr_en=write_enabled, valid=write_enabled), request)
    packet_response_addr = low.p1.addr
    packet_response_valid = low.p1.valid
    packet_response = (uint24_t(low.p1.rd_data) | (uint24_t(mid.p1.rd_data) << 8)
                       | (uint24_t(high.p1.rd_data) << 16))
