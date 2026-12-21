"""Synthetic diagnostic receipt; never grants historical research admission."""
import hashlib
import json
import re
from dataclasses import dataclass
from .data_qualification import qualify_synthetic_month
from .warehouse_parity import audit_month
from .development_boundary import development_month


@dataclass(frozen=True)
class QualificationReceipt:
    payload: bytes
    sha256: str

    @property
    def research_accepted(self):
        return False

    @property
    def trading_authorized(self):
        return False


def issue(raw, reference, calendar, parquet, derived, first, last, *, revision):
    """Run both actual audits, not caller-supplied diagnostic dictionaries.

    Revision is a declared identifier, not an authenticated Git attestation.
    Repeated scans detect ordinary mutation, not adversarial path races.
    """
    development_month(first, last)
    if type(revision) is not str or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("full declared revision required")
    source = qualify_synthetic_month(raw, reference, calendar, first, last)
    parity = audit_month(raw, parquet, derived, first, last)
    if (source["status"] != "synthetic_consistent" or source["issues"]
            or parity["raw_parquet_row_parity"] is not True
            or parity["candle_row_parity"] is not True
            or source["ticks"] != parity["ticks"]
            or any(source["fingerprints"][key] != parity["fingerprints"][key]
                   for key in ("raw_manifest", "raw_csv"))):
        raise ValueError("qualification evidence inconsistent or quarantined")
    if source != qualify_synthetic_month(raw, reference, calendar, first, last):
        raise ValueError("source evidence changed")
    if parity != audit_month(raw, parquet, derived, first, last):
        raise ValueError("parity evidence changed")
    payload = json.dumps({
        "protocol": "synthetic_qualification_receipt_v1",
        "declared_revision": revision, "symbol": "EURUSD",
        "timestamp_precision": "milliseconds", "source": source, "parity": parity,
        "synthetic_only": True, "research_accepted": False,
        "trading_authorized": False,
    }, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return QualificationReceipt(payload, hashlib.sha256(payload).hexdigest())


def verify(receipt, raw, reference, calendar, parquet, derived, first, last, *, revision):
    """Recompute all evidence; no trust in a supplied receipt or digest alone."""
    development_month(first, last)
    if (type(receipt) is not QualificationReceipt or type(receipt.payload) is not bytes
            or len(receipt.payload) > 8 * 1024 * 1024
            or type(receipt.sha256) is not str
            or hashlib.sha256(receipt.payload).hexdigest() != receipt.sha256):
        raise ValueError("invalid qualification receipt")
    expected = issue(raw, reference, calendar, parquet, derived, first, last,
                     revision=revision)
    if receipt != expected:
        raise ValueError("qualification receipt replay mismatch")
    return expected
