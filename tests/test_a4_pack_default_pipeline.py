"""Regression tests for Work Package A4: PackExecutionEngine as production default."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch
import pytest

from docuready.domain.enums import ExitCode, Readiness, Status
from docuready.domain.models import DocumentType
from docuready.interfaces.cli import main as cli_main
from docuready.pipeline import AuditPipeline
from docuready.rules.engine import PackExecutionEngine
from docuready.rules.loader import PackLoadError, load_pack
from docuready.rules.validator import DocuReadyValidator, SchemeConfig

_REPO_ROOT = Path(__file__).resolve().parents[1]
_PKT_CLEAN = _REPO_ROOT / "synthetic_data" / "pkt_01_clean"
_PKT_DOB_CONFLICT = _REPO_ROOT / "synthetic_data" / "pkt_03_dob_conflict"
_PKT_MISSING = _REPO_ROOT / "synthetic_data" / "pkt_05_missing_certificate"
_PKT_AMBIGUOUS = _REPO_ROOT / "synthetic_data" / "pkt_08_ambiguous_evidence"
_SUBHADRA_PACK = _REPO_ROOT / "packs" / "odisha.subhadra"
_DEMO_PACK = _REPO_ROOT / "packs" / "generic.demo"


def test_default_pipeline_selects_pack_execution_engine():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    assert pipeline.execution_mode == "pack"
    assert isinstance(pipeline.engine, PackExecutionEngine)
    assert isinstance(pipeline.validator, PackExecutionEngine)
    assert pipeline.pack is not None
    assert pipeline.pack.pack_id == "generic.demo"


def test_default_pipeline_executes_generic_demo_deterministically_with_provenance():
    p1 = AuditPipeline(as_of=date(2026, 11, 13))
    p2 = AuditPipeline(as_of=date(2026, 11, 13))

    res1, docs1 = p1.load_and_audit_packet(str(_PKT_CLEAN), packet_id="PKT_01_CLEAN")
    res2, docs2 = p2.load_and_audit_packet(str(_PKT_CLEAN), packet_id="PKT_01_CLEAN")

    assert res1.scheme_name == "generic.demo"
    assert res1.readiness_score == res2.readiness_score
    assert res1.overall_status == res2.overall_status
    assert len(res1.findings) == len(res2.findings)
    assert [f.rule_id for f in res1.findings] == [f.rule_id for f in res2.findings]
    assert len(docs1) == 6
    assert any(len(f.evidence) > 0 for f in res1.findings)


def test_required_and_optional_document_handling():
    # generic.demo requires mandatory certificates -> missing income_cert produces MISSING
    demo_pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    res_missing, _ = demo_pipeline.load_and_audit_packet(str(_PKT_MISSING), packet_id="PKT_05_MISSING")
    assert res_missing.overall_status == Readiness.NOT_READY
    assert any(
        f.rule_id == "RULE-DOC-01" and f.resolved_status == Status.MISSING.value
        for f in res_missing.findings
    )

    # odisha.subhadra marks slots optional (required: false), including ration_card
    sub_pipeline = AuditPipeline(as_of=date(2024, 10, 1), pack_dir=_SUBHADRA_PACK)
    assert sub_pipeline.pack.pack_id == "odisha.subhadra"
    assert sub_pipeline.pack.doc_slots["ration_card"].required is False
    res_sub, _ = sub_pipeline.load_and_audit_packet(str(_PKT_MISSING), packet_id="PKT_SUB_OPT")
    assert res_sub.scheme_name == "odisha.subhadra"


def test_insufficient_evidence_produces_review_outcome():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    res, _ = pipeline.load_and_audit_packet(str(_PKT_AMBIGUOUS), packet_id="PKT_08_AMBIGUOUS")
    assert res.overall_status in (Readiness.NEEDS_CHECKS, Readiness.NOT_READY)
    assert any(f.resolved_status == Status.REVIEW.value for f in res.findings)


def test_replacement_reaudit_uses_pack_engine_by_default():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    initial_res, initial_docs = pipeline.load_and_audit_packet(
        str(_PKT_DOB_CONFLICT), packet_id="PKT_03_DOB_CONFLICT"
    )
    assert initial_res.scheme_name == "generic.demo"
    assert initial_res.overall_status == Readiness.NOT_READY

    new_res, _ = pipeline.replace_document_and_reaudit(
        initial_docs,
        str(_PKT_CLEAN / "marksheet.pdf"),
        DocumentType.MARKSHEET,
        packet_id="PKT_03_REMEDIATED",
    )
    assert new_res.scheme_name == "generic.demo"
    assert not any(f.rule_id == "RULE-DOB-01" and f.resolved_status == Status.FAIL.value for f in new_res.findings)


def test_unsupported_or_invalid_pack_fails_explicitly_without_legacy_fallback(tmp_path: Path):
    with pytest.raises(PackLoadError):
        AuditPipeline(pack_dir=tmp_path / "does_not_exist")

    # Draft pack without allow_draft=True must fail closed
    with pytest.raises((PackLoadError, ValueError), match="draft"):
        AuditPipeline(pack_dir=_DEMO_PACK, allow_draft=False)


def test_engine_exception_never_falls_back_to_legacy_validator():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    with patch.object(pipeline.engine, "validate_packet", side_effect=RuntimeError("boom")):
        with patch("docuready.rules.validator.DocuReadyValidator.validate_packet") as mock_legacy:
            with pytest.raises(RuntimeError, match="boom"):
                pipeline.load_and_audit_packet(str(_PKT_CLEAN), packet_id="PKT_ERR")
            mock_legacy.assert_not_called()


def test_explicit_legacy_mode_and_conflict_rejection():
    legacy = AuditPipeline(as_of=date(2026, 11, 13), use_legacy_validator=True)
    assert legacy.execution_mode == "legacy"
    assert legacy.engine is None
    assert isinstance(legacy.validator, DocuReadyValidator)

    pack, _ = load_pack(_SUBHADRA_PACK)
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(pack=pack, use_legacy_validator=True)
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(pack_dir=_SUBHADRA_PACK, use_legacy_validator=True)
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(pack=pack, pack_dir=_SUBHADRA_PACK)
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(scheme_config=SchemeConfig(), pack=pack)


def test_cli_default_uses_pack_engine_and_rejects_conflicting_flags(capsys):
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--json"]):
        with pytest.raises(SystemExit):
            cli_main()
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["scheme_name"] == "generic.demo"

    with patch.object(
        sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--legacy-validator", "--pack", str(_SUBHADRA_PACK)]
    ):
        with pytest.raises(SystemExit) as exc:
            cli_main()
        assert exc.value.code == int(ExitCode.USAGE_ERROR)
    assert "cannot be combined" in capsys.readouterr().err.lower()


def test_sidecar_audit_packet_uses_pack_engine_by_default(monkeypatch):
    from sidecar.docuready_sidecar import PROTOCOL_VERSION, _handle

    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(_PKT_CLEAN.parent))
    resp = _handle(
        {
            "protocol": PROTOCOL_VERSION,
            "id": "a4-sidecar-default",
            "method": "audit_packet",
            "params": {
                "packet_dir": str(_PKT_CLEAN),
                "packet_id": "SIDECAR_A4",
                "as_of": "2026-11-13",
            },
        }
    )
    assert resp["ok"] is True
    assert resp["result"]["audit"]["scheme_name"] == "generic.demo"
