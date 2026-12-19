# pyright: reportInvalidTypeForm=none
from pypeline import *
from anana_i.channels import response_t, payload_t
from anana_i.jtag.adapter import resident_jtag, ingress_t
PART('xc7a35tcpg236-1')
reset: Input[uint1_t]
domain: Input[uint64_t]
mounted: Input[uint1_t]
fault: Input[uint16_t]
request_ready: Input[uint1_t]
cancel_ready: Input[uint1_t]
response_valid: Input[uint1_t]
response: Input[response_t]
payload_valid: Input[uint1_t]
payload: Input[payload_t]
result: Output[ingress_t]
@MAIN(100.0)
def boundary():
    result = resident_jtag(reset,domain,mounted,fault,request_ready,cancel_ready,response_valid,response,payload_valid,payload)
