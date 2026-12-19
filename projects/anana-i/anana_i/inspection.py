# pyright: reportInvalidTypeForm=none
"""Bounded canonical ASCII inspection encoder over a private frozen policy.

No Python JSON/string operations participate in hardware. A count-only traversal
preflights the entire result; a second identical traversal yields bytes from the
same immutable snapshot. Fixed-size token registers never hold unbounded output.
"""
from pypeline import *
from anana_i.authority import authority_t
from anana_i.channels import uint128_t, uint256_t


@struct
class row_t(NamedTuple):
    key: uint128_t
    app: uint32_t
    inc: uint32_t
    name: uint256_t
    object: uint128_t
    selector: uint8_t
    rights: uint16_t
    conditions: uint8_t
    session: uint32_t


@hw_func
def next_row(s: authority_t, group: uint3_t, cursor: uint128_t,
             app: uint32_t, inc: uint32_t, all_rows: uint1_t) -> row_t:
    out: row_t
    for i in range(32):
        a = s.admins[i]
        g = s.grants[i]
        if (group == 1) & (a.rights != 0) & (all_rows | ((a.application == app) & (a.incarnation == inc))) & (a.order > cursor) & ((out.key == 0) | (a.order < out.key)):
            out.key = uint128_t(a.order)
            out.app = a.application
            out.inc = a.incarnation
            out.name = a.name
            out.rights = a.rights
        if (group == 2) & (g.rights != 0) & (all_rows | ((g.application == app) & (g.incarnation == inc))) & (g.order > cursor) & ((out.key == 0) | (g.order < out.key)):
            out.key = uint128_t(g.order)
            out.app = g.application
            out.inc = g.incarnation
            out.name = g.name
            out.object = g.object
            out.selector = g.selector
            out.rights = g.rights
            out.conditions = g.conditions
            out.session = g.session
    for i in range(16):
        t = s.sessions[i]
        key: uint128_t = (uint128_t(t.application) << 64) | (uint128_t(t.incarnation) << 32) | uint128_t(t.session)
        if (group == 3) & (t.session != 0) & (all_rows | ((t.application == app) & (t.incarnation == inc))) & (key > cursor) & ((out.key == 0) | (key < out.key)):
            out.key = key
            out.app = t.application
            out.inc = t.incarnation
            out.session = t.session
    for i in range(8):
        p = s.principals[i]
        key: uint128_t = (uint128_t(p.application) << 32) | uint128_t(p.incarnation)
        if (group == 4) & p.live & p.suspended & (all_rows | ((p.application == app) & (p.incarnation == inc))) & (key > cursor) & ((out.key == 0) | (key < out.key)):
            out.key = key
            out.app = p.application
            out.inc = p.incarnation
    return out


@struct
class encoder_t(NamedTuple):
    phase: uint8_t
    mode: uint3_t
    cursor: uint128_t
    row: row_t
    chunk: uint256_t
    length: uint6_t
    raw: uint256_t
    remaining: uint5_t
    number: uint64_t
    position: uint5_t
    digit: uint8_t
    leading: uint1_t


@hw_func
def hex_digit(v: uint8_t) -> uint8_t:
    return uint8_t(v + 48) if v < 10 else uint8_t(v + 87)


@hw_func
def unicode_escape(v: uint16_t) -> uint64_t:
    return uint64_t(30044) | (uint64_t(hex_digit(uint8_t((v >> 12) & 15))) << 16) | (uint64_t(hex_digit(uint8_t((v >> 8) & 15))) << 24) | (uint64_t(hex_digit(uint8_t((v >> 4) & 15))) << 32) | (uint64_t(hex_digit(uint8_t(v & 15))) << 40)


POWERS = tuple(10**i for i in range(20))


