"""
Deterministic Field Normalizers and Canonicalization Routines for DocuReady MVP
"""

import re
import unicodedata
from datetime import datetime, date
from typing import Tuple, Optional, Any, Dict, List

from docuready.domain.enums import MatchGrade

# ----------------- VERHOEFF CHECKSUM (ISO/IEC 7064) -----------------
from docuready.ingest.identifier_validation import VERHOEFF_D, VERHOEFF_P

D_TABLE = VERHOEFF_D
P_TABLE = VERHOEFF_P

def validate_verhoeff(num_str: str) -> bool:
    """Validates 12-digit number against Verhoeff checksum algorithm."""
    if not num_str or not str(num_str).strip().isdigit() or len(str(num_str).strip()) != 12:
        return False
    c = 0
    inv = str(num_str).strip()[::-1]
    for i, ch in enumerate(inv):
        c = D_TABLE[c][P_TABLE[i % 8][int(ch)]]
    return c == 0

def generate_verhoeff_12(prefix_11: str) -> str:
    """Appends the correct check digit to an 11-digit prefix to form a valid 12-digit number."""
    prefix = str(prefix_11)[:11]
    for d in range(10):
        cand = f"{prefix}{d}"
        if validate_verhoeff(cand):
            return cand
    return f"{prefix}0"


# ----------------- INDIC NUMERAL TRANSLITERATION -----------------
_INDIC_DIGIT_TRANS = str.maketrans(
    "०१२३४५६७८९"  # Devanagari digits U+0966-U+096F
    "୦୧୨୩୪୫୬୭୮୯",  # Odia digits U+0B66-U+0B6F
    "01234567890123456789",
)


def normalize_indic_numerals(s: Any) -> str:
    """Transliterate Devanagari and Odia digits to ASCII Latin digits 0-9."""
    if s is None:
        return ""
    return str(s).translate(_INDIC_DIGIT_TRANS)


# ----------------- NAME NORMALIZATION & COMPARISON -----------------
HONORIFICS_PATTERN = r'\b(MR|MS|MRS|SHRI|SMT|DR|MISS|MD|MOHD|SRI|SMTI)\b'
INDIC_HONORIFICS = {"श्री", "श्रीमती", "सुश्री", "डॉ", "ଶ୍ରୀ", "ଶ୍ରୀମତୀ"}


def _is_indic_char(ch: str) -> bool:
    """Returns True if ch belongs to a Unicode Indic script block (Devanagari, Odia, etc.)."""
    cp = ord(ch)
    return 0x0900 <= cp <= 0x0D7F


def _script_set(text: str) -> set[str]:
    """Identifies the coarse script families present in a normalized name string."""
    scripts: set[str] = set()
    for ch in text:
        if "A" <= ch <= "Z":
            scripts.add("LATIN")
        elif 0x0900 <= ord(ch) <= 0x097F:
            scripts.add("DEVANAGARI")
        elif 0x0B00 <= ord(ch) <= 0x0B7F:
            scripts.add("ODIA")
        elif _is_indic_char(ch):
            scripts.add("INDIC_OTHER")
    return scripts


