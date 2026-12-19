# Cross-store evidence binding

Status: proposed offline acceptance contract, not implemented.

Bind monitoring and supervisor evidence to the admitted receipt digest, intent identity, frozen monitoring configuration digest and execution operation checkpoint. A valid independent store is insufficient to prove association.

Use a durable pending-operation record before changing a second store. Record the canonical request digest and prior checkpoint, then append the second-store event, verify its recovered state and commit the resulting checkpoint association. Never report completion before the association is durable. An interrupted operation must remain unresolved and halted until exact replay or explicit reconciliation verifies both stores. Do not silently initialize missing stores or discard pending records.

Validate account identity and observation provenance separately; synthetic identifiers do not establish broker authenticity. Reject configuration substitution, unrelated stores, stale checkpoints, missing evidence, conflicting retries and ambiguous completion. Test interruption at each publication boundary, cross-store substitution and restart. No automatic rearm or flattening. No claim of distributed atomicity or authenticated provenance. Independent checkpoint custody remains required.
