# pyright: reportInvalidTypeForm=none
"""Virtual-I/O cut of actual mount validation and selection predicates."""
from pypeline import *
from anana_i.journal_record import (validate_byte, valid_record, protected_name,
    padded_name, overlap, validation_t, uint256_t, uint512_t)

PART('xc7a35tcpg236-1')
raw: Input[uint512_t]
outer: Input[uint512_t]
validation: Input[validation_t]
byte_value: Input[uint8_t]
position: Input[uint6_t]
query_name: Input[uint256_t]
query_length: Input[uint8_t]
advanced: Output[validation_t]
valid: Output[uint1_t]
protected_result: Output[uint1_t]
normalized: Output[uint256_t]
intersects: Output[uint1_t]


@MAIN(100.0)
def boundary():
    r: uint512_t = raw
    advanced = validate_byte(validation, byte_value, position, r[447:440])
    valid = valid_record(raw, validation)
    protected_result = protected_name(r[439:184])
    normalized = padded_name(query_name, query_length)
    intersects = overlap(raw, outer)