def normalize_name(s: Optional[str]) -> str:
    """Normalizes a personal name while preserving Unicode Indic scripts, virama, nukta, and matras.

    - Latin characters are NFKD-stripped of diacritics and uppercased.
    - Indic script characters (Devanagari, Odia, etc.) are NFC-normalized and preserved intact.
    - Punctuation and separators collapse to single spaces.
    """
    if not s or not isinstance(s, str):
        return ""

    # First normalize to NFC so canonical Indic sequences (e.g. nukta/matra compositions) are intact.
    nfc = unicodedata.normalize("NFC", s)
    out_chars: List[str] = []
    for ch in nfc:
        if _is_indic_char(ch):
            # Preserve Indic letters, matras, virama (\u094D/\u0B4D), nukta (\u093C/\u0B3C), anusvara, etc.
            cat = unicodedata.category(ch)
            if cat.startswith(("L", "M")):
                out_chars.append(ch)
            else:
                out_chars.append(" ")
        elif ch.isspace():
            out_chars.append(" ")
        else:
            # Latin / other: NFKD-strip combining diacritics and keep ASCII A-Z
            decomposed = unicodedata.normalize("NFKD", ch)
            latin_base = "".join(c for c in decomposed if not unicodedata.combining(c)).upper()
            for lc in latin_base:
                if "A" <= lc <= "Z":
                    out_chars.append(lc)
                else:
                    out_chars.append(" ")

    cleaned = "".join(out_chars)
    # Strip Latin honorifics as standalone ASCII word boundaries
    cleaned = re.sub(HONORIFICS_PATTERN, " ", cleaned)
    tokens = [t for t in cleaned.split() if t and t not in INDIC_HONORIFICS]

    # Handle KUMAR / KUMARI when used as intermediate honorific/affix in multi-token names (> 2 tokens):
    # E.g. "Rajesh Kumar Patel" -> "RAJESH PATEL" (parity with legacy V0 golden baseline),
    # while preserving given name in "Kumar Gaurav" (2 tokens) and avoiding single-token name degradation.
    if len(tokens) > 2 and "KUMAR" in tokens:
        tokens = [t for t in tokens if t != "KUMAR"]
    if len(tokens) > 2 and "KUMARI" in tokens:
        tokens = [t for t in tokens if t != "KUMARI"]
    return " ".join(tokens)

def levenshtein_distance(s1: str, s2: str) -> int:
    """Calculates Levenshtein edit distance between two strings."""
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr = [i + 1]
        for j, c2 in enumerate(s2):
            ins = prev[j + 1] + 1
            delete = curr[j] + 1
            sub = prev[j] + (0 if c1 == c2 else 1)
            curr.append(min(ins, delete, sub))
        prev = curr
    return prev[-1]

