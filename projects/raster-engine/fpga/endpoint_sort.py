# pyright: reportInvalidTypeForm=none
"""Eight-record sorted insertion window with explicit frontier failure.

Output is provisional until DONE. The caller must discard all provisional
records on ERROR or CANCEL. Full-window replacement permits one accepted
input and one retired output on the same clock. SEAL is separate from ADD.
Keys encode x, STOP-before-START, remaining packed RD03 fields, and identity.
"""
from pypeline import *

WINDOW = 8
uint56_t = make_uint_t(56)


@struct
class sort_request_t(NamedTuple):
    begin: uint1_t
    cancel: uint1_t
    add: uint1_t
    key: uint56_t
    seal: uint1_t
    take: uint1_t


@struct
class sort_status_t(NamedTuple):
    ready: uint1_t
    accepted: uint1_t
    valid: uint1_t
    key: uint56_t
    done: uint1_t
    error: uint1_t
    count: uint4_t


@hw_func
def endpoint_sort(req: sort_request_t) -> sort_status_t:
    # 0 idle; 1 collecting; 2 draining; 3 complete; 4 failed.
    phase: Reg[uint3_t] = 0
    slots: Reg[uint56_t[8]]
    count: Reg[uint4_t] = 0
    frontier: Reg[uint56_t] = 0
    emitted: Reg[uint1_t] = 0
    state: uint3_t = phase
    n: uint4_t = count
    old_slots: uint56_t[8] = slots
    # Occupied slots form a sorted prefix. Compare the incoming key against
    # each OLD slot in parallel, without selecting an operand through a mux.
    # before[i] is monotonic across the occupied prefix and its empty suffix.
    before: uint1_t[8]
    for i in range(8):
        before[i] = (n <= i) | (req.key < old_slots[i])
    smallest: uint56_t = old_slots[0]
    available: uint1_t = ((state == 1) & (n == WINDOW)) | ((state == 2) & (n != 0))
    violation: uint1_t = available & emitted & (smallest < frontier)
    output_valid: uint1_t = available & (~violation) & (~req.cancel)
    retiring: uint1_t = output_valid & req.take
    ready: uint1_t = (state == 1) & ((n < WINDOW) | retiring) & (~req.seal) & (~req.cancel) & (~violation)
    adding: uint1_t = ready & req.add
    if req.cancel:
        phase = 0
        count = 0
        emitted = 0
    elif ((state == 0) | (state == 3) | (state == 4)) & req.begin:
        phase = 1
        count = 0
        emitted = 0
    elif violation:
        phase = 4
    elif (state == 1) | (state == 2):
        if retiring:
            frontier = smallest
            emitted = 1
        # Retire the OLD minimum before inserting the new input. Each lane
        # independently chooses its own or an adjacent old record, or the
        # incoming key. All insertion predicates come from parallel compares.
        # Invalid suffix words are immaterial; count is the validity mask.
        if retiring:
            if adding:
                if before[1]:
                    slots[0] = req.key
                else:
                    slots[0] = old_slots[1]
            else:
                slots[0] = old_slots[1]
        elif adding:
            if before[0]:
                slots[0] = req.key
        if retiring:
            if adding:
                if before[1]:
                    slots[1] = old_slots[1]
                elif before[2]:
                    slots[1] = req.key
                else:
                    slots[1] = old_slots[2]
            else:
                slots[1] = old_slots[2]
        elif adding:
            if before[0]:
                slots[1] = old_slots[0]
            elif before[1]:
                slots[1] = req.key
        if retiring:
            if adding:
                if before[2]:
                    slots[2] = old_slots[2]
                elif before[3]:
                    slots[2] = req.key
                else:
                    slots[2] = old_slots[3]
            else:
                slots[2] = old_slots[3]
        elif adding:
            if before[1]:
                slots[2] = old_slots[1]
            elif before[2]:
                slots[2] = req.key
        if retiring:
            if adding:
                if before[3]:
                    slots[3] = old_slots[3]
                elif before[4]:
                    slots[3] = req.key
                else:
                    slots[3] = old_slots[4]
            else:
                slots[3] = old_slots[4]
        elif adding:
            if before[2]:
                slots[3] = old_slots[2]
            elif before[3]:
                slots[3] = req.key
        if retiring:
            if adding:
                if before[4]:
                    slots[4] = old_slots[4]
                elif before[5]:
                    slots[4] = req.key
                else:
                    slots[4] = old_slots[5]
            else:
                slots[4] = old_slots[5]
        elif adding:
            if before[3]:
                slots[4] = old_slots[3]
            elif before[4]:
                slots[4] = req.key
        if retiring:
            if adding:
                if before[5]:
                    slots[5] = old_slots[5]
                elif before[6]:
                    slots[5] = req.key
                else:
                    slots[5] = old_slots[6]
            else:
                slots[5] = old_slots[6]
        elif adding:
            if before[4]:
                slots[5] = old_slots[4]
            elif before[5]:
                slots[5] = req.key
        if retiring:
            if adding:
                if before[6]:
                    slots[6] = old_slots[6]
                elif before[7]:
                    slots[6] = req.key
                else:
                    slots[6] = old_slots[7]
            else:
                slots[6] = old_slots[7]
        elif adding:
            if before[5]:
                slots[6] = old_slots[5]
            elif before[6]:
                slots[6] = req.key
        if retiring:
            if adding:
                if ~before[7]:
                    slots[7] = req.key
        elif adding:
            if before[6]:
                slots[7] = old_slots[6]
            elif before[7]:
                slots[7] = req.key
        if retiring & (~adding):
            count = n-1
        elif adding & (~retiring):
            count = n+1
        if (state == 1) & req.seal & (~req.add):
            phase = 2
        elif (state == 2) & ((n == 0) | ((n == 1) & retiring)):
            phase = 3
    return sort_status_t(ready=ready, accepted=adding, valid=output_valid,
        key=smallest, done=(state == 3) & (~req.cancel),
        error=((state == 4) | violation) & (~req.cancel), count=n)


def pack_sort_key(word, identity):
    """Host encoding of exactly the RD03 ordering plus a stable tie-breaker."""
    if not 0 <= word < (1 << 47) or not 0 <= identity < 512:
        raise ValueError('endpoint exceeds sort key fields')
    x = word & 2047
    start = (word >> 17) & 1
    upper = word >> 18
    layer = (word >> 11) & 63
    return (x << 45) | (start << 44) | (upper << 15) | (layer << 9) | identity


def unpack_sort_key(key):
    identity = key & 511
    layer = (key >> 9) & 63
    upper = (key >> 15) & ((1 << 29)-1)
    start = (key >> 44) & 1
    x = (key >> 45) & 2047
    return x | (layer << 11) | (start << 17) | (upper << 18), identity
