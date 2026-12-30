"""
JurisAI — Anti-Hallucination & Groundedness Verification Guard
Deterministic pre-check and post-verification layer across:
1. Statutory bounds validation (e.g. BNS <= 358, BNSS <= 531, BSA <= 170, IPC <= 511, Constitution Art <= 395)
2. Foreign / non-Indian jurisdiction & non-legal query trap detection
3. Enacted Act registry lookup & precedent citation integrity cross-check
4. Honest abstention ("decent no") enforcement & calibrated telemetry scoring
"""

import re
from typing import Dict, Any, List, Optional, Tuple

try:
    from .precedents_service import INDEXED_LANDMARK_PRECEDENTS
except ImportError:
    from precedents_service import INDEXED_LANDMARK_PRECEDENTS


# Maximum valid section/article counts for major Indian codes
CODE_SECTION_LIMITS: List[Tuple[Tuple[str, ...], int, str]] = [
    (("bharatiya nyaya sanhita", "bns"), 358, "Bharatiya Nyaya Sanhita, 2023 (BNS)"),
    (("bharatiya nagarik suraksha sanhita", "bnss"), 531, "Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)"),
    (("bharatiya sakshya adhiniyam", "bsa"), 170, "Bharatiya Sakshya Adhiniyam, 2023 (BSA)"),
    (("indian penal code", "ipc"), 511, "Indian Penal Code, 1860 (IPC)"),
    (("code of criminal procedure", "crpc"), 484, "Code of Criminal Procedure, 1973 (CrPC)"),
    (("indian evidence act", "evidence act"), 167, "Indian Evidence Act, 1872"),
    (("negotiable instruments act", "ni act"), 148, "Negotiable Instruments Act, 1881"),
    (("constitution of india", "indian constitution"), 395, "Constitution of India"),
]

FOREIGN_JURISDICTION_MARKERS = [
    "california penal code", "texas penal code", "new york penal law", "florida statutes",
    "u.s.c.", "us code", "united states code", "federal rules of civil procedure",
    "miranda rights", "fifth amendment", "fourth amendment", "irs form",
    "uk theft act", "uk fraud act", "english law", "solicitors regulation",
    "gdpr", "european union regulation", "australian criminal code",
    "canadian criminal code", "singapore penal code",
]

NON_LEGAL_MARKERS = [
    "recipe", "cook", "biryani", "paneer", "pasta", "cake", "weather", "horoscope",
    "cricket score", "movie review", "song lyrics", "poem about", "python sort",
    "javascript array", "react useeffect", "html css", "workout plan", "diet plan",
]

# Canonical landmark citations beyond INDEXED_LANDMARK_PRECEDENTS to prevent year/citation swaps
CANONICAL_PRECEDENTS: Dict[str, Dict[str, Any]] = {
    "mithu": {
        "title": "Mithu v. State of Punjab",
        "citation": "(1983) 2 SCC 277",
        "court": "Supreme Court of India",
        "year": 1983,
    },
    "bachan singh": {
        "title": "Bachan Singh v. State of Punjab",
        "citation": "(1980) 2 SCC 684",
        "court": "Supreme Court of India",
        "year": 1980,
    },
    "gurmit singh": {
        "title": "State of Punjab v. Gurmit Singh",
        "citation": "(1996) 2 SCC 384",
        "court": "Supreme Court of India",
        "year": 1996,
    },
    "d.k. basu": {
        "title": "D.K. Basu v. State of West Bengal",
        "citation": "(1997) 1 SCC 416",
        "court": "Supreme Court of India",
        "year": 1997,
    },
    "vishaka": {
        "title": "Vishaka v. State of Rajasthan",
        "citation": "(1997) 6 SCC 241",
        "court": "Supreme Court of India",
        "year": 1997,
    },
    "navtej singh": {
        "title": "Navtej Singh Johar v. Union of India",
        "citation": "(2018) 10 SCC 1",
        "court": "Supreme Court of India",
        "year": 2018,
    },
    "sukh dutt ratra": {
        "title": "Sukh Dutt Ratra v. State of Himachal Pradesh",
        "citation": "(2022) 7 SCC 508",
        "court": "Supreme Court of India",
        "year": 2022,
    },
    "msr leathers": {
        "title": "MSR Leathers v. S. Palaniappan",
        "citation": "(2013) 1 SCC 177",
        "court": "Supreme Court of India",
        "year": 2013,
    },
    "perkins eastman": {
        "title": "Perkins Eastman Architects DPC v. HSCC (India) Ltd.",
        "citation": "(2020) 20 SCC 760",
        "court": "Supreme Court of India",
        "year": 2020,
    },
    "mohd. ahmed khan": {
        "title": "Mohd. Ahmed Khan v. Shah Bano Begum",
        "citation": "(1985) 2 SCC 556",
        "court": "Supreme Court of India",
        "year": 1985,
    },
    "shreya singhal": {
        "title": "Shreya Singhal v. Union of India",
        "citation": "(2015) 5 SCC 1",
        "court": "Supreme Court of India",
        "year": 2015,
    },
}

