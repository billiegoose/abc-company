"""Candidate source-level composition service bound.

These expressions are conservative progress-accounting candidates, NOT
production admission certificates. The accompanying progress lemmas must
be established before a loader may use them to authorize real-time work.
No coefficients are fitted to measured execution times.
"""
from dataclasses import dataclass

WIDTH = 1920
MAX_ENDPOINTS = 512
FIXED_ALLOWANCE = 64


@dataclass(frozen=True)
class CompositionWork:
    endpoints: int
    commands: int
    text_commands: int
    unicode_tokens: int
    packet_bound: int

    def __post_init__(self):
        n,c,s,g,p = (self.endpoints,self.commands,self.text_commands,
                     self.unicode_tokens,self.packet_bound)
        if any(type(v) is not int for v in (n,c,s,g,p)):
            raise ValueError('composition work requires integer counts')
        if not (0 <= n <= MAX_ENDPOINTS and 1 <= c <= n+1
                and 0 <= s <= c and s <= g <= 4095*s
                and (WIDTH+7)//8 <= p <= WIDTH and p >= c):
            raise ValueError('inconsistent composition work counts')

    @property
    def progress_accounting_candidate(self):
        # Endpoint-to-command progress, three command-pointer events,
        # six clocks of glyph service/retirement per Unicode token,
        # per-request fill/drain, and packet retirement.
        return (FIXED_ALLOWANCE + self.endpoints + 3*(self.commands+1)
                + 6*self.unicode_tokens + 40*self.text_commands
                + self.packet_bound)

    @property
    def solid_only_candidate(self):
        if self.text_commands:
            raise ValueError('solid-only bound excludes TEXT')
        return 40+self.endpoints+self.commands+1+self.packet_bound

    @property
    def candidate_clocks(self):
        if self.text_commands == 0:
            return self.solid_only_candidate
        return self.progress_accounting_candidate


def from_inventory(row):
    return CompositionWork(*(row[k] for k in (
        'endpoints','commands','text_commands','unicode_tokens','packet_bound')))