def compare_names(n1: str, n2: str) -> Dict[str, Any]:
    """
    Compares two names deterministically according to ARCHITECTURE_V2 §4.2:
    - EXACT: identical after case/space/diacritics
    - COMPATIBLE: initial expansion, token reorder, middle-name subset, minor spelling/phonetic variant
    - CONFLICT: different surname or distinct given-name tokens (e.g. sibling rhyme pairs)
    - AMBIGUOUS: one side unreadable or single token
    """
    s1 = normalize_name(n1)
    s2 = normalize_name(n2)
    if not s1 or not s2:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "FAIL",
            "type": "EMPTY_FIELD",
            "similarity": 0.0,
            "notes": "One or both name fields are missing or blank"
        }
    if s1 == s2:
        return {
            "grade": MatchGrade.EXACT,
            "match_grade": MatchGrade.EXACT,
            "status": "PASS",
            "type": "EXACT_MATCH",
            "similarity": 1.0,
            "notes": "Exact character-for-character match"
        }

    scripts1 = _script_set(s1)
    scripts2 = _script_set(s2)
    if scripts1 and scripts2 and scripts1 != scripts2:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "CROSS_SCRIPT_TRANSLITERATION_REVIEW",
            "similarity": 0.0,
            "notes": f"Names use different scripts ({'+'.join(sorted(scripts1))} vs {'+'.join(sorted(scripts2))}); requires human review"
        }

    toks1 = s1.split()
    toks2 = s2.split()

    # One side single token check (e.g. 'Aarav' vs 'Aarav Sharma')
    if (len(toks1) == 1 or len(toks2) == 1) and not (len(toks1) == 1 and len(toks2) == 1):
        dist = levenshtein_distance(s1, s2)
        max_len = max(len(s1), len(s2))
        sim = 1.0 - (dist / max_len)
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "SINGLE_TOKEN_NAME",
            "similarity": round(sim, 3),
            "notes": f"One name is a single token ('{s1}' vs '{s2}'); cannot verify full identity"
        }

    t1 = set(toks1)
    t2 = set(toks2)
    jaccard = len(t1 & t2) / len(t1 | t2)
    if jaccard == 1.0:
        return {
            "grade": MatchGrade.COMPATIBLE,
            "match_grade": MatchGrade.COMPATIBLE,
            "status": "PASS",
            "type": "TOKEN_PERMUTATION",
            "similarity": 0.98,
            "notes": "Names contain the exact same tokens in differing order"
        }

    # Middle name variation check (e.g. 'SMRUTI NAYAK' vs 'SMRUTI RANJAN NAYAK')
    # If the tokens of the shorter name are a proper subset of the longer name,
    # and first (given) and last (family) names match exactly:
    if (t1 < t2 or t2 < t1) and len(toks1) > 1 and len(toks2) > 1:
        short_toks = toks1 if len(toks1) < len(toks2) else toks2
        long_toks = toks2 if len(toks1) < len(toks2) else toks1
        if short_toks[0] == long_toks[0] and short_toks[-1] == long_toks[-1]:
            return {
                "grade": MatchGrade.COMPATIBLE,
                "match_grade": MatchGrade.COMPATIBLE,
                "status": "REVIEW",
                "type": "MIDDLE_NAME_VARIATION",
                "similarity": 0.88,
                "notes": f"Name variation with omitted middle name ('{s1}' vs '{s2}')"
            }

    # Initials expansion check (e.g., 'S R NAYAK' vs 'SMRUTI RANJAN NAYAK', 'A. SHARMA' vs 'AARAV SHARMA')
    if len(toks1) == len(toks2) and len(toks1) > 1:
        initials_match = True
        has_initial = False
        for a, b in zip(toks1, toks2):
            if len(a) == 1 or len(b) == 1:
                has_initial = True
                if a[0] != b[0]:
                    initials_match = False
                    break
            elif a != b:
                initials_match = False
                break
        if initials_match and has_initial:
            return {
                "grade": MatchGrade.COMPATIBLE,
                "match_grade": MatchGrade.COMPATIBLE,
                "status": "REVIEW",
                "type": "INITIALS_EXPANSION",
                "similarity": 0.88,
                "notes": f"Name contains single-letter initials ('{s1}' vs '{s2}')"
            }

    dist = levenshtein_distance(s1, s2)
    max_len = max(len(s1), len(s2))
    sim = 1.0 - (dist / max_len)

    # Distinct given name / Sibling differentiator check
    # E.g. 'RAMESH NAYAK' vs 'SURESH NAYAK', 'ANITA DAS' vs 'SUNITA DAS'
    # When surnames match but first/given names have different starting letters,
    # they represent distinct individuals despite phonetic similarity or short edit distance.
    if len(toks1) > 1 and len(toks2) > 1:
        given1, given2 = toks1[0], toks2[0]
        sur1, sur2 = toks1[-1], toks2[-1]
        if sur1 == sur2 and given1 != given2 and given1[0] != given2[0]:
            return {
                "grade": MatchGrade.CONFLICT,
                "match_grade": MatchGrade.CONFLICT,
                "status": "FAIL",
                "type": "DISTINCT_GIVEN_NAMES",
                "similarity": round(sim, 3),
                "notes": f"Distinct given names with shared surname ('{s1}' vs '{s2}')"
            }

    if dist <= 2 and sim >= 0.82:
        return {
            "grade": MatchGrade.COMPATIBLE,
            "match_grade": MatchGrade.COMPATIBLE,
            "status": "REVIEW",
            "type": "MINOR_TYPO_TRANSLITERATION",
            "similarity": round(sim, 3),
            "notes": f"Minor transliteration or spelling distance ({dist} edits: '{s1}' vs '{s2}')"
        }
    elif sim >= 0.70:
        return {
            "grade": MatchGrade.COMPATIBLE,
            "match_grade": MatchGrade.COMPATIBLE,
            "status": "REVIEW",
            "type": "PARTIAL_SIMILARITY",
            "similarity": round(sim, 3),
            "notes": f"Partial phonetic/lexical variation ('{s1}' vs '{s2}')"
        }
    else:
        return {
            "grade": MatchGrade.CONFLICT,
            "match_grade": MatchGrade.CONFLICT,
            "status": "FAIL",
            "type": "CONTRADICTORY_NAME",
            "similarity": round(sim, 3),
            "notes": f"Applicant names conflict distinctly: '{n1}' vs '{n2}'"
        }