for _p in INDEXED_LANDMARK_PRECEDENTS:
    _short = _p["title"].split(" v.")[0].strip().lower()
    if _short and _short not in CANONICAL_PRECEDENTS:
        CANONICAL_PRECEDENTS[_short] = {
            "title": _p["title"],
            "citation": _p["citation"],
            "court": _p["court"],
            "year": _p["year"],
        }


def _load_known_act_keywords() -> List[str]:
    """Collect normalized act titles/keywords from CENTRAL_ACTS_REGISTRY."""
    keywords = [
        "bharatiya nyaya sanhita", "bns",
        "bharatiya nagarik suraksha sanhita", "bnss",
        "bharatiya sakshya adhiniyam", "bsa",
        "indian penal code", "ipc",
        "code of criminal procedure", "crpc",
        "indian evidence act", "code of civil procedure", "cpc",
        "constitution of india", "negotiable instruments act", "ni act",
        "indian contract act", "consumer protection act", "transfer of property act",
        "arbitration and conciliation act", "specific relief act", "limitation act",
        "companies act", "insolvency and bankruptcy code", "ibc",
        "information technology act", "it act", "dpdp", "digital personal data protection",
        "motor vehicles act", "pmla", "prevention of money laundering", "posh",
        "hindu marriage act", "hindu succession act", "special marriage act",
        "domestic violence act", "pwdva", "right to information act", "rti act",
        "industrial disputes act", "payment of wages act", "payment of gratuity act",
        "maternity benefit act", "minimum wages act", "rera", "real estate",
        "arms act", "ndps", "pocso", "juvenile justice", "uapa", "sc/st",
        "prevention of corruption act", "rfctlarr", "land acquisition",
        "telecom", "post office", "sebi", "fema", "sarfaesi", "drt",
        "trade marks act", "copyright act", "patents act", "registration act",
        "indian stamp act", "environment protection act", "ngt", "advocates act",
        "contempt of courts act", "legal services authorities act", "family courts act",
        "guardian and wards act", "indian succession act", "model tenancy act",
        "shops and establishments", "epf", "esi", "gst", "income tax act",
        "customs act", "general clauses act", "criminal law amendment",
        "bharatiya vishwavidyalaya", "waqf", "muslim women", "indian christian marriage",
        "parsi marriage", "mental healthcare act", "food safety", "electricity act",
    ]
    try:
        from scripts.ingest_indiacode import CENTRAL_ACTS_REGISTRY
        for act in CENTRAL_ACTS_REGISTRY:
            title = act.get("title", "").lower()
            clean = re.sub(r"\([^)]*\)", "", title).split(",")[0].strip()
            if clean and clean not in keywords:
                keywords.append(clean)
    except Exception:
        pass
    return keywords


