# pyright: reportInvalidTypeForm=none
"""Bounded protected ABI v2 policy. Pure hardware transitions, no host oracle imports.

State is private to the secured fabric. Catalog evidence is a trusted mount-side
interface, never a request field. All loops have fixed elaboration bounds.
"""
from pypeline import *
from anana_i.channels import request_t, uint128_t, uint256_t


@struct
class principal_t(NamedTuple):
    application: uint32_t
    incarnation: uint32_t  # retained high water even when not live
    live: uint1_t
    conditions: uint8_t
    suspended: uint1_t
    session_high: uint32_t


@struct
class grant_t(NamedTuple):
    application: uint32_t
    incarnation: uint32_t
    name: uint256_t
    selector: uint8_t
    object: uint128_t
    rights: uint16_t  # zero denotes an unused row
    conditions: uint8_t
    session: uint32_t
    order: uint32_t


@struct
class admin_t(NamedTuple):
    application: uint32_t
    incarnation: uint32_t
    name: uint256_t
    rights: uint16_t
    order: uint32_t


@struct
class session_t(NamedTuple):
    application: uint32_t
    incarnation: uint32_t
    session: uint32_t


@struct
class authority_t(NamedTuple):
    principals: principal_t[8]
    grants: grant_t[32]
    admins: admin_t[32]
    sessions: session_t[16]
    revision: uint32_t
    epoch: uint32_t


@struct
class catalog_t(NamedTuple):
    valid: uint1_t
    domain: uint64_t
    name: uint256_t
    current: uint128_t  # zero = verified absence


@struct
class guard_t(NamedTuple):
    catalog: catalog_t
    commit: uint1_t  # sealed, verified private result; producer is quiescent
    ticket: uint32_t
    domain: uint64_t
    transaction: uint8_t
    selected: uint128_t
    inspection_admin: uint1_t  # protected root adapter, never a wire-frame field
    public_result: uint1_t  # verified mount attests entire staged result is unprotected


@hw_func
def live(s: authority_t, app: uint32_t, inc: uint32_t) -> uint1_t:
    found: uint1_t = 0
    for i in range(8):
        p = s.principals[i]
        found = found | (p.live & (p.application == app) & (p.incarnation == inc))
    return found


@hw_func
def name_valid(r: request_t) -> uint1_t:
    good: uint1_t = r.name_length <= 32
    left: uint3_t = 0
    low: uint8_t = 128
    high: uint8_t = 191
    for i in range(32):
        b: uint8_t = uint8_t(r.name >> (8 * i))
        if i >= r.name_length:
            good = good & (b == 0)
        elif left != 0:
            good = good & (b >= low) & (b <= high)
            left = left - 1
            low = 128
            high = 191
        elif (b == 0) | (b >= 128):
            low = 128
            high = 191
            if (b >= 194) & (b <= 223):
                left = 1
            elif (b >= 224) & (b <= 239):
                left = 2
                low = 160 if b == 224 else 128
                high = 159 if b == 237 else 191
            elif (b >= 240) & (b <= 244):
                left = 3
                low = 144 if b == 240 else 128
                high = 143 if b == 244 else 191
            else:
                good = 0
    return good & (left == 0)