# ----------------- DATE NORMALIZATION & PARSING -----------------
DATE_FORMATS = [
    "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y",
    "%d.%m.%Y", "%Y.%m.%d", "%d.%m.%y",
    "%d/%m/%y", "%d-%m-%y",
    "%d-%b-%Y", "%d %b %Y", "%d %B %Y",
    "%d.%b.%Y", "%d-%B-%Y",
    "%Y/%m/%d"
]

def parse_and_normalize_date(date_str: Any) -> Tuple[Optional[date], str, bool]:
    """
    Parses arbitrary date representation.
    Returns: (parsed_date, parse_status, is_ambiguous)
    parse_status: 'VALID', 'INVALID_FORMAT', 'UNREADABLE', 'EMPTY'
    """
    if date_str is None:
        return None, "EMPTY", False
    if isinstance(date_str, (date, datetime)):
        dt = date_str if isinstance(date_str, date) else date_str.date()
        return dt, "VALID", False

    s = normalize_indic_numerals(date_str).strip()
    if not s:
        return None, "EMPTY", False
    if '?' in s or 'X' in s.upper():
        return None, "UNREADABLE", False

    # Clean surrounding punctuation
    s = s.strip(" .,;:-|()[]{}")
    # Normalize internal multi-spaces
    s = re.sub(r'\s+', ' ', s)

    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt).date()
            # Check ambiguity: day <= 12 and month <= 12
            parts = re.split(r'[/.\-\s]+', s)
            ambiguous = False
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                p1, p2 = int(parts[0]), int(parts[1])
                if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
                    ambiguous = True
            return dt, "VALID", ambiguous
        except ValueError:
            continue

    return None, "INVALID_FORMAT", False


def get_date_ambiguity_candidates(date_str: Any) -> List[date]:
    """
    Parses an ambiguous date string into its candidate interpretations (DD/MM vs MM/DD).
    Returns a list of unique valid date objects. If the date is unambiguous, malformed,
    or unreadable, returns the single parsed date or an empty list.

    Two-digit years are mapped to centuries using datetime.strptime(..., '%y') to ensure
    exact agreement with parse_and_normalize_date() (e.g. 68 -> 2068, 69 -> 1969, 70 -> 1970).
    """
    if date_str is None:
        return []
    if isinstance(date_str, (date, datetime)):
        dt = date_str if isinstance(date_str, date) else date_str.date()
        return [dt]

    s = normalize_indic_numerals(date_str).strip()
    if not s or '?' in s or 'X' in s.upper():
        return []

    parts = re.split(r'[/.\-\s]+', s)
    if len(parts) == 3:
        # Case A: P1/P2/P3 where P1 and P2 are day/month or month/day and P3 is year
        if parts[0].isdigit() and parts[1].isdigit() and parts[2].isdigit():
            p1, p2 = int(parts[0]), int(parts[1])
            year_str = parts[2]
            try:
                if len(year_str) == 2:
                    year = datetime.strptime(year_str, "%y").year
                elif len(year_str) == 4:
                    year = int(year_str)
                else:
                    return []
            except ValueError:
                return []

            if 1 <= p1 <= 12 and 1 <= p2 <= 12 and p1 != p2:
                candidates: List[date] = []
                try:
                    candidates.append(date(year, p2, p1))  # DD/MM/YYYY: p1=day, p2=month
                except ValueError:
                    pass
                try:
                    candidates.append(date(year, p1, p2))  # MM/DD/YYYY: p1=month, p2=day
                except ValueError:
                    pass
                if len(candidates) == 2:
                    return candidates

        # Case B: YY/P2/P3 only (4-digit YYYY-MM-DD is ISO 8601 and unambiguous)
        if parts[0].isdigit() and parts[1].isdigit() and parts[2].isdigit():
            p1, p2, p3 = int(parts[0]), int(parts[1]), int(parts[2])
            if len(parts[0]) == 2 and 1 <= p2 <= 12 and 1 <= p3 <= 12 and p2 != p3:
                try:
                    year = datetime.strptime(parts[0], "%y").year
                except ValueError:
                    return []

                candidates = []
                try:
                    candidates.append(date(year, p2, p3))
                except ValueError:
                    pass
                try:
                    candidates.append(date(year, p3, p2))
                except ValueError:
                    pass
                if len(candidates) == 2:
                    return candidates

    parsed, status, _ = parse_and_normalize_date(date_str)
    if parsed and status == "VALID":
        return [parsed]
    return []


