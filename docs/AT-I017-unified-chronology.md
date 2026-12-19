# Unified chronology recovery contract

Status: design requirements, not implemented acceptance.

Use one append-only operation sequence in the existing SQLite transaction for receipt-bound execution and reconciliation attempts, including duplicates and conflicts. Record operation type, canonical payload, availability timestamp, outcome and execution checkpoint. Enforce admission time and nondecreasing availability at insertion. Equal timestamps are ordered by the operation sequence.

Recovery must replay the operation stream from the admitted intent, reconstruct accepted events, net and gross observations, rejection outcomes and the final exposure. Compare all derived projections with stored records. Preserve the halt and reject inconsistent evidence. Include reconciliation rejection timestamps in the watermark. Standalone synthetic fixtures remain explicitly separate.

Test interleaved execution and reconciliation, equal timestamps, rejected reconciliation followed by earlier event, deleted or modified operation records, partial transaction failure, restart and exact retry semantics. A local sequence cannot detect coordinated rewriting or suffix deletion without independent checkpoint custody. Do not claim authenticated chronology or live readiness. No migration of existing fixture databases or broker operations authorized.