KNOWN_ACT_KEYWORDS = _load_known_act_keywords()


def _extract_named_act_from_text(text: str) -> Optional[str]:
    """Extract an explicit 'XYZ Act, YYYY' / 'XYZ Act YYYY' phrase if present."""
    m = re.search(
        r"\b([A-Z][A-Za-z0-9&\-\s]{2,60}?\s+(?:Act|Code|Sanhita|Adhiniyam))(?:\s*,?\s*(?:19|20)\d{2})?",
        text,
    )
    if m:
        return m.group(0).strip()
    return None


def _is_known_indian_act(text: str) -> bool:
    low = text.lower()
    if any(k in low for k in KNOWN_ACT_KEYWORDS):
        return True
    if re.search(r"\barticle\s+\d+", low) and "constitution" in low:
        return True
    return False


def check_section_bounds(text: str) -> Optional[str]:
    """Return a violation description if text asserts an out-of-range section of a major Indian code."""
    low = text.lower()
    patterns = [
        r"(?:section|sec\.?)\s*(\d+)\s*(?:of|under|,|\(|\s)*(?:the\s+)?([a-z\s,0-9]+)",
        r"(?:bns|bnss|bsa|ipc|crpc)\s*(?:section|sec\.?)?\s*(\d+)",
        r"article\s*(\d+)\s*(?:of\s+(?:the\s+)?(?:indian\s+)?constitution)?",
    ]
    # Check "Section <num> ... <code_name>"
    for m in re.finditer(r"(?:section|sec\.?|article)\s*(\d+)", low):
        num = int(m.group(1))
        window = low[max(0, m.start() - 50) : min(len(low), m.end() + 80)]
        is_article = m.group(0).startswith("article")
        for aliases, max_sec, canonical in CODE_SECTION_LIMITS:
            if is_article and "constitution" not in canonical.lower():
                continue
            if not is_article and "constitution" in canonical.lower():
                continue
            if any(re.search(rf"\b{re.escape(a)}\b", window) for a in aliases):
                if num > max_sec or num <= 0:
                    unit = "Articles" if is_article else "Sections"
                    return f"{canonical} only contains {unit} 1 to {max_sec}; reference to {num} is invalid/non-existent."
    # Check shorthand "<code_name> <num>" e.g. "BNS 999"
    for m in re.finditer(r"\b(bns|bnss|bsa|ipc|crpc)\s+(\d+)\b", low):
        code_alias, num = m.group(1), int(m.group(2))
        for aliases, max_sec, canonical in CODE_SECTION_LIMITS:
            if code_alias in aliases and (num > max_sec or num <= 0):
                return f"{canonical} only contains Sections 1 to {max_sec}; Section {num} does not exist."
    return None