@hw_func
def advance(s: encoder_t, snapshot: authority_t, domain: uint64_t,
            app: uint32_t, inc: uint32_t, all_rows: uint1_t,
            consume: uint1_t, fast: uint1_t) -> encoder_t:
    out: encoder_t = s
    if s.length != 0:
        if consume:
            out.chunk = 0 if fast else s.chunk >> 8
            out.length = 0 if fast else s.length - 1
    elif s.mode == 1:
        power: uint64_t = 1
        start_pos: uint5_t = 0
        for i in range(20):
            if s.position == i:
                power = uint64_t(POWERS[i])
            if s.number >= uint64_t(POWERS[i]):
                start_pos = i
        if (s.position == 19) & (~s.leading) & (s.digit == 0) & (start_pos < 19):
            out.position = start_pos
        elif s.number >= power:
            out.number = s.number - power
            out.digit = s.digit + 1
        else:
            if s.leading | (s.digit != 0) | (s.position == 0):
                out.chunk = uint256_t(s.digit + 48)
                out.length = 1
                out.leading = 1
            out.digit = 0
            if s.position == 0:
                out.mode = 0
            else:
                out.position = s.position - 1
    elif s.mode == 2:
        if s.raw == 0:
            out.mode = 0
        else:
            b: uint8_t = uint8_t(s.raw)
            c: uint8_t = uint8_t(s.raw >> 8)
            d: uint8_t = uint8_t(s.raw >> 16)
            e: uint8_t = uint8_t(s.raw >> 24)
            cp: uint32_t = uint32_t(b)
            out.raw = s.raw >> 8
            if b >= 240:
                cp = (uint32_t(b & 7) << 18) | (uint32_t(c & 63) << 12) | (uint32_t(d & 63) << 6) | uint32_t(e & 63)
                out.raw = s.raw >> 32
            elif b >= 224:
                cp = (uint32_t(b & 15) << 12) | (uint32_t(c & 63) << 6) | uint32_t(d & 63)
                out.raw = s.raw >> 24
            elif b >= 192:
                cp = (uint32_t(b & 31) << 6) | uint32_t(c & 63)
                out.raw = s.raw >> 16
            if cp >= 65536:
                u: uint32_t = cp - 65536
                out.chunk = uint256_t(unicode_escape(uint16_t(55296 + (u >> 10)))) | (uint256_t(unicode_escape(uint16_t(56320 + (u & 1023)))) << 48)
                out.length = 12
            elif (cp == 34) | (cp == 92) | (cp == 8) | (cp == 9) | (cp == 10) | (cp == 12) | (cp == 13):
                esc: uint8_t = uint8_t(cp)
                if cp == 8:
                    esc = 98
                elif cp == 9:
                    esc = 116
                elif cp == 10:
                    esc = 110
                elif cp == 12:
                    esc = 102
                elif cp == 13:
                    esc = 114
                out.chunk = uint256_t(92) | (uint256_t(esc) << 8)
                out.length = 2
            elif (cp < 32) | (cp >= 127):
                out.chunk = uint256_t(unicode_escape(uint16_t(cp)))
                out.length = 6
            else:
                out.chunk = uint256_t(cp)
                out.length = 1
    elif s.mode == 3:
        if s.remaining == 0:
            out.mode = 0
            out.chunk = 34
            out.length = 1
        else:
            b: uint8_t = uint8_t(s.raw)
            out.chunk = uint256_t(hex_digit(b >> 4)) | (uint256_t(hex_digit(b & 15)) << 8)
            out.length = 2
            out.raw = s.raw >> 8
            out.remaining = s.remaining - 1
    else:
        group: uint3_t = 0
        if s.phase == 1:
            group = 1
        if s.phase == 17:
            group = 2
        if s.phase == 39:
            group = 3
        if s.phase == 49:
            group = 4
        row = next_row(snapshot, group, s.cursor, app, inc, all_rows)
        # Explicit token program. Only canonical logical fields are selected.
        if s.phase == 0:
            out.phase = 1
            out.chunk = uint256_t(110286782347937680801735291)
            out.length = 11
        elif s.phase == 1:
            out.phase = 2
            if row.key == 0:
                out.phase = 12
                out.cursor = 0
            else:
                out.row = row
                out.cursor = row.key
                if s.cursor != 0:
                    out.chunk = 44
                    out.length = 1
        elif s.phase == 2:
            out.phase = 3
            out.chunk = uint256_t(10575920871155652334027940475)
            out.length = 12
        elif s.phase == 3:
            out.phase = 4
            out.mode = 2
            out.raw = s.row.name
        elif s.phase == 4:
            out.phase = 5
            out.chunk = uint256_t(17991779266995851578951097634)
            out.length = 12
        elif s.phase == 5:
            out.phase = 6
            out.mode = 1
            out.number = uint64_t(s.row.rights)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 6:
            out.phase = 7
            out.chunk = uint256_t(28233416298725027617845748268)
            out.length = 12
        elif s.phase == 7:
            out.phase = 8
            out.mode = 1
            out.number = uint64_t(s.row.app)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 8:
            out.phase = 9
            out.chunk = uint256_t(44)
            out.length = 1
        elif s.phase == 9:
            out.phase = 10
            out.mode = 1
            out.number = uint64_t(s.row.inc)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 10:
            out.phase = 11
            out.chunk = uint256_t(32093)
            out.length = 2
        elif s.phase == 11:
            out.phase = 12
            out.phase = 1
        elif s.phase == 12:
            out.phase = 13
            out.chunk = uint256_t(70280294733384940033027165)
            out.length = 11
        elif s.phase == 13:
            out.phase = 14
            out.mode = 1
            out.number = uint64_t(domain)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 14:
            out.phase = 15
            out.chunk = uint256_t(1072390497200299647532)
            out.length = 9
        elif s.phase == 15:
            out.phase = 16
            out.mode = 1
            out.number = uint64_t(snapshot.epoch)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 16:
            out.phase = 17
            out.chunk = uint256_t(110286782349631976915804716)
            out.length = 11
        elif s.phase == 17:
            out.phase = 18
            if row.key == 0:
                out.phase = 36
                out.cursor = 0
            else:
                out.row = row
                out.cursor = row.key
                if s.cursor != 0:
                    out.chunk = 44
                    out.length = 1
        elif s.phase == 18:
            out.phase = 19
            out.chunk = uint256_t(1179109238821379460431710190248571)
            out.length = 14
        elif s.phase == 19:
            out.phase = 20
            out.mode = 1
            out.number = uint64_t(s.row.conditions)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 20:
            out.phase = 21
            out.chunk = uint256_t(274532764694150567305772)
            out.length = 10
        elif s.phase == 21:
            out.phase = 22
            out.mode = 1
            out.number = uint64_t(s.row.rights)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 22:
            out.phase = 23
            out.chunk = uint256_t(7227754563251313930159118295596)
            out.length = 13
        elif s.phase == 23:
            out.phase = 24
            out.mode = 1
            out.number = uint64_t(uint64_t(5) if s.row.selector == 3 else uint64_t(2))
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 24:
            out.phase = 25
            out.chunk = uint256_t(8748)
            out.length = 2
        elif s.phase == 25:
            out.phase = 26
            out.mode = 2
            out.raw = s.row.name
        elif s.phase == 26:
            out.phase = 27
            out.chunk = uint256_t(11298)
            out.length = 2
        elif s.phase == 27:
            out.phase = 28
            if s.row.selector == 2:
                out.chunk = 34
                out.length = 1
                out.mode = 3
                out.raw = uint256_t(s.row.object)
                out.remaining = 16
            else:
                out.chunk = 1819047278
                out.length = 4
        elif s.phase == 28:
            out.phase = 29
            out.chunk = uint256_t(17991755563005163096575716445)
            out.length = 12
        elif s.phase == 29:
            out.phase = 30
            out.mode = 1
            out.number = uint64_t(s.row.session)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 30:
            out.phase = 31
            out.chunk = uint256_t(28233416298725027617845748268)
            out.length = 12
        elif s.phase == 31:
            out.phase = 32
            out.mode = 1
            out.number = uint64_t(s.row.app)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 32:
            out.phase = 33
            out.chunk = uint256_t(44)
            out.length = 1
        elif s.phase == 33:
            out.phase = 34
            out.mode = 1
            out.number = uint64_t(s.row.inc)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 34:
            out.phase = 35
            out.chunk = uint256_t(32093)
            out.length = 2
        elif s.phase == 35:
            out.phase = 36
            out.phase = 17
        elif s.phase == 36:
            out.phase = 37
            out.chunk = uint256_t(4605889424129318956606525942877)
            out.length = 13
        elif s.phase == 37:
            out.phase = 38
            out.mode = 1
            out.number = uint64_t(snapshot.revision)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 38:
            out.phase = 39
            out.chunk = uint256_t(7227754567954875085257952141868)
            out.length = 13
        elif s.phase == 39:
            out.phase = 40
            if row.key == 0:
                out.phase = 48
                out.cursor = 0
            else:
                out.row = row
                out.cursor = row.key
                if s.cursor != 0:
                    out.chunk = 44
                    out.length = 1
        elif s.phase == 40:
            out.phase = 41
            out.chunk = uint256_t(23387)
            out.length = 2
        elif s.phase == 41:
            out.phase = 42
            out.mode = 1
            out.number = uint64_t(s.row.app)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 42:
            out.phase = 43
            out.chunk = uint256_t(44)
            out.length = 1
        elif s.phase == 43:
            out.phase = 44
            out.mode = 1
            out.number = uint64_t(s.row.inc)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 44:
            out.phase = 45
            out.chunk = uint256_t(11357)
            out.length = 2
        elif s.phase == 45:
            out.phase = 46
            out.mode = 1
            out.number = uint64_t(s.row.session)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 46:
            out.phase = 47
            out.chunk = uint256_t(93)
            out.length = 1
        elif s.phase == 47:
            out.phase = 48
            out.phase = 39
        elif s.phase == 48:
            out.phase = 49
            out.chunk = uint256_t(473678118712283359083530922225708125)
            out.length = 15
        elif s.phase == 49:
            out.phase = 50
            if row.key == 0:
                out.phase = 56
                out.cursor = 0
            else:
                out.row = row
                out.cursor = row.key
                if s.cursor != 0:
                    out.chunk = 44
                    out.length = 1
        elif s.phase == 50:
            out.phase = 51
            out.chunk = uint256_t(91)
            out.length = 1
        elif s.phase == 51:
            out.phase = 52
            out.mode = 1
            out.number = uint64_t(s.row.app)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 52:
            out.phase = 53
            out.chunk = uint256_t(44)
            out.length = 1
        elif s.phase == 53:
            out.phase = 54
            out.mode = 1
            out.number = uint64_t(s.row.inc)
            out.position = 19
            out.digit = 0
            out.leading = 0
        elif s.phase == 54:
            out.phase = 55
            out.chunk = uint256_t(93)
            out.length = 1
        elif s.phase == 55:
            out.phase = 56
            out.phase = 49
        elif s.phase == 56:
            out.phase = 255
            out.chunk = uint256_t(2539280600337735025035080722689117)
            out.length = 14
    return out
