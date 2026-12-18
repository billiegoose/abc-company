"""Canonical sparse test topology, intentionally not a deployable machine."""
from anana_i.topology import Topology, Port, Source, Route

TOPOLOGY = Topology(
    ports=(Port((3,)), Port((4,), trusted=True)),
    sources=(Source((3,), 1, 10, 1), Source((4,), 1, 20, 1),
             Source((4, 255), 7, 30, 2)),
    routes=(Route((2,), 3, 0), Route((3,)), Route((4,)), Route((4, 255), 7),
            Route((5,)), Route((5, 255)), Route((5, 255, 254)),
            Route((5, 255, 254, 253), 9, 1)),
    budgets=(1024, 1024)).validate()
