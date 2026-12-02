"""Privacy-first 5-stage duplicate file and page detector (B4).

Uses an ephemeral per-audit 256-bit HMAC key so document/page fingerprints
match within a single packet audit without enabling cross-packet correlation.
Produces reviewable evidence (never automated fraud verdicts).
"""

from __future__ import annotations

import difflib
import hashlib
import hmac
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from docuready.domain.enums import MatchGrade, Raw, ReasonCode, Status
from docuready.domain.models import (
    DocumentType,
    EvidenceProvenance,
    ExtractedDocument,
    Finding,
    FindingStatus,
    Severity,
)


def _ephemeral_hmac(key: bytes, payload: bytes) -> str:
    """Compute a packet-scoped truncated HMAC-SHA256 token."""
    return hmac.new(key, payload, hashlib.sha256).hexdigest()[:16]


def _dhash_64(img: Image.Image) -> int:
    """Compute a 64-bit difference hash (dHash) on a PIL Image."""
    gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def _hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _dhash_all_rotations(img: Image.Image) -> List[int]:
    return [
        _dhash_64(img),
        _dhash_64(img.rotate(90, expand=True)),
        _dhash_64(img.rotate(180, expand=True)),
        _dhash_64(img.rotate(270, expand=True)),
    ]


@dataclass
class DuplicateMatch:
    kind: str  # EXACT_BINARY | PAGE_TEXT | VISUAL_SIMILAR | SHARED_TEMPLATE
    doc_a: str
    doc_b: str
    page_a: Optional[int] = None
    page_b: Optional[int] = None
    similarity: float = 1.0
    is_duplicate: bool = True
    basis: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "doc_a": self.doc_a,
            "doc_b": self.doc_b,
            "page_a": self.page_a,
            "page_b": self.page_b,
            "similarity": round(self.similarity, 3),
            "is_duplicate": self.is_duplicate,
            "basis": self.basis,
        }


@dataclass
class DuplicateReport:
    matches: List[DuplicateMatch] = field(default_factory=list)
    binary_tokens: Dict[str, str] = field(default_factory=dict)
    page_tokens: Dict[str, List[str]] = field(default_factory=dict)

    @property
    def duplicate_count(self) -> int:
        return sum(1 for m in self.matches if m.is_duplicate)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "duplicate_count": self.duplicate_count,
            "template_distinction_count": sum(1 for m in self.matches if not m.is_duplicate),
            "matches": [m.to_dict() for m in self.matches],
        }


def _anchor_values(doc: ExtractedDocument) -> Dict[str, str]:
    """Extract normalized anchor values for template-vs-duplicate distinction."""
    anchors: Dict[str, str] = {}
    for key in ("applicant_name", "father_name", "dob", "certificate_no", "account_no"):
        f = doc.fields.get(key)
        if f and (f.normalized_value or f.raw_value):
            anchors[key] = str(f.normalized_value or f.raw_value).strip().upper()
    return anchors


def _anchors_differ(a: Dict[str, str], b: Dict[str, str]) -> bool:
    """Return True if shared anchor fields clearly belong to different individuals/records."""
    shared = set(a.keys()) & set(b.keys())
    if not shared:
        return False
    diffs = sum(1 for k in shared if a[k] != b[k])
    return diffs >= 1 and ("certificate_no" in shared and a["certificate_no"] != b["certificate_no"] or diffs >= 2)


