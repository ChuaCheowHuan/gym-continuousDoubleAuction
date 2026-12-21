# Stage 1c supplier protocol

> Reading copy. The [frozen registration](../../../runs/archive/research/Stage%201c%20supplier/Protocol.md) is retained with the run inputs and its original digest.

Frozen before simulation. Inherit the [signal protocol](../Stage%201c%20signal/Protocol.md) including both contracts, unchanged customers, filter, 40/80 bps, no random orders, idle control and all joint gates including signal nonnegativity. Require at least seven of eight passing blocks separately in each split and filtered quality. Idle is diagnostic. No training, sealed panel, selection or retuning.

Use fresh paired seeds per plan, 64 markets per block and 512 steps. Both suppliers use the same rule. A keeps the step reference. B subtracts 0.4 ticks per signed lot held at submission (maximum eight ticks). C moves halfway toward the most recent public trade when the previous step traded, limited to eight ticks. D adds both offsets. Round each to nearest even. Keep half-width 16, size five and bound 20. For interventions clamp the center just enough to keep both quotes passive against live opposite depth. No private observations or future data enter quotes.

Report end-step two-sided coverage by third, individual coverage and bound occupancy, customer service, signed execution distance from step reference before fees, five-step net markouts per passive lot including fill step, marked wealth and surplus and independent exit stresses at 16 and 32. Check for withdrawal even if the volume gate passes. Summarize paired block changes and descriptive standard errors including D minus B minus C plus A.
