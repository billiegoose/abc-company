"""Optional resident USER2 transport; never imported by the minimum core."""


def validate_jtag_port(topology, lifecycle_sources=()):
    """Return the uniquely provisioned ordinary ingress index or reject.

    The ANJ1 adapter attests exact path [3], endpoint incarnation 1. A new
    principal/domain must be configured through the trusted fabric, never a scan.
    Call at composition time, before instantiating resident_jtag.
    """
    topology.validate()
    ports = [(i, p) for i, p in enumerate(topology.ports) if p.path == (3,)]
    if len(ports) != 1 or ports[0][1].trusted or (3,) in lifecycle_sources:
        raise ValueError('resident JTAG requires one ordinary [3] ingress')
    source = next(s for s in topology.sources if s.path == (3,))
    if source.endpoint != 1 or source.application in (1, 2):
        raise ValueError('resident JTAG requires a non-bootstrap principal at endpoint 1')
    if any(s.path != (3,) and s.application == source.application for s in topology.sources):
        raise ValueError('resident JTAG principal must be dedicated')
    if any(r.path == (3,) and r.service != -1 for r in topology.routes):
        raise ValueError('resident JTAG has no public service lane')
    return ports[0][0]
