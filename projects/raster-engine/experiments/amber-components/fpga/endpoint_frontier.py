# pyright: reportInvalidTypeForm=none
"""Isolated row-successor stage with a lower bound on unread survivor X."""
from pypeline import *
from fpga.endpoint_sort import uint56_t

END_OF_ROW = 2048


@struct
class frontier_request_t(NamedTuple):
    begin: uint1_t
    compare: uint1_t
    apply: uint1_t
    floor: uint12_t
    keep: uint1_t
    survivor: uint56_t
    has_entrant: uint1_t
    entrant: uint56_t


@struct
class frontier_status_t(NamedTuple):
    write: uint1_t
    key: uint56_t
    take_entrant: uint1_t
    done: uint1_t
    fault: uint1_t
    pending: uint5_t


def make_endpoint_frontier(capacity=8):
    if capacity not in (8, 12):
        raise ValueError("unsupported frontier capacity")
    @hw_func
    def endpoint_frontier(req: frontier_request_t) -> frontier_status_t:
        """Accept one A response each clock and emit at most one B write.

        Floor bounds the arriving and all unread survivors. END_OF_ROW indicates
        the survivor stream has drained. Entrant is the head of a complete sorted
        second stream. B accepts every write.
        """
        slots: Reg[uint56_t[capacity]]
        count: Reg[uint5_t] = 0
        active: Reg[uint1_t] = 0
        fault: Reg[uint1_t] = 0
        insert_before: Reg[uint1_t[capacity+1]]
        entrant_precedes_head: Reg[uint1_t] = 0
        old: uint56_t[capacity] = slots
        n: uint5_t = count
        running: uint1_t = active & (~fault) & req.apply
        choose_entrant: uint1_t = entrant_precedes_head
        head: uint56_t = old[0]
        if choose_entrant:
            head = req.entrant
        safe: uint1_t = running & ((n != 0) | req.has_entrant) & (uint12_t(head >> 45) < req.floor)
        pop: uint1_t = safe & (~choose_entrant)
        adding: uint1_t = running & req.keep
        overflow: uint1_t = adding & (n == capacity) & (~pop)
        invalid_floor: uint1_t = running & ((req.floor > END_OF_ROW)
            | (req.keep & (uint12_t(req.survivor >> 45) < req.floor)))
        invalid: uint1_t = overflow | invalid_floor
        done: uint1_t = running & (~invalid) & (req.floor == END_OF_ROW) & (n == 0) & (~req.has_entrant)

        before: uint1_t[capacity+1] = insert_before
        # The slots and both incoming records are immutable from comparison
        # through application. Keep the width of each parallel comparison small.
        if req.compare:
            insert_before[capacity] = 1
            for i in range(capacity):
                slot: uint56_t = old[i]
                high_before: uint1_t = req.survivor[55:32] < slot[55:32]
                high_equal: uint1_t = req.survivor[55:32] == slot[55:32]
                low_before: uint1_t = req.survivor[31:0] < slot[31:0]
                insert_before[i] = (n <= i) | high_before | (high_equal & low_before)
            entrant_precedes_head = req.has_entrant & ((n == 0) | (req.entrant < old[0]))

        if invalid:
            fault = 1
        elif running:
            for i in range(capacity):
                # If the head retires, shift the insertion point one lane left.
                if pop:
                    if adding & before[i+1]:
                        if (i == 0) | (~before[i]):
                            slots[i] = req.survivor
                    elif i+1 < capacity:
                        slots[i] = old[i+1]
                elif adding & before[i]:
                    if i == 0:
                        slots[i] = req.survivor
                    elif before[i-1]:
                        slots[i] = old[i-1]
                    else:
                        slots[i] = req.survivor
            count = n + uint5_t(adding) - uint5_t(pop)
            if done:
                active = 0
        elif req.begin & (~fault):
            active = 1
            count = 0

        return frontier_status_t(write=safe & (~invalid), key=head,
            take_entrant=safe & choose_entrant & (~invalid),
            done=done, fault=fault | invalid, pending=n)
    return endpoint_frontier


endpoint_frontier = make_endpoint_frontier()