def analyze_packet_duplicates(
    docs: List[ExtractedDocument],
    hmac_key: Optional[bytes] = None,
    enable_visual: bool = True,
) -> DuplicateReport:
    """Run 5-stage privacy-preserving duplicate detection across packet documents."""
    key = hmac_key if hmac_key is not None else os.urandom(32)
    report = DuplicateReport()
    if len(docs) < 2 and not docs:
        return report

    # Stage 1: Exact binary fingerprinting (ephemeral HMAC)
    by_bin_token: Dict[str, List[ExtractedDocument]] = {}
    for doc in docs:
        doc_label = doc.doc_type.value if hasattr(doc.doc_type, "value") else str(doc.doc_type)
        file_name = os.path.basename(doc.file_path) if doc.file_path else doc_label
        if doc.file_path and os.path.isfile(doc.file_path):
            try:
                with open(doc.file_path, "rb") as fh:
                    tok = _ephemeral_hmac(key, fh.read())
                report.binary_tokens[file_name] = tok
                by_bin_token.setdefault(tok, []).append(doc)
            except OSError:
                pass

    seen_pairs: set[Tuple[str, str]] = set()
    for tok, group in by_bin_token.items():
        if len(group) > 1:
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    d1, d2 = group[i], group[j]
                    n1 = os.path.basename(d1.file_path) or d1.doc_type.value
                    n2 = os.path.basename(d2.file_path) or d2.doc_type.value
                    pair = tuple(sorted((n1, n2)))
                    seen_pairs.add(pair)
                    report.matches.append(
                        DuplicateMatch(
                            kind="EXACT_BINARY",
                            doc_a=d1.doc_type.value,
                            doc_b=d2.doc_type.value,
                            similarity=1.0,
                            is_duplicate=True,
                            basis="Identical binary content within the current packet.",
                        )
                    )

    # Stage 2 & 3: Page-level text tokens & visual dHash via PDFPageBackend
    page_text_index: Dict[str, List[Tuple[str, int]]] = {}
    page_dhashes: List[Tuple[str, int, int, List[int]]] = []  # (doc_type, page_no, base_hash, rot_hashes)

    for doc in docs:
        doc_label = doc.doc_type.value if hasattr(doc.doc_type, "value") else str(doc.doc_type)
        file_name = os.path.basename(doc.file_path) if doc.file_path else doc_label
        if not doc.file_path or not os.path.isfile(doc.file_path):
            continue
        try:
            from docuready.ingest.pdf_backend import get_pdf_backend
            with get_pdf_backend(doc.file_path) as pdf_doc:
                tokens_for_doc: List[str] = []
                for p_idx in range(len(pdf_doc)):
                    page = pdf_doc[p_idx]
                    p_no = p_idx + 1
                    txt = re.sub(r"\s+", " ", (page.get_text() or "").strip().lower())
                    if len(txt) >= 20:
                        ptok = _ephemeral_hmac(key, txt.encode("utf-8"))
                        tokens_for_doc.append(ptok)
                        page_text_index.setdefault(ptok, []).append((doc_label, p_no))
                    if enable_visual:
                        try:
                            img = page.render_to_image(dpi=36)
                            base_h = _dhash_64(img)
                            rots = _dhash_all_rotations(img)
                            page_dhashes.append((doc_label, p_no, base_h, rots))
                            img.close()
                        except Exception:
                            pass
                if tokens_for_doc:
                    report.page_tokens[file_name] = tokens_for_doc
        except Exception:
            pass

    # Detect page-level text duplicates (cross-doc or intra-doc repeated pages)
    for ptok, occs in page_text_index.items():
        if len(occs) > 1:
            for i in range(len(occs)):
                for j in range(i + 1, len(occs)):
                    (da, pa), (db, pb) = occs[i], occs[j]
                    if da == db and pa == pb:
                        continue
                    report.matches.append(
                        DuplicateMatch(
                            kind="PAGE_TEXT",
                            doc_a=da,
                            doc_b=db,
                            page_a=pa,
                            page_b=pb,
                            similarity=1.0,
                            is_duplicate=True,
                            basis=f"Identical normalized page text on {da} p.{pa} and {db} p.{pb}.",
                        )
                    )

    # Detect visual similarity across rotations (excluding already-matched page text pairs)
    doc_by_label = {
        (d.doc_type.value if hasattr(d.doc_type, "value") else str(d.doc_type)): d
        for d in docs
    }
    if enable_visual and len(page_dhashes) > 1:
        text_matched = {(m.doc_a, m.page_a, m.doc_b, m.page_b) for m in report.matches if m.kind == "PAGE_TEXT"}
        for i in range(len(page_dhashes)):
            da, pa, ha, _ = page_dhashes[i]
            for j in range(i + 1, len(page_dhashes)):
                db, pb, _, rots_b = page_dhashes[j]
                if da == db and pa == pb:
                    continue
                if (da, pa, db, pb) in text_matched or (db, pb, da, pa) in text_matched:
                    continue
                min_dist = min(_hamming_distance(ha, hb) for hb in rots_b)
                if min_dist <= 6:
                    doc_obj_a = doc_by_label.get(da)
                    doc_obj_b = doc_by_label.get(db)
                    if doc_obj_a and doc_obj_b:
                        if _anchors_differ(_anchor_values(doc_obj_a), _anchor_values(doc_obj_b)):
                            continue
                        ta = re.sub(r"\s+", " ", (doc_obj_a.raw_text or "").strip().lower())
                        tb = re.sub(r"\s+", " ", (doc_obj_b.raw_text or "").strip().lower())
                        if da != db and len(ta) >= 30 and len(tb) >= 30:
                            if difflib.SequenceMatcher(None, ta[:2000], tb[:2000]).ratio() < 0.75:
                                continue
                    sim = 1.0 - (min_dist / 64.0)
                    report.matches.append(
                        DuplicateMatch(
                            kind="VISUAL_SIMILAR",
                            doc_a=da,
                            doc_b=db,
                            page_a=pa,
                            page_b=pb,
                            similarity=sim,
                            is_duplicate=True,
                            basis=f"Visually similar page scan (dHash Hamming distance {min_dist}/64) between {da} p.{pa} and {db} p.{pb}.",
                        )
                    )

    # Stage 4: Template vs duplicate distinction on high-text-similarity document pairs
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            d1, d2 = docs[i], docs[j]
            n1 = os.path.basename(d1.file_path) or d1.doc_type.value
            n2 = os.path.basename(d2.file_path) or d2.doc_type.value
            if tuple(sorted((n1, n2))) in seen_pairs:
                continue
            t1 = re.sub(r"\s+", " ", (d1.raw_text or "").strip().lower())
            t2 = re.sub(r"\s+", " ", (d2.raw_text or "").strip().lower())
            if len(t1) < 40 or len(t2) < 40:
                continue
            ratio = difflib.SequenceMatcher(None, t1[:4000], t2[:4000]).ratio()
            if ratio >= 0.90:
                a1, a2 = _anchor_values(d1), _anchor_values(d2)
                if _anchors_differ(a1, a2):
                    report.matches.append(
                        DuplicateMatch(
                            kind="SHARED_TEMPLATE",
                            doc_a=d1.doc_type.value,
                            doc_b=d2.doc_type.value,
                            similarity=ratio,
                            is_duplicate=False,
                            basis="High structural similarity but distinct entity anchor fields; treated as shared government template.",
                        )
                    )
                else:
                    report.matches.append(
                        DuplicateMatch(
                            kind="PAGE_TEXT",
                            doc_a=d1.doc_type.value,
                            doc_b=d2.doc_type.value,
                            similarity=ratio,
                            is_duplicate=True,
                            basis=f"High text similarity ({ratio:.2%}) without distinct entity anchors.",
                        )
                    )

    return report