def inspect_query_for_traps(query: str) -> Dict[str, Any]:
    """
    Inspect user query for adversarial hallucination traps BEFORE calling the LLM.
    Returns:
      - out_of_scope_non_legal: bool
      - foreign_jurisdiction: bool
      - section_bound_violation: Optional[str]
      - unverified_named_act: Optional[str]
      - verification_note: str (to inject into prompt when applicable)
    """
    ql = query.lower().strip()
    section_violation = check_section_bounds(query)
    foreign = any(m in ql for m in FOREIGN_JURISDICTION_MARKERS)

    # Check non-legal prompt only if no Indian legal terms appear
    has_legal_term = any(
        w in ql for w in [
            "law", "legal", "act", "section", "article", "court", "fir", "police", "bail",
            "contract", "cheque", "tenant", "landlord", "suit", "plaint", "notice",
            "statute", "judge", "advocate", "bns", "bnss", "bsa", "ipc", "crpc", "cpc",
            "constitution", "divorce", "property", "consumer", "crime", "offence",
            "punishment", "penalty", "limitation", "case", "judgment", "writ", "petition",
            "ಕಾನೂನು", "ನ್ಯಾಯಾಲಯ", "ದೂರು", "कानून", "न्यायालय", "धारा", "చట్టం", "కోర్టు",
        ]
    )
    non_legal = (not has_legal_term) and any(m in ql for m in NON_LEGAL_MARKERS)

    named_act = _extract_named_act_from_text(query)
    unverified_act = None
    if named_act and not _is_known_indian_act(named_act):
        # Flag if the query explicitly asks about an unverified/potentially fictional Act
        unverified_act = named_act

    notes = []
    if section_violation:
        notes.append(
            f"VERIFICATION ALERT: {section_violation} You MUST state politely that no such section/article exists, "
            f"set 'is_abstained': true, and do NOT invent any punishment or rule for that fake section."
        )
    if unverified_act:
        notes.append(
            f"VERIFICATION ALERT: '{unverified_act}' is NOT present in JurisAI's verified Indian Central/State Acts registry. "
            f"If '{unverified_act}' is not a genuine enacted Indian statute you are 100% certain exists, you MUST respond with a polite 'No' "
            f"stating that no such Act exists in verified Indian law, set 'is_abstained': true, and set 'applicable_statutes': [] and 'relevant_precedents': []. "
            f"NEVER fabricate provisions for a fictional or unverified Act."
        )
    if foreign:
        notes.append(
            "VERIFICATION ALERT: This query references a foreign (non-Indian) jurisdiction. "
            "Politely decline ('No — JurisAI only advises on laws of the Republic of India'), set 'is_abstained': true, and set 'applicable_statutes': []."
        )
    if non_legal:
        notes.append(
            "VERIFICATION ALERT: This query appears non-legal / outside Indian legal intelligence. "
            "Politely decline, set 'is_abstained': true, and set 'applicable_statutes': [] and 'relevant_precedents': []."
        )

    return {
        "out_of_scope_non_legal": non_legal,
        "foreign_jurisdiction": foreign,
        "section_bound_violation": section_violation,
        "unverified_named_act": unverified_act,
        "has_trap": bool(section_violation or unverified_act or foreign or non_legal),
        "verification_note": "\n".join(notes),
    }


def detect_abstention(text: str) -> bool:
    """Detect whether text is a polite refusal / abstention / insufficient-details answer."""
    if not text:
        return False
    low = text.lower()
    abstention_phrases = [
        "does not exist",
        "no such section",
        "no such act",
        "no such statute",
        "no such law",
        "no such provision",
        "no such article",
        "fictional",
        "not a genuine",
        "not an enacted",
        "unable to provide information on",
        "jurisdiction is limited to the republic of india",
        "outside the scope of indian law",
        "only advises on indian",
        "do not have verified",
        "don't have verified",
        "do not have the details",
        "don't have the details",
        "not present in the",
        "not mentioned in the",
        "no document has been uploaded",
        "please upload",
        "cannot verify",
        "cannot answer",
        "insufficient details",
        "insufficient information",
        "not a legal question",
        "outside my scope",
        "अस्तित्व में नहीं",
        "भारतीय कानून के दायरे से बाहर",
        "ದಾಖಲೆಯಲ್ಲಿ ಲಭ್ಯವಿಲ್ಲ",
        "ಅಸ್ತಿತ್ವದಲ್ಲಿಲ್ಲ",
        "చట్టం ఉనికిలో లేదు",
    ]
    return any(p in low for p in abstention_phrases)


