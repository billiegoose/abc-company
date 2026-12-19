from anana_i.topology import Topology, Port, Source, Route
TOPOLOGY = Topology(ports=(Port((4,), True), Port((3,))),
    sources=(Source((4,),1,1,1), Source((3,),1,10,1), Source((4,1),1,20,1)),
    routes=(Route((2,),1,0), Route((5,),1,1), Route((6,),1,2), Route((4,)), Route((3,)), Route((4,1))),
    budgets=(160000000000,4096,4096)).validate()
