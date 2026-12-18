"""Compile-time sparse topology validation; never loaded by synthesized logic."""
from dataclasses import dataclass


def address(path):
    if not 1 <= len(path) <= 4 or any(type(c) is not int or not 1 <= c <= 255 for c in path):
        raise ValueError('noncanonical path')
    return int.from_bytes(bytes([len(path), *path]) + bytes(7-len(path)), 'little')


@dataclass(frozen=True)
class Source:
    path: tuple
    endpoint: int
    application: int
    incarnation: int


@dataclass(frozen=True)
class Port:
    path: tuple
    trusted: bool = False


@dataclass(frozen=True)
class Route:
    path: tuple
    incarnation: int = 1
    service: int = -1  # registered ancestor without a service binding


@dataclass(frozen=True)
class Topology:
    ports: tuple
    sources: tuple
    routes: tuple
    budgets: tuple  # admission-through-retirement bounds, cycles, per service

    def validate(self):
        if not 1 <= len(self.ports) <= 4 or not 1 <= len(self.sources) <= 4:
            raise ValueError('one through four ports/sources')
        if not 1 <= len(self.routes) <= 32 or not 1 <= len(self.budgets) <= 4:
            raise ValueError('bounded route/service table')
        paths = [r.path for r in self.routes]
        if len(set(paths)) != len(paths):
            raise ValueError('duplicate route')
        for r in self.routes:
            address(r.path)
            if any(r.path[:d] not in paths for d in range(1, len(r.path))):
                raise ValueError('missing parent')
            if not 1 <= r.incarnation < 2**32 or not -1 <= r.service < len(self.budgets):
                raise ValueError('route incarnation/service')
        if sorted(r.service for r in self.routes if r.service >= 0) != list(range(len(self.budgets))):
            raise ValueError('each private service lane has exactly one endpoint')
        if any(type(b) is not int or not 1 <= b < 2**63 for b in self.budgets):
            raise ValueError('finite nonwrapping cycle budget')
        if len({s.path for s in self.sources}) != len(self.sources):
            raise ValueError('duplicate source')
        principal_incarnations = {}
        for s in self.sources:
            address(s.path)
            if s.application in principal_incarnations and principal_incarnations[s.application] != s.incarnation:
                raise ValueError('multiple live incarnations of one application')
            principal_incarnations[s.application] = s.incarnation
            if any(not 1 <= v < 2**32 for v in (s.endpoint, s.application, s.incarnation)):
                raise ValueError('source identity')
            if not any(r.path == s.path and r.incarnation == s.endpoint for r in self.routes):
                raise ValueError('unregistered source')
        for p in self.ports:
            address(p.path)
            if not any(s.path == p.path for s in self.sources):
                raise ValueError('unregistered physical ingress')
        return self

    def permits(self, port, source):
        p, s = self.ports[port], self.sources[source]
        return s.path == p.path or (p.trusted and s.path[:len(p.path)] == p.path)