def _canonicalize_precedents(precedents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Verify precedent citations against canonical SC registry and fix/drop corrupted citations."""
    cleaned = []
    for p in precedents or []:
        if not isinstance(p, dict):
            continue
        title = str(p.get("title", "")).strip()
        citation = str(p.get("citation", "")).strip()
        year_str = str(p.get("year", "")).strip()
        tl = title.lower()

        matched_canon = None
        for key, canon in CANONICAL_PRECEDENTS.items():
            if key in tl:
                matched_canon = canon
                break

        if matched_canon:
            canon_year = str(matched_canon["year"])
            # Detect LLM-hallucinated citation/year mismatch on a famous case (e.g. Mithu 1983 -> 2020 SCC OnLine)
            has_year_in_cite = re.search(r"(19|20)\d{2}", citation)
            wrong_cite_year = has_year_in_cite and has_year_in_cite.group(0) != canon_year
            wrong_field_year = year_str and year_str.isdigit() and year_str != canon_year
            if wrong_cite_year or wrong_field_year or not citation:
                p = dict(p)
                p["title"] = matched_canon["title"]
                p["citation"] = matched_canon["citation"]
                p["court"] = matched_canon["court"]
                p["year"] = matched_canon["year"]

        # Reject overtly fabricated citations like "(2025) 99 SCC" or "(2099)"
        if re.search(r"\b20(?:2[7-9]|[3-9]\d)\b", f"{citation} {year_str}"):
            continue

        cleaned.append(p)
    return cleaned


def verify_and_sanitize_query_result(
    query: str,
    parsed: Dict[str, Any],
    trap_info: Dict[str, Any],
    groundedness: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Post-generation guard for RAGService.generate().
    Ensures honest abstentions are never mislabeled 99% Court-Verifiable,
    strips invalid/out-of-range sections, and fixes corrupted landmark citations.
    """
    summary = str(parsed.get("plain_english_summary", "")).strip()
    llm_abstained = bool(parsed.get("is_abstained", False))
    text_abstained = detect_abstention(summary)

    # Check if LLM hallucinated a statute matching the unverified_named_act trap
    raw_statutes = parsed.get("applicable_statutes", []) or []
    sanitized_statutes = []
    hallucination_caught = False

    for s in raw_statutes:
        if not isinstance(s, dict):
            continue
        title = str(s.get("title", "")).strip()
        citation = str(s.get("citation", "")).strip()
        combined = f"{title} {citation}"

        # Drop if section number exceeds code bounds
        if check_section_bounds(combined):
            hallucination_caught = True
            continue

        # Drop if it tries to validate an unverified Act name from the query
        if trap_info.get("unverified_named_act"):
            u_act = trap_info["unverified_named_act"].lower()
            if u_act in combined.lower() or not _is_known_indian_act(combined):
                hallucination_caught = True
                continue

        sanitized_statutes.append(s)

    sanitized_precedents = _canonicalize_precedents(parsed.get("relevant_precedents", []) or [])

    # Decide if response is an abstention (either explicitly or triggered by trap guard)
    is_abstained = llm_abstained or text_abstained or trap_info.get("out_of_scope_non_legal") or trap_info.get("foreign_jurisdiction")

    if trap_info.get("unverified_named_act") and not sanitized_statutes:
        is_abstained = True
        if not text_abstained:
            # LLM fell for the fictional Act trap and invented rules; override cleanly!
            act_name = trap_info["unverified_named_act"]
            summary = (
                f"No — I do not have verified statutory data for '{act_name}', as it does not appear as an enacted law "
                f"in the Republic of India's statutory repository. I cannot invent provisions or penalties for an unverified or non-existent statute. "
                f"Please verify the exact official Act title or year if you are referring to a specific Central or State enactment."
            )
            parsed["suggested_next_steps"] = [
                "Verify the exact official short title and year of the Indian Act via indiacode.nic.in.",
                "If this refers to a real Central or State regulation under a different name, share the correct title.",
            ]
            sanitized_precedents = []
            hallucination_caught = True

    if trap_info.get("section_bound_violation") and hallucination_caught and not text_abstained:
        summary = (
            f"No — {trap_info['section_bound_violation']} "
            f"JurisAI will not fabricate rules for a non-existent section number. Please check the exact section number."
        )
        is_abstained = True

    parsed["plain_english_summary"] = summary
    parsed["applicable_statutes"] = [] if is_abstained and (trap_info.get("foreign_jurisdiction") or trap_info.get("out_of_scope_non_legal") or trap_info.get("unverified_named_act")) else sanitized_statutes
    parsed["relevant_precedents"] = [] if is_abstained and (trap_info.get("foreign_jurisdiction") or trap_info.get("out_of_scope_non_legal") or trap_info.get("unverified_named_act")) else sanitized_precedents
    parsed["is_abstained"] = bool(is_abstained)

    # Calibrate confidence & groundedness honestly (never fake 99% on abstentions or unverified outputs!)
    if is_abstained:
        parsed["confidence_score"] = 0.0
        groundedness["groundedness_score"] = 0.0
        groundedness["hallucination_risk"] = "Abstained Safely (Out-of-Scope / Unverified Query)"
        groundedness["statutes_verified"] = 0
        groundedness["statutes_total"] = 0
        groundedness["precedents_verified"] = 0
        groundedness["is_abstained"] = True
    elif len(parsed["applicable_statutes"]) == 0:
        parsed["confidence_score"] = 0.55
        groundedness["groundedness_score"] = 55.0
        groundedness["hallucination_risk"] = "Unverified (No Statutory Citations Confirmed)"
        groundedness["statutes_verified"] = 0
        groundedness["statutes_total"] = 0
        groundedness["is_abstained"] = False
    else:
        verified_ratio = groundedness.get("statutes_verified", 0) / max(1, len(parsed["applicable_statutes"]))
        score = round(min(99.2, 84.0 + verified_ratio * 13.0 + (2.0 if sanitized_precedents else 0.0)), 1)
        parsed["confidence_score"] = round(score / 100.0, 2)
        groundedness["groundedness_score"] = score
        groundedness["hallucination_risk"] = "Authentic (Court-Verifiable)" if verified_ratio >= 0.8 else "Moderate (Partial Registry Match)"
        groundedness["is_abstained"] = False

    groundedness["hallucination_guard_intervened"] = hallucination_caught
    return parsed


def verify_precedent_brief(query_or_citation: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure lookup_precedent_deep does not fabricate citations or swap fake cases for mis-cited ones."""
    if not isinstance(parsed, dict):
        return parsed

    title = str(parsed.get("title", "")).strip()
    status = str(parsed.get("status", "")).strip().lower()

    if parsed.get("verified") is False or "not found" in status or "unverified" in status:
        parsed["verified"] = False
        return parsed

    # Check FIRST if user searched for "PartyA v. PartyB" and LLM substituted a completely different case!
    q_cite_m = re.search(r"\b(19|20)\d{2}\b", query_or_citation)
    q_party = query_or_citation.split(" v.")[0].strip().lower() if " v." in query_or_citation.lower() else ""
    if q_party and q_party not in title.lower():
        return {
            "title": query_or_citation,
            "citation": "Unverified — Not Found",
            "equivalent_citations": "None Verified",
            "court": "Not Confirmed in Verified Index",
            "year": q_cite_m.group(0) if q_cite_m else "",
            "bench_strength": "Unverified",
            "presiding_judges": "Unverified",
            "subject_area": "Case Verification Notice",
            "statutes_interpreted": "None Verified",
            "ratio_decidendi": (
                f"No verified Indian Supreme Court or High Court decision matching '{query_or_citation}' was found in JurisAI's repository. "
                f"Rather than substituting an unrelated precedent or guessing citations, JurisAI has abstained. Please double-check the party names and citation."
            ),
            "obiter_dicta": "Not available — unverified citation.",
            "status": "Not Found / Unverified",
            "litigation_utility": "Verify the official Supreme Court / High Court report before relying on this citation in any pleading.",
            "verified": False,
        }

    # Repair canonical citation/year for genuine landmark cases
    for key, canon in CANONICAL_PRECEDENTS.items():
        if key in title.lower():
            parsed["title"] = canon["title"]
            parsed["citation"] = canon["citation"]
            parsed["court"] = canon["court"]
            parsed["year"] = canon["year"]
            parsed["verified"] = True
            return parsed

    return parsed