@hw_func
def frame_status(r: request_t) -> uint8_t:
    op: uint8_t = r.opcode
    data: uint1_t = (op >= 1) & (op <= 4)
    admin: uint1_t = (op >= 32) & (op <= 35)
    lifecycle: uint1_t = (op >= 48) & (op <= 53)
    inspect: uint1_t = (op == 16) | (op == 17)
    select: uint1_t = data | admin | (op == 53)
    subject: uint1_t = admin | (lifecycle & (op != 53))
    rights: uint1_t = (op >= 32) & (op <= 34)
    session: uint1_t = (op == 32) | (op == 50) | (op == 51)
    status: uint8_t = 0
    if ~(data | admin | lifecycle | inspect):
        status = 2
    if (r.destination != (uint64_t(513) if data else (uint64_t(1537) if lifecycle else uint64_t(1281)))):
        status = 2
    if rights & ((r.rights == 0) | (r.rights >= 32)):
        status = 2
    if ((op == 32) & ((r.conditions >= 4) | (r.lifetime > 1))) | ((op == 52) & ((r.conditions >= 4) | (r.control > 1))):
        status = 2
    if select & (r.selector == 2) & (r.object == 0):
        status = 2
    if ((op == 1) & (r.length > 8191)) | (((op == 3) | (op == 4)) & (r.length > 100)):
        status = 9
    malformed: uint1_t = (~name_valid(r)) | (r.version != 2) | (r.transaction > 15) | (r.endpoint_incarnation == 0) | (r.domain == 0) | (r.reserved != 0)
    if select:
        malformed = malformed | ((r.selector != 1) & (r.selector != 2))
        malformed = malformed | ((r.selector == 1) & (r.object != 0) & (op != 53))
        if (op == 3) | (op == 4) | (op == 34) | (op == 35) | (op == 53):
            malformed = malformed | (r.selector != 1)
        if op == 2:
            malformed = malformed | (r.selector != 2)
    else:
        malformed = malformed | (r.selector != 0) | (r.name_length != 0) | (r.name != 0) | (r.object != 0)
    if subject:
        malformed = malformed | (r.subject_application == 0) | (r.subject_incarnation == 0)
    else:
        malformed = malformed | (r.subject_application != 0) | (r.subject_incarnation != 0)
    if ~rights:
        malformed = malformed | (r.rights != 0)
    if ~session:
        malformed = malformed | (r.session != 0)
    if (op != 32) & (op != 52):
        malformed = malformed | (r.conditions != 0)
    if op != 32:
        malformed = malformed | (r.lifetime != 0)
    if op != 52:
        malformed = malformed | (r.control != 0)
    if not ((op == 1) | (op == 3) | (op == 4)):
        malformed = malformed | (r.offset != 0) | (r.length != 0)
    if op == 32:
        malformed = malformed | ((r.session != 0) != (r.lifetime == 1))
    if (op == 50) | (op == 51):
        malformed = malformed | (r.session == 0)
    if op == 33:
        malformed = malformed | ((r.rights & (r.rights - 1)) != 0)
    return uint8_t(1) if malformed else status


@hw_func
def can_admin(s: authority_t, app: uint32_t, inc: uint32_t,
              name: uint256_t, rights: uint16_t) -> uint1_t:
    allowed: uint1_t = (app == 1) & (inc == 1)
    for i in range(32):
        a = s.admins[i]
        allowed = allowed | ((a.rights != 0) & (a.application == app) & (a.incarnation == inc) & (a.name == name) & ((rights & a.rights) == rights))
    return live(s, app, inc) & allowed


@hw_func
def authorized(s: authority_t, r: request_t, app: uint32_t,
               inc: uint32_t, right: uint16_t) -> uint1_t:
    usable: uint1_t = 0
    signals: uint8_t = 0
    for i in range(8):
        p = s.principals[i]
        if p.live & (p.application == app) & (p.incarnation == inc):
            usable = ~p.suspended
            signals = p.conditions
    allowed: uint1_t = 0
    for i in range(32):
        g = s.grants[i]
        # Session closure/retirement removes rows atomically. No session token
        # supplied by the caller participates in authorization.
        allowed = allowed | ((g.rights != 0) & (g.application == app) & (g.incarnation == inc) & (g.name == r.name) & (g.selector == r.selector) & (g.object == r.object) & ((g.rights & right) == right) & ((g.conditions & signals) == g.conditions))
    return usable & allowed


# Selector 3 is an internal-only representation of Name(5, @inspection).
# No public ABI frame can encode it; filesystem authorization matches 1 or 2.
INSPECTION_NAME = int.from_bytes(b'@inspection', 'little')
PROTECTED_V1 = int.from_bytes(b'@anana-capabilities-v1', 'little')
PROTECTED_V2 = int.from_bytes(b'@anana-authority-v2', 'little')


