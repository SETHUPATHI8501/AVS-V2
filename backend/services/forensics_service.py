import hashlib
import json
import math
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

SIGNATURES = {
    b"%PDF": "PDF_HEADER",
    b"PK\x03\x04": "ZIP_OOXML_ARCHIVE",
    b"\xff\xd8\xff": "JPEG_IMAGE",
    b"\x89PNG\r\n\x1a\n": "PNG_IMAGE",
    b"SQLite format 3": "SQLITE_DB_HEADER",
}


def _shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    total = len(data)
    ent = 0.0
    for c in counts.values():
        p = c / total
        ent -= p * math.log2(p)
    return round(ent, 4)


def analyze_image(image_path: str) -> dict[str, object]:
    """Read-only forensic image inspection computing SHA-256, entropy, nonzero ratio, and signature hits."""
    path = Path(image_path)
    if not path.exists() or not path.is_file():
        return {
            "image_path": str(path),
            "exists": False,
            "size_bytes": 0,
            "sha256_hash": hashlib.sha256(str(path).encode("utf-8")).hexdigest(),
            "artifacts": [],
            "residual_nonzero_ratio": 0.0,
            "unallocated_entropy": 0.0,
            "metadata_remnants_found": False,
        }

    data = path.read_bytes()
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()
    nonzero = sum(1 for b in data if b != 0)
    nonzero_ratio = round(nonzero / size, 4) if size > 0 else 0.0
    entropy = _shannon_entropy(data)

    hits: List[str] = []
    for sig, label in SIGNATURES.items():
        if sig in data:
            hits.append(label)

    # Check printable ASCII sequences (>= 8 chars) as metadata remnants
    ascii_run = 0
    max_ascii_run = 0
    for b in data[:65536]:
        if 32 <= b <= 126:
            ascii_run += 1
            if ascii_run > max_ascii_run:
                max_ascii_run = ascii_run
        else:
            ascii_run = 0
    metadata_remnants = len(hits) > 0 or max_ascii_run >= 12

    return {
        "image_path": str(path),
        "exists": True,
        "size_bytes": size,
        "sha256_hash": sha256,
        "artifacts": hits,
        "residual_nonzero_ratio": nonzero_ratio,
        "unallocated_entropy": entropy,
        "metadata_remnants_found": metadata_remnants,
    }


def acquire_forensic_evidence(
    case_id: str,
    device_dict: Dict[str, Any],
    source_path: str | None = None,
    acquisition_scope: str = "physical",
    coverage_pct: float = 98.0,
    expected_sha256: str | None = None,
    force_hash_mismatch: bool = False,
    omit_provenance: bool = False,
    recovered_artifact_count: int | None = None,
    residual_nonzero_ratio: float | None = None,
    signature_hits: List[str] | None = None,
    metadata_remnants_found: bool | None = None,
    unallocated_entropy: float | None = None,
    acquired_by: str = "forensic-analyst",
) -> Dict[str, Any]:
    """
    Acquires and hashes forensic observations under documented scope and tool limitations.
    If source_path exists on disk, inspects it directly; otherwise constructs a traceable
    evidence manifest from the documented acquisition parameters.
    """
    evidence_id = f"EVID-{uuid.uuid4().hex[:10].upper()}"
    target_src = source_path or f"evidence://manifest-only/{case_id}/{device_dict['device_id']}/{acquisition_scope}"
    source_is_readable = bool(source_path and Path(source_path).is_file())

    if source_is_readable:
        scan = analyze_image(source_path)
        sha_actual = str(scan["sha256_hash"])
        hits = list(scan["artifacts"]) if signature_hits is None else signature_hits
        rec_count = len(hits) if recovered_artifact_count is None else recovered_artifact_count
        nz_ratio = float(scan["residual_nonzero_ratio"]) if residual_nonzero_ratio is None else residual_nonzero_ratio
        entropy = float(scan["unallocated_entropy"]) if unallocated_entropy is None else unallocated_entropy
        remnants = bool(scan["metadata_remnants_found"]) if metadata_remnants_found is None else metadata_remnants_found
    else:
        hits = signature_hits if signature_hits is not None else []
        rec_count = int(recovered_artifact_count) if recovered_artifact_count is not None else len(hits)
        nz_ratio = float(residual_nonzero_ratio) if residual_nonzero_ratio is not None else (0.005 if rec_count == 0 else 0.35)
        entropy = float(unallocated_entropy) if unallocated_entropy is not None else (0.12 if rec_count == 0 else 5.4)
        remnants = bool(metadata_remnants_found) if metadata_remnants_found is not None else (rec_count > 0)
        manifest_seed = json.dumps(
            {
                "evidence_id": evidence_id,
                "case_id": case_id,
                "device_id": device_dict["device_id"],
                "scope": acquisition_scope,
                "rec": rec_count,
                "hits": hits,
                "nz": nz_ratio,
                "entropy": entropy,
            },
            sort_keys=True,
        )
        sha_actual = hashlib.sha256(manifest_seed.encode("utf-8")).hexdigest()

    if not source_is_readable:
        exp_hash = expected_sha256
        hash_verified = False
    elif force_hash_mismatch:
        exp_hash = "0" * 64
        hash_verified = False
    elif expected_sha256:
        exp_hash = expected_sha256
        hash_verified = sha_actual.lower() == expected_sha256.strip().lower()
    else:
        exp_hash = sha_actual
        hash_verified = True

    provenance_complete = not omit_provenance
    tool_name = "" if omit_provenance else (
        "asvrf-forensic-inspector" if source_is_readable else "asvrf-simulated-manifest"
    )
    tool_version = "" if omit_provenance else "1.0.0"

    recorded_coverage = round(float(coverage_pct), 2) if source_is_readable else 0.0
    if source_is_readable:
        limitations = (
            f"Acquisition scope='{acquisition_scope}' covering {recorded_coverage:.1f}% of addressable target. "
            "Absence of recovered signatures does not prove universal physical irrecoverability outside examined scope."
        )
    else:
        limitations = (
            "Simulated evidence manifest only: no source media was opened or read. Coverage is 0%, and the "
            "SHA-256 value covers generated manifest metadata, not media bytes."
        )

    return {
        "evidence_id": evidence_id,
        "case_id": case_id,
        "device_id": device_dict["device_id"],
        "source_path": target_src,
        "acquisition_scope": acquisition_scope,
        "tool_name": tool_name or "UNSPECIFIED",
        "tool_version": tool_version or "UNSPECIFIED",
        "sha256_hash": sha_actual,
        "expected_sha256": exp_hash,
        "hash_verified": hash_verified,
        "coverage_pct": recorded_coverage,
        "recovered_artifact_count": rec_count,
        "residual_nonzero_ratio": round(float(nz_ratio), 4),
        "signature_hits_json": json.dumps(hits),
        "metadata_remnants_found": remnants,
        "unallocated_entropy": round(float(entropy), 3),
        "provenance_complete": provenance_complete,
        "limitations": limitations,
        "acquired_by": acquired_by,
    }
