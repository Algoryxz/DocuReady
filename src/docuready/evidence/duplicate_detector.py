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
from typing import Any, Callable, Dict, List, Optional, Tuple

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
from docuready.ingest.extractor import MAX_PDF_PAGES
from docuready.ingest.pdf_backend.base import MAX_RENDER_PIXELS

MAX_DUPLICATE_DOCS = 25
MAX_TOTAL_PAGE_HASHES = 250
MAX_DUPLICATE_MATCHES = 500
_HASH_CHUNK_SIZE = 65536


def _is_explicit_file_path(file_path: Optional[str]) -> bool:
    """Return True only for explicit paths (not bare basenames that could resolve in CWD)."""
    if not file_path:
        return False
    if not (os.path.isabs(file_path) or os.path.dirname(file_path)):
        return False
    return os.path.isfile(file_path)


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
    doc_uid_a: Optional[str] = None
    doc_uid_b: Optional[str] = None
    stable_id_a: Optional[str] = None
    stable_id_b: Optional[str] = None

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
    doc_uids: Dict[int, str] = field(default_factory=dict, repr=False)
    skipped_unavailable_files: int = 0

    @property
    def duplicate_count(self) -> int:
        return sum(1 for m in self.matches if m.is_duplicate)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "duplicate_count": self.duplicate_count,
            "template_distinction_count": sum(1 for m in self.matches if not m.is_duplicate),
            "skipped_unavailable_files": self.skipped_unavailable_files,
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
    cancel_check: Optional[Callable[[], bool]] = None,
) -> DuplicateReport:
    """Run 5-stage privacy-preserving duplicate detection across packet documents."""
    key = hmac_key if hmac_key is not None else os.urandom(32)
    report = DuplicateReport()
    if not docs:
        return report

    bounded_docs = list(docs[:MAX_DUPLICATE_DOCS])
    uid_for_obj: Dict[int, str] = {}
    label_for_uid: Dict[str, str] = {}
    doc_by_uid: Dict[str, ExtractedDocument] = {}
    stable_id_for_uid: Dict[str, str] = {}
    for idx, doc in enumerate(bounded_docs):
        uid = f"doc-{idx:03d}"
        uid_for_obj[id(doc)] = uid
        label_for_uid[uid] = doc.doc_type.value if hasattr(doc.doc_type, "value") else str(doc.doc_type)
        doc_by_uid[uid] = doc
    report.doc_uids = dict(uid_for_obj)

    def _check_cancel() -> None:
        if cancel_check is not None and cancel_check():
            from docuready.pipeline import AuditCancelledError

            raise AuditCancelledError("Audit was cancelled by user.")

    # Stage 1: Exact binary fingerprinting (streaming ephemeral HMAC + stable upload identity)
    by_bin_token: Dict[str, List[ExtractedDocument]] = {}
    seen_stable_bases: Dict[str, int] = {}
    for doc in bounded_docs:
        _check_cancel()
        uid = uid_for_obj[id(doc)]
        doc_label = label_for_uid[uid]
        file_name = os.path.basename(doc.file_path) if doc.file_path else doc_label
        content_digest = ""
        if _is_explicit_file_path(doc.file_path):
            try:
                mac = hmac.new(key, b"", hashlib.sha256)
                sha = hashlib.sha256()
                with open(doc.file_path, "rb") as fh:
                    while True:
                        _check_cancel()
                        chunk = fh.read(_HASH_CHUNK_SIZE)
                        if not chunk:
                            break
                        mac.update(chunk)
                        sha.update(chunk)
                tok = mac.hexdigest()[:16]
                content_digest = sha.hexdigest()[:16]
                report.binary_tokens[file_name] = tok
                by_bin_token.setdefault(tok, []).append(doc)
            except OSError:
                report.skipped_unavailable_files += 1
        elif doc.file_path:
            report.skipped_unavailable_files += 1
        if not content_digest:
            norm_text = re.sub(r"\s+", " ", (doc.raw_text or "").strip().lower())[:4000]
            content_digest = hashlib.sha256(
                f"{doc.status}|{doc.page_count}|{norm_text}".encode("utf-8")
            ).hexdigest()[:16]
        base_stable = hashlib.sha256(
            f"{doc_label}|{file_name}|{content_digest}".encode("utf-8")
        ).hexdigest()[:16]
        occ = seen_stable_bases.get(base_stable, 0) + 1
        seen_stable_bases[base_stable] = occ
        stable_id_for_uid[uid] = f"up-{base_stable}" if occ == 1 else f"up-{base_stable}-{occ}"

    seen_pairs: set[Tuple[str, str]] = set()
    for tok, group in by_bin_token.items():
        _check_cancel()
        if len(group) > 1:
            for i in range(len(group)):
                _check_cancel()
                for j in range(i + 1, len(group)):
                    if len(report.matches) >= MAX_DUPLICATE_MATCHES:
                        break
                    d1, d2 = group[i], group[j]
                    u1, u2 = uid_for_obj[id(d1)], uid_for_obj[id(d2)]
                    pair = (min(u1, u2), max(u1, u2))
                    seen_pairs.add(pair)
                    report.matches.append(
                        DuplicateMatch(
                            kind="EXACT_BINARY",
                            doc_a=label_for_uid[u1],
                            doc_b=label_for_uid[u2],
                            doc_uid_a=u1,
                            doc_uid_b=u2,
                            stable_id_a=stable_id_for_uid[u1],
                            stable_id_b=stable_id_for_uid[u2],
                            similarity=1.0,
                            is_duplicate=True,
                            basis="Identical binary content within the current packet.",
                        )
                    )

    # Stage 2 & 3: Page-level text tokens & visual dHash via PDFPageBackend
    page_text_index: Dict[str, List[Tuple[str, str, int]]] = {}
    page_dhashes: List[Tuple[str, str, int, int, List[int]]] = []

    for doc in bounded_docs:
        _check_cancel()
        uid = uid_for_obj[id(doc)]
        doc_label = label_for_uid[uid]
        file_name = os.path.basename(doc.file_path) if doc.file_path else doc_label
        if doc.status != "VALID" or (doc.page_count and doc.page_count > MAX_PDF_PAGES):
            continue
        if not _is_explicit_file_path(doc.file_path):
            continue
        try:
            from docuready.ingest.pdf_backend import get_pdf_backend

            with get_pdf_backend(doc.file_path) as pdf_doc:
                if len(pdf_doc) == 0 or len(pdf_doc) > MAX_PDF_PAGES:
                    continue
                tokens_for_doc: List[str] = []
                for p_idx in range(len(pdf_doc)):
                    _check_cancel()
                    page = pdf_doc[p_idx]
                    p_no = p_idx + 1
                    txt = re.sub(r"\s+", " ", (page.get_text() or "").strip().lower())
                    if len(txt) >= 20:
                        ptok = _ephemeral_hmac(key, txt.encode("utf-8"))
                        tokens_for_doc.append(ptok)
                        page_text_index.setdefault(ptok, []).append((uid, doc_label, p_no))
                    if enable_visual and len(page_dhashes) < MAX_TOTAL_PAGE_HASHES:
                        img = None
                        try:
                            img = page.render_to_image(dpi=36, max_pixels=MAX_RENDER_PIXELS)
                            if img.width * img.height > MAX_RENDER_PIXELS:
                                img.thumbnail((2000, 2000), Image.Resampling.LANCZOS)
                            base_h = _dhash_64(img)
                            rots = _dhash_all_rotations(img)
                            page_dhashes.append((uid, doc_label, p_no, base_h, rots))
                        except Exception:
                            pass
                        finally:
                            if img is not None:
                                img.close()
                if tokens_for_doc:
                    report.page_tokens[file_name] = tokens_for_doc
        except Exception as exc:
            if type(exc).__name__ == "AuditCancelledError":
                raise
            pass

    # Detect page-level text duplicates (cross-doc or intra-doc repeated pages)
    for ptok, occs in page_text_index.items():
        _check_cancel()
        if len(occs) > 1:
            for i in range(len(occs)):
                _check_cancel()
                for j in range(i + 1, len(occs)):
                    if len(report.matches) >= MAX_DUPLICATE_MATCHES:
                        break
                    (ua, da, pa), (ub, db, pb) = occs[i], occs[j]
                    if ua == ub and pa == pb:
                        continue
                    report.matches.append(
                        DuplicateMatch(
                            kind="PAGE_TEXT",
                            doc_a=da,
                            doc_b=db,
                            doc_uid_a=ua,
                            doc_uid_b=ub,
                            stable_id_a=stable_id_for_uid.get(ua),
                            stable_id_b=stable_id_for_uid.get(ub),
                            page_a=pa,
                            page_b=pb,
                            similarity=1.0,
                            is_duplicate=True,
                            basis=f"Identical normalized page text on {da} p.{pa} and {db} p.{pb}.",
                        )
                    )

    # Detect visual similarity across rotations (excluding already-matched page text pairs)
    if enable_visual and len(page_dhashes) > 1:
        text_matched = {
            (m.doc_uid_a or m.doc_a, m.page_a, m.doc_uid_b or m.doc_b, m.page_b)
            for m in report.matches
            if m.kind == "PAGE_TEXT"
        }
        for i in range(len(page_dhashes)):
            _check_cancel()
            ua, da, pa, ha, _ = page_dhashes[i]
            for j in range(i + 1, len(page_dhashes)):
                if len(report.matches) >= MAX_DUPLICATE_MATCHES:
                    break
                ub, db, pb, _, rots_b = page_dhashes[j]
                if ua == ub and pa == pb:
                    continue
                if (ua, pa, ub, pb) in text_matched or (ub, pb, ua, pa) in text_matched:
                    continue
                min_dist = min(_hamming_distance(ha, hb) for hb in rots_b)
                if min_dist <= 6:
                    doc_obj_a = doc_by_uid.get(ua)
                    doc_obj_b = doc_by_uid.get(ub)
                    if doc_obj_a and doc_obj_b:
                        if _anchors_differ(_anchor_values(doc_obj_a), _anchor_values(doc_obj_b)):
                            continue
                        ta = re.sub(r"\s+", " ", (doc_obj_a.raw_text or "").strip().lower())
                        tb = re.sub(r"\s+", " ", (doc_obj_b.raw_text or "").strip().lower())
                        if ua != ub and len(ta) >= 30 and len(tb) >= 30:
                            if difflib.SequenceMatcher(None, ta[:2000], tb[:2000]).ratio() < 0.75:
                                continue
                    sim = 1.0 - (min_dist / 64.0)
                    report.matches.append(
                        DuplicateMatch(
                            kind="VISUAL_SIMILAR",
                            doc_a=da,
                            doc_b=db,
                            doc_uid_a=ua,
                            doc_uid_b=ub,
                            stable_id_a=stable_id_for_uid.get(ua),
                            stable_id_b=stable_id_for_uid.get(ub),
                            page_a=pa,
                            page_b=pb,
                            similarity=sim,
                            is_duplicate=True,
                            basis=f"Visually similar page scan (dHash Hamming distance {min_dist}/64) between {da} p.{pa} and {db} p.{pb}.",
                        )
                    )

    # Stage 4: Template vs duplicate distinction on high-text-similarity document pairs
    for i in range(len(bounded_docs)):
        _check_cancel()
        for j in range(i + 1, len(bounded_docs)):
            if len(report.matches) >= MAX_DUPLICATE_MATCHES:
                break
            d1, d2 = bounded_docs[i], bounded_docs[j]
            u1, u2 = uid_for_obj[id(d1)], uid_for_obj[id(d2)]
            if (min(u1, u2), max(u1, u2)) in seen_pairs:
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
                            doc_a=label_for_uid[u1],
                            doc_b=label_for_uid[u2],
                            doc_uid_a=u1,
                            doc_uid_b=u2,
                            stable_id_a=stable_id_for_uid.get(u1),
                            stable_id_b=stable_id_for_uid.get(u2),
                            similarity=ratio,
                            is_duplicate=False,
                            basis="High structural similarity but distinct entity anchor fields; treated as shared government template.",
                        )
                    )
                else:
                    report.matches.append(
                        DuplicateMatch(
                            kind="PAGE_TEXT",
                            doc_a=label_for_uid[u1],
                            doc_b=label_for_uid[u2],
                            doc_uid_a=u1,
                            doc_uid_b=u2,
                            stable_id_a=stable_id_for_uid.get(u1),
                            stable_id_b=stable_id_for_uid.get(u2),
                            similarity=ratio,
                            is_duplicate=True,
                            basis=f"High text similarity ({ratio:.2%}) without distinct entity anchors.",
                        )
                    )

    return report


def _stable_duplicate_rule_id(m: DuplicateMatch) -> str:
    """Derive a deterministic, PII-free rule_id from the stable packet-scoped upload identity."""
    ua = m.stable_id_a or m.doc_uid_a or m.doc_a
    ub = m.stable_id_b or m.doc_uid_b or m.doc_b
    left = (ua, m.page_a if m.page_a is not None else 0)
    right = (ub, m.page_b if m.page_b is not None else 0)
    if right < left:
        left, right = right, left
    raw_key = f"{m.kind}|{left[0]}:{left[1]}|{right[0]}:{right[1]}"
    digest = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:8].upper()
    return f"RULE-DUP-{digest}"


def build_duplicate_findings(report: DuplicateReport) -> List[Finding]:
    """Convert duplicate matches into reviewable REVIEW findings (never automated fraud verdicts)."""
    dups = [m for m in report.matches if m.is_duplicate]
    if not dups:
        return []

    findings: List[Finding] = []
    seen_keys: set[str] = set()
    for m in dups:
        rule_id = _stable_duplicate_rule_id(m)
        if rule_id in seen_keys:
            continue
        seen_keys.add(rule_id)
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
            rule_id=rule_id,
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
