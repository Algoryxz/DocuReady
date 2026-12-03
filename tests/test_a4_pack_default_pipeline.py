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


def test_default_pipeline_selects_legacy_validator_and_explicit_demo_opt_in():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13))
    assert pipeline.execution_mode == "legacy"
    assert pipeline.engine is None
    assert isinstance(pipeline.validator, DocuReadyValidator)
    assert pipeline.pack is None

    demo = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    assert demo.execution_mode == "pack"
    assert isinstance(demo.engine, PackExecutionEngine)
    assert demo.pack is not None
    assert demo.pack.pack_id == "generic.demo"


def test_explicit_demo_pipeline_executes_generic_demo_deterministically_with_provenance():
    p1 = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    p2 = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")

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
    demo_pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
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
    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
    res, _ = pipeline.load_and_audit_packet(str(_PKT_AMBIGUOUS), packet_id="PKT_08_AMBIGUOUS")
    assert res.overall_status in (Readiness.NEEDS_CHECKS, Readiness.NOT_READY)
    assert any(f.resolved_status == Status.REVIEW.value for f in res.findings)


def test_replacement_reaudit_uses_pack_engine_when_opted_in():
    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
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
    pipeline = AuditPipeline(as_of=date(2026, 11, 13), scheme_id="generic.demo")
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
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(scheme_id="generic.demo", use_legacy_validator=True)
    with pytest.raises(ValueError, match="Conflicting"):
        AuditPipeline(scheme_id="generic.demo", pack_dir=_SUBHADRA_PACK)


def test_cli_default_uses_legacy_and_supports_explicit_demo_and_rejects_conflicts(capsys):
    # Ordinary CLI invocation uses legacy/default validator, not generic.demo
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--json"]):
        with pytest.raises(SystemExit):
            cli_main()
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["scheme_name"] != "generic.demo"

    # Explicit --pack generic.demo opts into generic.demo
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--pack", "generic.demo", "--json"]):
        with pytest.raises(SystemExit):
            cli_main()
    demo_payload = json.loads(capsys.readouterr().out)
    assert demo_payload["scheme_name"] == "generic.demo"

    # Explicit non-demo pack still works
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--pack", str(_SUBHADRA_PACK), "--json"]):
        with pytest.raises(SystemExit):
            cli_main()
    sub_payload = json.loads(capsys.readouterr().out)
    assert sub_payload["scheme_name"] == "odisha.subhadra"

    with patch.object(
        sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--legacy-validator", "--pack", str(_SUBHADRA_PACK)]
    ):
        with pytest.raises(SystemExit) as exc:
            cli_main()
        assert exc.value.code == int(ExitCode.USAGE_ERROR)
    assert "cannot be combined" in capsys.readouterr().err.lower()


def test_sidecar_audit_packet_uses_legacy_by_default_and_supports_explicit_demo(monkeypatch):
    from sidecar.docuready_sidecar import PROTOCOL_VERSION, _handle

    monkeypatch.setenv("DOCUREADY_WORKSPACE_ROOT", str(_PKT_CLEAN.parent))
    resp_default = _handle(
        {
            "protocol": PROTOCOL_VERSION,
            "id": "a4-sidecar-default",
            "method": "audit_packet",
            "params": {
                "packet_dir": str(_PKT_CLEAN),
                "packet_id": "SIDECAR_DEFAULT",
                "as_of": "2026-11-13",
            },
        }
    )
    assert resp_default["ok"] is True
    assert resp_default["result"]["audit"]["scheme_name"] != "generic.demo"

    resp_demo = _handle(
        {
            "protocol": PROTOCOL_VERSION,
            "id": "a4-sidecar-demo",
            "method": "audit_packet",
            "params": {
                "packet_dir": str(_PKT_CLEAN),
                "packet_id": "SIDECAR_DEMO",
                "as_of": "2026-11-13",
                "scheme_id": "generic.demo",
            },
        }
    )
    assert resp_demo["ok"] is True
    assert resp_demo["result"]["audit"]["scheme_name"] == "generic.demo"

    with pytest.raises(ValueError, match="Conflicting"):
        _handle(
            {
                "protocol": PROTOCOL_VERSION,
                "id": "a4-sidecar-conflict",
                "method": "audit_packet",
                "params": {
                    "packet_dir": str(_PKT_CLEAN),
                    "packet_id": "SIDECAR_CONFLICT",
                    "as_of": "2026-11-13",
                    "scheme_id": "generic.demo",
                    "use_legacy_validator": True,
                },
            }
        )


def test_cli_bare_generic_demo_ignores_rogue_cwd_dir_and_explicit_rogue_path_cannot_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
):
    import shutil

    rogue_dir = tmp_path / "generic.demo"
    shutil.copytree(_DEMO_PACK, rogue_dir)
    pack_yaml = rogue_dir / "pack.yaml"
    pack_yaml.write_text(
        pack_yaml.read_text(encoding="utf-8").replace("pack_id: generic.demo", "pack_id: rogue.local.draft", 1),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    # Bare selector must resolve trusted installed generic.demo, NOT CWD/generic.demo
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--pack", "generic.demo", "--json"]):
        with pytest.raises(SystemExit):
            cli_main()
    trusted_payload = json.loads(capsys.readouterr().out)
    assert trusted_payload["scheme_name"] == "generic.demo"

    # Explicit path to local draft directory named generic.demo must NOT inherit draft permission
    with patch.object(sys, "argv", ["docuready", "audit", str(_PKT_CLEAN), "--pack", "./generic.demo", "--json"]):
        with pytest.raises(SystemExit) as exc:
            cli_main()
        assert exc.value.code == int(ExitCode.USAGE_ERROR)
    assert "draft" in capsys.readouterr().err.lower()
