from services.forensics_service import acquire_forensic_evidence


def test_missing_source_creates_zero_coverage_simulated_manifest():
    result = acquire_forensic_evidence(
        case_id="CASE-DEMO",
        device_dict={"device_id": "DEV-MOCK"},
        acquisition_scope="targeted_sample",
        coverage_pct=98,
        acquired_by="demo-analyst",
    )

    assert result["tool_name"] == "asvrf-simulated-manifest"
    assert result["hash_verified"] is False
    assert result["coverage_pct"] == 0
    assert result["source_path"].startswith("evidence://manifest-only/")
    assert "no source media was opened or read" in result["limitations"]


def test_readable_source_is_still_inspected(tmp_path):
    source = tmp_path / "sample.img"
    source.write_bytes(b"%PDF-1.7\n")

    result = acquire_forensic_evidence(
        case_id="CASE-REAL-SOURCE",
        device_dict={"device_id": "DEV-MOCK"},
        source_path=str(source),
        acquisition_scope="targeted_sample",
        coverage_pct=72,
        acquired_by="analyst",
    )

    assert result["tool_name"] == "asvrf-forensic-inspector"
    assert result["hash_verified"] is True
    assert result["coverage_pct"] == 72
    assert "PDF_HEADER" in result["signature_hits_json"]
