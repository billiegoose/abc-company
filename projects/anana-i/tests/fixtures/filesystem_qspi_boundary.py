# pyright: reportInvalidTypeForm=none
from pypeline import *
from anana_i.channels import request_t
from anana_i.crossbar import attestation_t
from anana_i.filesystem import verify_t
from anana_i.filesystem_qspi import make_qspi_filesystem_fabric
from filesystem_config import TOPOLOGY
PART('xc7a35tcpg236-1')
dq: Input[uint4_t]
requests: Input[request_t[2]]
valid: Input[uint1_t[2]]
attest: Input[attestation_t[2]]
controls: Input[request_t[2]]
control_valid: Input[uint1_t[2]]
response_ready: Input[uint1_t[2]]
payload_ready: Input[uint1_t[2]]
domain: Input[uint64_t]
reset: Input[uint1_t]
verify: Input[verify_t]
inspection_admin: Input[uint1_t]
machine, result_t = make_qspi_filesystem_fabric(TOPOLOGY, ((4,),))
result: Output[result_t]

@MAIN(100.0)
def boundary():
    result = machine(dq,requests,valid,attest,controls,control_valid,response_ready,payload_ready,
                     domain,reset,verify,inspection_admin)