# ----------------- INCOME NORMALIZATION -----------------
def normalize_income(val: Any) -> Optional[float]:
    """
    Parses currency or income expressions into float value in Indian Rupees (INR).
    Handles:
    - '₹ 1,80,000/-' -> 180000.0
    - '1.8 LPA' -> 180000.0
    - '2.5 Lakh' -> 250000.0
    - '180000' -> 180000.0
    - 'Rs. 1,80,000/- (Rupees One Lakh Eighty Thousand only)' -> 180000.0
    Does NOT erroneously multiply amounts already >= 1,000 by 100,000 when descriptive text mentions 'Lakh'.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)

    orig_str = normalize_indic_numerals(val).strip()
    if not orig_str:
        return None

    # Reject explicit non-INR foreign currencies conservatively (do not parse USD/EUR/GBP as INR)
    if re.search(r'(?:USD|\$|EUR|€|GBP|£)\b|\b(?:USD|EUR|GBP)\b', orig_str, re.IGNORECASE) or any(
        sym in orig_str for sym in ("$", "€", "£")
    ):
        return None

    # Step 1: Look for explicit Indian currency format with commas: e.g. 1,80,000 or 1,80,000/-
    comma_match = re.search(r'(?:RS\.?|INR|₹)?\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?)', orig_str, re.IGNORECASE)
    if comma_match:
        try:
            num_str = comma_match.group(1).replace(",", "")
            return round(float(num_str), 2)
        except ValueError:
            pass

    # Step 2: Look for abbreviated Crore / Cr multiplier
    cr_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:CRORE|CRORES|CR)\b', orig_str, re.IGNORECASE)
    if cr_match:
        try:
            num = float(cr_match.group(1))
            if num < 1000.0:
                return round(num * 10_000_000.0, 2)
            return round(num, 2)
        except ValueError:
            pass

    # Step 2b: Look for abbreviated LPA / Lakh / Lac multiplier with small number (< 1000)
    # E.g. "1.8 LPA", "2.5 Lakh", "3.0 Lacs"
    lpa_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:LPA|LAKH|LAC|LACS|LAKHS)\b', orig_str, re.IGNORECASE)
    if lpa_match:
        try:
            num = float(lpa_match.group(1))
            if num < 1000.0:
                return round(num * 100000.0, 2)
            else:
                return round(num, 2)
        except ValueError:
            pass

    # Step 2c: Look for Thousand / K multiplier
    k_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:THOUSAND|K)\b', orig_str, re.IGNORECASE)
    if k_match:
        try:
            num = float(k_match.group(1))
            if num < 10000.0:
                return round(num * 1000.0, 2)
            return round(num, 2)
        except ValueError:
            pass

    # Step 3: Generic numeric extraction
    s = orig_str.upper().replace(",", "").replace("/-", "").replace("RS.", "").replace("INR", "").replace("₹", "").strip()
    num_matches = re.findall(r'\b\d+(?:\.\d+)?\b', s)
    if num_matches:
        try:
            # If multiple numbers exist, check if one looks like a full annual income (>= 1000)
            for nm in num_matches:
                val_f = float(nm)
                if val_f >= 1000.0:
                    return round(val_f, 2)

            first_num = float(num_matches[0])
            # If only small number and "LPA" or "LAKH" appears anywhere in text:
            if ("LPA" in s or "LAKH" in s or "LAC" in s) and first_num < 1000.0:
                return round(first_num * 100000.0, 2)
            return round(first_num, 2)
        except ValueError:
            pass

    return None


# ----------------- IFSC CODE VALIDATION -----------------
def validate_ifsc_code(ifsc: Optional[str]) -> bool:
    """RBI standard format: 4 alphabetic characters, followed by 0, followed by 6 alphanumeric characters."""
    if not ifsc or not isinstance(ifsc, str):
        return False
    return bool(re.match(r'^[A-Z]{4}0[A-Z0-9]{6}$', normalize_indic_numerals(ifsc).strip().upper()))


# ----------------- CERTIFICATE NUMBER NORMALIZATION -----------------
def normalize_cert_number(cert_no: Optional[str]) -> str:
    """
    Normalizes certificate/registration number: strips whitespace, converts to uppercase.
    Performs OCR error correction for digit 0 confused with letter O in 4-digit year slots (e.g., 2O25 -> 2025)
    and in subsequent numeric sequence slots (e.g., /2025/1O4928 -> /2025/104928).
    """
    if not cert_no or not isinstance(cert_no, str):
        return ""
    cleaned = re.sub(r'[\s\-_]', '', normalize_indic_numerals(cert_no).strip().upper())
    # Correct letter 'O' in 4-digit year pattern (e.g. 2O24 -> 2024, 2O25 -> 2025)
    cleaned = re.sub(r'/(2)O(2\d)/', r'/\g<1>0\g<2>/', cleaned)
    cleaned = re.sub(r'^([A-Z]+/)2O(2\d/)', r'\g<1>20\2', cleaned)
    cleaned = re.sub(r'/(2)O(2\d)$', r'/\g<1>0\g<2>', cleaned)

    # Correct letter 'O' in numeric sequence after year slash (e.g. /2025/1O4928 -> /2025/104928)
    m = re.search(r'/(20\d{2})/([0-9O]+)$', cleaned)
    if m:
        seq = m.group(2).replace('O', '0')
        cleaned = cleaned[:m.start(2)] + seq

    return cleaned


# ----------------- V2 MATCH GRADE COMPARISON FUNCTIONS -----------------
def compare_dates(d1: Any, d2: Any) -> Dict[str, Any]:
    """
    Compares two date values according to ARCHITECTURE_V2 §4.2:
    - EXACT: same date unambiguously
    - AMBIGUOUS: ambiguous format (e.g. DD/MM vs MM/DD), partial or unreadable
    - CONFLICT: different dates
    """
    if d1 is None or d2 is None:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "MISSING_DATE",
            "notes": "One or both date fields are missing",
        }
    dt1, status1, amb1 = parse_and_normalize_date(d1)
    dt2, status2, amb2 = parse_and_normalize_date(d2)
    if status1 != "VALID" or status2 != "VALID" or dt1 is None or dt2 is None:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "UNPARSEABLE_DATE",
            "notes": f"One or both dates could not be parsed: '{d1}' ({status1}), '{d2}' ({status2})",
        }

    cand1 = get_date_ambiguity_candidates(d1) or [dt1]
    cand2 = get_date_ambiguity_candidates(d2) or [dt2]

    if amb1 or amb2 or len(cand1) > 1 or len(cand2) > 1:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "AMBIGUOUS_DATE",
            "candidates_1": [c.isoformat() for c in cand1],
            "candidates_2": [c.isoformat() for c in cand2],
            "notes": f"Ambiguous date format (e.g., DD/MM vs MM/DD): '{d1}' vs '{d2}'",
        }

    if dt1 == dt2:
        return {
            "grade": MatchGrade.EXACT,
            "match_grade": MatchGrade.EXACT,
            "status": "PASS",
            "type": "EXACT_MATCH",
            "notes": f"Dates match identically: {dt1.isoformat()}",
        }
    else:
        return {
            "grade": MatchGrade.CONFLICT,
            "match_grade": MatchGrade.CONFLICT,
            "status": "FAIL",
            "type": "DIFFERING_DATE",
            "notes": f"Dates conflict: {dt1.isoformat()} vs {dt2.isoformat()}",
        }


def compare_identifiers(
    id1: Any,
    id2: Any,
    is_aadhaar: bool = False,
    is_uncertain: bool = False,
) -> Dict[str, Any]:
    """
    Compares identifiers (Aadhaar, certificate numbers, account numbers) per §4.2:
    - EXACT: same digits / normalized alphanumeric characters
    - CONFLICT: different digits
    - AMBIGUOUS: Verhoeff checksum failure (extraction doubt, not identity conflict) or is_uncertain
    """
    if id1 is None or id2 is None:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "MISSING_IDENTIFIER",
            "notes": "One or both identifier fields are missing",
        }
    s1 = re.sub(r'[\s\-_/]', '', normalize_indic_numerals(id1).upper())
    s2 = re.sub(r'[\s\-_/]', '', normalize_indic_numerals(id2).upper())
    if not s1 or not s2:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "EMPTY_IDENTIFIER",
            "notes": "One or both identifier fields are blank",
        }
    if is_uncertain:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "EXTRACTION_UNCERTAIN",
            "notes": "Identifier extraction marked uncertain",
        }
    if is_aadhaar:
        v1 = validate_verhoeff(s1)
        v2 = validate_verhoeff(s2)
        if not v1 or not v2:
            return {
                "grade": MatchGrade.AMBIGUOUS,
                "match_grade": MatchGrade.AMBIGUOUS,
                "status": "REVIEW",
                "type": "CHECKSUM_FAILURE",
                "notes": f"Aadhaar Verhoeff checksum failure (id1_valid={v1}, id2_valid={v2}); treated as extraction doubt, not identity conflict",
            }
    if s1 == s2:
        return {
            "grade": MatchGrade.EXACT,
            "match_grade": MatchGrade.EXACT,
            "status": "PASS",
            "type": "EXACT_MATCH",
            "notes": f"Identifiers match identically: '{s1}'",
        }
    else:
        return {
            "grade": MatchGrade.CONFLICT,
            "match_grade": MatchGrade.CONFLICT,
            "status": "FAIL",
            "type": "DIFFERING_IDENTIFIER",
            "notes": f"Identifiers conflict: '{s1}' vs '{s2}'",
        }


def compare_amounts(
    val1: Any,
    val2: Any,
    tolerance: float = 0.0,
    is_uncertain: bool = False,
) -> Dict[str, Any]:
    """
    Compares currency or numeric amounts per §4.2:
    - EXACT: same value (within 1.0 INR / float precision)
    - COMPATIBLE: within declared tolerance (> 0)
    - CONFLICT: outside tolerance
    - AMBIGUOUS: unit/lakh-crore parse unclear or is_uncertain
    """
    if val1 is None or val2 is None:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "MISSING_AMOUNT",
            "notes": "One or both amount fields are missing",
        }
    if is_uncertain:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "EXTRACTION_UNCERTAIN",
            "notes": "Amount extraction marked uncertain",
        }
    a1 = normalize_income(val1)
    a2 = normalize_income(val2)
    if a1 is None or a2 is None:
        return {
            "grade": MatchGrade.AMBIGUOUS,
            "match_grade": MatchGrade.AMBIGUOUS,
            "status": "REVIEW",
            "type": "UNPARSEABLE_AMOUNT",
            "notes": f"Amount parsing unclear ('{val1}' vs '{val2}')",
        }
    diff = abs(a1 - a2)
    if diff <= 1.0:
        return {
            "grade": MatchGrade.EXACT,
            "match_grade": MatchGrade.EXACT,
            "status": "PASS",
            "type": "EXACT_MATCH",
            "difference": diff,
            "notes": f"Amounts match identically: {a1:.2f}",
        }
    elif tolerance > 0 and diff <= tolerance:
        return {
            "grade": MatchGrade.COMPATIBLE,
            "match_grade": MatchGrade.COMPATIBLE,
            "status": "REVIEW",
            "type": "WITHIN_TOLERANCE",
            "difference": diff,
            "tolerance": tolerance,
            "notes": f"Amount variation ({diff:.2f}) within declared tolerance ({tolerance:.2f})",
        }
    else:
        return {
            "grade": MatchGrade.CONFLICT,
            "match_grade": MatchGrade.CONFLICT,
            "status": "FAIL",
            "type": "OUTSIDE_TOLERANCE",
            "difference": diff,
            "tolerance": tolerance,
            "notes": f"Amounts conflict: {a1:.2f} vs {a2:.2f} (diff {diff:.2f} > tolerance {tolerance:.2f})",
        }


def compare_fields_traced(
    field_class: str,
    val_a: Any,
    val_b: Any,
    *,
    tolerance: float = 0.0,
    is_aadhaar: bool = False,
    is_uncertain: bool = False,
) -> Dict[str, Any]:
    """Traceable B1/B2 field comparison preserving raw + normalized values and all 6 MatchGrades.

    Distinguishes EXACT, COMPATIBLE, CONFLICT, AMBIGUOUS, MISSING, and INCOMPARABLE.
    """
    raw_a = None if val_a is None else str(val_a)
    raw_b = None if val_b is None else str(val_b)
    if val_a is None or val_b is None or not str(val_a).strip() or not str(val_b).strip():
        return {
            "grade": MatchGrade.MISSING,
            "status": "MISSING",
            "raw_a": raw_a,
            "raw_b": raw_b,
            "normalized_a": None,
            "normalized_b": None,
            "notes": "One or both field values are missing.",
        }

    fc = field_class.strip().lower()
    if fc in ("name", "applicant_name", "father_name"):
        res = compare_names(str(val_a), str(val_b))
        return {
            **res,
            "raw_a": raw_a,
            "raw_b": raw_b,
            "normalized_a": normalize_name(str(val_a)),
            "normalized_b": normalize_name(str(val_b)),
        }
    if fc in ("date", "dob", "issue_date"):
        d1, st1, _ = parse_and_normalize_date(val_a)
        d2, st2, _ = parse_and_normalize_date(val_b)
        res = compare_dates(val_a, val_b)
        return {
            **res,
            "raw_a": raw_a,
            "raw_b": raw_b,
            "normalized_a": d1.isoformat() if d1 else None,
            "normalized_b": d2.isoformat() if d2 else None,
            "parse_status_a": st1,
            "parse_status_b": st2,
        }
    if fc in ("amount", "income", "annual_income"):
        # Check for incompatible foreign currencies
        cur_pat = re.compile(r'(?:USD|\$|EUR|€|GBP|£)', re.IGNORECASE)
        has_fx_a = bool(cur_pat.search(raw_a or ""))
        has_fx_b = bool(cur_pat.search(raw_b or ""))
        if has_fx_a != has_fx_b or (has_fx_a and has_fx_b):
            return {
                "grade": MatchGrade.INCOMPARABLE,
                "status": "REVIEW",
                "raw_a": raw_a,
                "raw_b": raw_b,
                "normalized_a": normalize_income(val_a),
                "normalized_b": normalize_income(val_b),
                "notes": "Incompatible or non-INR currency unit detected; requires human review.",
            }
        res = compare_amounts(val_a, val_b, tolerance=tolerance, is_uncertain=is_uncertain)
        return {
            **res,
            "raw_a": raw_a,
            "raw_b": raw_b,
            "normalized_a": normalize_income(val_a),
            "normalized_b": normalize_income(val_b),
        }
    if fc in ("identifier", "certificate_no", "account_no", "aadhaar", "ifsc"):
        n_a = normalize_cert_number(raw_a) if fc == "certificate_no" else re.sub(r'[\s\-_/]', '', normalize_indic_numerals(raw_a).upper())
        n_b = normalize_cert_number(raw_b) if fc == "certificate_no" else re.sub(r'[\s\-_/]', '', normalize_indic_numerals(raw_b).upper())
        res = compare_identifiers(n_a, n_b, is_aadhaar=is_aadhaar, is_uncertain=is_uncertain)
        return {
            **res,
            "raw_a": raw_a,
            "raw_b": raw_b,
            "normalized_a": n_a,
            "normalized_b": n_b,
        }

    return {
        "grade": MatchGrade.INCOMPARABLE,
        "status": "REVIEW",
        "raw_a": raw_a,
        "raw_b": raw_b,
        "normalized_a": raw_a,
        "normalized_b": raw_b,
        "notes": f"Unsupported field class '{field_class}' for deterministic comparison.",
    }
