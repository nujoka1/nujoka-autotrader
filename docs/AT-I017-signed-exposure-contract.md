# Signed exposure migration contract

The existing Exposure and FlatObservation schemas cannot represent an overclose.
Do not reinterpret existing persisted unsigned quantities without versioning.

Define signed net units relative to the original intent as cumulative entry fills
minus cumulative opposite-side fills. Account-direction net units equal that
quantity multiplied by intent.side. A negative relative quantity represents
reverse exposure. Zero net units is not proof of flatness.

Any overclose, unexpected fill, or contradictory execution fact must latch halt
and require reconciliation. Protection must be invalidated when exposure reverses.
A close instruction is not authorized merely by a nonzero signed balance.

Before migration, audit all open_units consumers, persisted state encoders,
replay checkpoints, reconciliation observations, and tests. Introduce a versioned
schema or explicitly reject old incompatible journals. Do not silently replay
historical events under changed semantics.

Acceptance fixtures: long and short overclose, partial reversal, subsequent entry
fill offsetting reversal, duplicate/conflicting events, restart parity, signed
external mismatch, pending orders with zero net units, and incomplete observation.
No automatic rearm. No actual broker authorization. Aggregate net units cannot
establish gross flatness on hedging accounts; account mode and complete position
inventory are separate prerequisites.
