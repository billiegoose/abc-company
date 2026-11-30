"""Versioned geometry storage and admission limits for rounded composition."""
from dataclasses import dataclass


@dataclass(frozen=True)
class CurveLayout:
    profile_span: int
    delta_bits: int
    max_left_step: int
    pending_capacity: int

    @property
    def pair_words(self):
        return 2*self.profile_span

    @property
    def words(self):
        return 16*self.pair_words


RDC1_CURVES = CurveLayout(32, 2, 3, 8)
RDC2_CURVES = CurveLayout(128, 4, 8, 12)
