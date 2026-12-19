"""Two physical requesters; source 3 can attest a provisioned subordinate only."""
from anana_i.topology import Topology, Port, Source, Route

TOPOLOGY = Topology(
    ports=(Port((3,), trusted=True), Port((4,))),
    sources=(Source((3,), 1, 1, 1), Source((3, 1), 1, 20, 1),
             Source((4,), 1, 10, 1)),
    routes=(Route((2,), 1, 0), Route((5,), 1, 1), Route((6,), 1, 2),
            Route((3,)), Route((3, 1)), Route((4,))),
    budgets=(4096, 4096, 4096)).validate()
