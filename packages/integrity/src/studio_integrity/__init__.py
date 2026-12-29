"""Dev Studio OS — integrity: audit chain, seals, tamper detection."""

from studio_integrity.audit import (
    ChainHead,
    Ledger,
    Verification,
    anchor_payload,
    verify_against_anchor,
    verify_chain_of_record,
    write_anchor,
)
from studio_integrity.seal import (
    SealError,
    SealResult,
    TamperReport,
    compute_seal,
    verify_seal,
    verify_seal_detailed,
)
from studio_integrity.gate_runner import (
    GateCheck,
    GateResult,
    GateRunnerError,
    run_gate,
)
from studio_integrity.tamper_detector import (
    Finding as TamperFinding,
    TamperScanResult,
    TamperDetectorError,
    scan_file,
    scan_diff,
    scan_directory,
)
    Finding as TamperFinding,
    TamperScanResult,
    TamperDetectorError,
    scan_file,
    scan_diff,
    scan_directory,
)

__version__ = "0.0.1"

__all__ = [
    "ChainHead",
    "Ledger",
    "Verification",
    "anchor_payload",
    "verify_against_anchor",
    "verify_chain_of_record",
    "write_anchor",
    "SealError",
    "SealResult",
    "TamperReport",
    "compute_seal",
    "verify_seal",
    "verify_seal_detailed",
    "TamperFinding",
    "TamperScanResult",
    "TamperDetectorError",
    "scan_file",
    "scan_diff",
    "scan_directory",
]