@hw_func
def inspection_allowed(s: authority_t, app: uint32_t, inc: uint32_t) -> uint1_t:
    usable: uint1_t = 0
    signals: uint8_t = 0
    for i in range(8):
        p = s.principals[i]
        if p.live & (p.application == app) & (p.incarnation == inc):
            usable = ~p.suspended
            signals = p.conditions
    allowed: uint1_t = 0
    for i in range(32):
        g = s.grants[i]
        allowed = allowed | ((g.selector == 3) & (g.rights == 1) & (g.application == app) & (g.incarnation == inc) & ((g.conditions & signals) == g.conditions))
    return usable & allowed


@hw_func
def admission(s: authority_t, r: request_t, app: uint32_t, inc: uint32_t) -> uint8_t:
    status: uint8_t = 0
    if (r.opcode >= 1) & (r.opcode <= 4):
        right: uint16_t = 1
        if r.opcode == 2:
            right = 2
        elif r.opcode == 3:
            right = 4
        elif r.opcode == 4:
            right = 8
        permitted: uint1_t = authorized(s, r, app, inc, right)
        if (r.opcode == 3) | (r.opcode == 4):
            permitted = permitted & authorized(s, r, app, inc, uint16_t(16))
        if (~permitted) | (r.name == uint256_t(PROTECTED_V1)) | (r.name == uint256_t(PROTECTED_V2)):
            status = 3
    if ~live(s, app, inc):
        status = 4
    wire: uint8_t = frame_status(r)
    if wire != 0:
        status = wire
    return status


@struct
class change_t(NamedTuple):
    state: authority_t
    status: uint8_t