def build_duplicate_findings(report: DuplicateReport) -> List[Finding]:
    """Convert duplicate matches into reviewable REVIEW findings (never automated fraud verdicts)."""
    dups = [m for m in report.matches if m.is_duplicate]
    if not dups:
        return []

    findings: List[Finding] = []
    seen_keys: set[Tuple[str, str, str]] = set()
    for idx, m in enumerate(dups, start=1):
        key = (m.kind, min(m.doc_a, m.doc_b), max(m.doc_a, m.doc_b))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        docs_inv = sorted({m.doc_a, m.doc_b})
        ev = [
            EvidenceProvenance(
                document_type=m.doc_a,
                file_name="",
                page_number=m.page_a,
                raw_snippet=m.basis,
                extracted_field="duplicate_check",
                extraction_method="LOCAL_OCR",
            )
        ]
        f = Finding(
            rule_id=f"RULE-DUP-{idx:02d}",
            rule_name="Duplicate Document or Page Indicator",
            status=FindingStatus.REVIEW,
            severity=Severity.REVIEW,
            penalty=0,
            field="DUPLICATE_EVIDENCE",
            documents_involved=docs_inv,
            message=f"Potential duplicate evidence ({m.kind}): {m.basis} Human review required.",
            evidence=ev,
            remediation="Verify whether the uploaded file or page is an accidental duplicate scan before relying on corroboration.",
            statutory_reference="DocuReady Evidence Independence Safeguard",
            match_grade=MatchGrade.AMBIGUOUS,
        )
        f.set_resolution(Raw.INDETERMINATE, Status.REVIEW, ReasonCode.EVIDENCE_UNCERTAIN.value, MatchGrade.AMBIGUOUS)
        findings.append(f)
    return findings
