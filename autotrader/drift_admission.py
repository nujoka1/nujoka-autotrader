"""Statistical qualification boundary: v1 calibration has no eligible candidate.

Fixture references are not qualified monitoring references. No caller-supplied
receipt, threshold or claimed evaluation result can override this decision.
"""
from dataclasses import dataclass

CALIBRATION_MANIFEST_SHA256 = "cc01196c825ab460831705bae30f137150643ef338b6ae034a706110e0462c46"
CALIBRATION_RUN_ID = 50445510775

@dataclass(frozen=True)
class DriftAdmission:
    @property
    def qualified(self):
        return False

    @property
    def trading_authorized(self):
        return False

    @property
    def reason(self):
        return "inconclusive_no_candidate"

def assess_admission():
    return DriftAdmission()

def require_qualified_reference(reference):
    """Reject all operational reference admission until a new protocol qualifies."""
    raise ValueError(assess_admission().reason)
