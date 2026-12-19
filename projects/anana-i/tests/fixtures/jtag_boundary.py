# pyright: reportInvalidTypeForm=none
"""Actual scoped fabric with resident USER2 as its only ordinary ingress."""
from pypeline import *
from anana_i.channels import request_t, response_t, payload_t
from anana_i.crossbar import attestation_t
from anana_i.filesystem import make_filesystem_fabric, block_return_t, verify_t
from anana_i.jtag.adapter import resident_jtag, ingress_t
from filesystem_config import TOPOLOGY
PART('xc7a35tcpg236-1')
root_request: Input[request_t]
root_valid: Input[uint1_t]
root_attest: Input[attestation_t]
domain: Input[uint64_t]
reset: Input[uint1_t]
flash: Input[block_return_t]
verify: Input[verify_t]
inspection_admin: Input[uint1_t]
machine, result_t = make_filesystem_fabric(TOPOLOGY, ((4,),))
result: Output[result_t]
link: Wire[ingress_t]
fabric_reply: Wire[result_t]

@MAIN(100.0)
def adapter():
    link = resident_jtag(reset, domain, fabric_reply.mounted, fabric_reply.fault,
                         fabric_reply.request_ready[1], fabric_reply.cancel_ready[1],
                         fabric_reply.response_valid[1], fabric_reply.response[1],
                         fabric_reply.payload_valid[1], fabric_reply.payload[1])

@MAIN(100.0)
def boundary():
    q: request_t[2]
    v: uint1_t[2]
    at: attestation_t[2]
    c: request_t[2]
    cv: uint1_t[2]
    rr: uint1_t[2]
    pr: uint1_t[2]
    q[0] = root_request; q[1] = link.request
    v[0] = root_valid; v[1] = link.valid
    at[0] = root_attest; at[1] = link.attest
    c[1] = link.control; cv[1] = link.control_valid
    rr[0] = 1; rr[1] = link.response_ready
    pr[0] = 1; pr[1] = link.payload_ready
    out = machine(q,v,at,c,cv,rr,pr,domain,reset,flash,verify,inspection_admin)
    fabric_reply = out
    result = out