@hw_func
def transition(s: authority_t, r: request_t, app: uint32_t, inc: uint32_t,
               lifecycle: uint1_t, catalog: catalog_t, inspection_admin: uint1_t) -> change_t:
    out: change_t
    out.state = s
    initial_status: uint8_t = admission(s, r, app, inc)
    status: uint8_t = initial_status
    op: uint8_t = r.opcode
    subject_live: uint1_t = live(s, r.subject_application, r.subject_incarnation)
    root: uint1_t = live(s, app, inc) & (app == 1) & (inc == 1)
    selector: uint8_t = r.selector
    if inspection_admin:
        selector = 3
        if (~root) | (~lifecycle) | ((op != 32) & (op != 33)) | (r.name != uint256_t(INSPECTION_NAME)) | (r.selector != 1) | (r.rights != 1):
            status = 3
    pslot: uint4_t = 8
    empty_p: uint4_t = 8
    gslot: uint6_t = 32
    aslot: uint6_t = 32
    sslot: uint5_t = 16
    session_ok: uint1_t = r.session == 0
    for i in range(8):
        if s.principals[i].application == r.subject_application:
            pslot = i
        if (s.principals[i].application == 0) & (empty_p == 8):
            empty_p = i
    for i in range(32):
        if (s.grants[i].rights == 0) & (gslot == 32):
            gslot = i
        if (s.admins[i].rights == 0) & (aslot == 32):
            aslot = i
    for i in range(16):
        t = s.sessions[i]
        session_ok = session_ok | ((t.application == r.subject_application) & (t.incarnation == r.subject_incarnation) & (t.session == r.session))
        if (t.session == 0) & (sslot == 16):
            sslot = i
    if (op >= 32) & (op <= 34):
        if ~can_admin(s, app, inc, r.name, r.rights):
            status = 3
    if (op == 32) | (op == 34):
        if ~subject_live:
            status = 4
    if (op == 35) & (~root):
        status = 3
    if op >= 48:
        if (~root) | (~lifecycle):
            status = 3
    if op == 32:
        if ~session_ok:
            status = 3
        if r.selector == 2:
            if (~catalog.valid) | (catalog.domain != r.domain) | (catalog.name != r.name) | (catalog.current != r.object):
                status = 3
        if gslot == 32:
            status = uint8_t(7) if status == 0 else status
    if (op == 34) & (aslot == 32) & (status == 0):
        status = 7
    if op == 48:
        if pslot != 8:
            for i in range(8):
                if pslot == i:
                    if r.subject_incarnation <= s.principals[i].incarnation:
                        status = uint8_t(4) if status == 0 else status
                    elif s.principals[i].live:
                        status = uint8_t(6) if status == 0 else status
        elif empty_p == 8:
            status = uint8_t(7) if status == 0 else status
        else:
            pslot = empty_p
    if (op == 49) | (op == 50) | (op == 52):
        if ~subject_live:
            status = uint8_t(4) if status == 0 else status
    if op == 50:
        for i in range(8):
            if (pslot == i) & (r.session <= s.principals[i].session_high):
                status = uint8_t(4) if status == 0 else status
        if (sslot == 16) & (status == 0):
            status = 7
    # BIND belongs to the verified catalog controller, not policy RAM. Inspection
    # serialization is supplied by a separate protected endpoint; never dump RAM.
    if (op == 53) | (op == 16) | (op == 17) | (op < 32):
        status = uint8_t(2) if status == 0 else status
    wire: uint8_t = frame_status(r)
    if wire != 0:
        status = wire
    if initial_status != 0:
        status = initial_status
    if ((s.revision == 0xffffffff) | (s.epoch == 0xffffffff)) & (status == 0):
        status = 7
    if status == 0:
        out.state.revision = s.revision + 1
        if (op == 33) | (op == 49) | (op == 51) | (op == 52):
            out.state.epoch = s.epoch + 1
        for i in range(8):
            if pslot == i:
                if op == 48:
                    p: principal_t
                    p.application = r.subject_application
                    p.incarnation = r.subject_incarnation
                    p.live = 1
                    out.state.principals[i] = p
                if op == 49:
                    out.state.principals[i].live = 0
                    out.state.principals[i].conditions = 0
                    out.state.principals[i].suspended = 0
                    out.state.principals[i].session_high = 0
                if op == 50:
                    out.state.principals[i].session_high = r.session
                if op == 52:
                    out.state.principals[i].conditions = r.conditions
                    out.state.principals[i].suspended = uint1_t(r.control)
        for i in range(32):
            if (op == 32) & (gslot == i):
                g: grant_t
                g.application = r.subject_application
                g.incarnation = r.subject_incarnation
                g.name = r.name
                g.selector = selector
                g.object = r.object
                g.rights = r.rights
                g.conditions = r.conditions
                g.session = r.session
                g.order = s.revision + 1
                out.state.grants[i] = g
            if (op == 34) & (aslot == i):
                a: admin_t
                a.application = r.subject_application
                a.incarnation = r.subject_incarnation
                a.name = r.name
                a.rights = r.rights
                a.order = s.revision + 1
                out.state.admins[i] = a
            g = s.grants[i]
            same_g: uint1_t = (g.application == r.subject_application) & (g.incarnation == r.subject_incarnation)
            if same_g & (op == 33) & (g.name == r.name) & (g.selector == selector) & (g.object == r.object):
                out.state.grants[i].rights = g.rights & (~r.rights)
            if same_g & ((op == 49) | ((op == 51) & (r.session != 0) & (g.session == r.session))):
                out.state.grants[i].rights = 0
            a = s.admins[i]
            if (a.application == r.subject_application) & (a.incarnation == r.subject_incarnation) & ((op == 49) | ((op == 35) & (a.name == r.name))):
                out.state.admins[i].rights = 0
        for i in range(16):
            if (op == 50) & (sslot == i):
                out.state.sessions[i] = session_t(application=r.subject_application, incarnation=r.subject_incarnation, session=r.session)
            t = s.sessions[i]
            if (t.application == r.subject_application) & (t.incarnation == r.subject_incarnation) & ((op == 49) | ((op == 51) & (t.session == r.session))):
                out.state.sessions[i].session = 0
    out.status = status
    return out


@hw_func
def commit_status(s: authority_t, r: request_t, app: uint32_t,
                  inc: uint32_t, evidence: guard_t) -> uint8_t:
    status: uint8_t = admission(s, r, app, inc)
    if status == 0:
        if (r.opcode == 1) | (r.opcode == 2):
            if r.selector == 2:
                if evidence.selected != r.object:
                    status = 4
            elif (~evidence.catalog.valid) | (evidence.catalog.domain != r.domain) | (evidence.catalog.name != r.name):
                status = 4
            elif evidence.catalog.current == 0:
                status = 8
            elif evidence.catalog.current != evidence.selected:
                status = 4
    return status
