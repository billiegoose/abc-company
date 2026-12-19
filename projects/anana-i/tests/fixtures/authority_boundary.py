# pyright: reportInvalidTypeForm=none
"""Canonical protected fabric elaboration; no physical pins or public bypass."""
from pypeline import *
from anana_i.channels import request_t
from anana_i.crossbar import attestation_t, service_response_t, service_payload_t, make_crossbar
from anana_i.authority import guard_t
from authority_config import TOPOLOGY
PART('xc7a35tcpg236-1')
requests: Input[request_t[2]]
valid: Input[uint1_t[2]]
attest: Input[attestation_t[2]]
controls: Input[request_t[2]]
control_valid: Input[uint1_t[2]]
response_ready: Input[uint1_t[2]]
payload_ready: Input[uint1_t[2]]
admissible: Input[uint1_t[3]]
service_ready: Input[uint1_t[3]]
responses: Input[service_response_t[3]]
response_valid: Input[uint1_t[3]]
payloads: Input[service_payload_t[3]]
payload_valid: Input[uint1_t[3]]
new_domain: Input[uint64_t]
fenced_reset: Input[uint1_t]
guards: Input[guard_t[3]]
router, fabric_t = make_crossbar(TOPOLOGY, secured=True, lifecycle_sources=((3,),), inspection=False)
result: Output[fabric_t]


@MAIN(100.0)
def boundary():
    result = router(requests, valid, attest, controls, control_valid,
                    response_ready, payload_ready, admissible, service_ready,
                    responses, response_valid, payloads, payload_valid,
                    new_domain, fenced_reset, guards)
