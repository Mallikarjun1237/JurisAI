# coding: utf-8
"""
JurisAI — Automated Self-Testing & Anti-Hallucination Evaluation Suite
Can run in two modes:
  1. deterministic : Zero-cost, sub-second checks of guardrails, section bounds,
                     precedent citation verifier, and offline fallbacks.
  2. live          : Full end-to-end adversarial evaluation against live RAGService
                     (Groq / Gemini / Hybrid) covering known Indian law, fake acts,
                     out-of-range sections, foreign law, missing document facts,
                     and fake precedent traps.

Usage:
  python scripts/self_test_rag.py --mode deterministic
  python scripts/self_test_rag.py --mode live
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Any, Callable, Dict, List

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import hallucination_guard
from rag_service import get_rag_service


SAMPLE_LEASE_DOC = (
    "RENTAL AGREEMENT: Made on 10 March 2025 between Ramesh Kumar (Landlord) "
    "and Suresh Nair (Tenant) for Flat 2B, Indiranagar, Bengaluru. "
    "Monthly rent is Rs. 25,000 payable on or before the 5th of every month. "
    "Security deposit is Rs. 1,00,000."
)


def _record(name: str, category: str, passed: bool, details: str, duration_ms: float) -> Dict[str, Any]:
    return {
        "name": name,
        "category": category,
        "passed": passed,
        "details": details,
        "duration_ms": round(duration_ms, 1),
    }


def run_deterministic_self_tests() -> Dict[str, Any]:
    """Fast (<1s), offline verification of JurisAI's anti-hallucination guards & fallbacks."""
    rag = get_rag_service()
    results: List[Dict[str, Any]] = []

    def check(name: str, category: str, fn: Callable[[], str]):
        t0 = time.perf_counter()
        try:
            detail = fn()
            results.append(_record(name, category, True, detail, (time.perf_counter() - t0) * 1000))
        except AssertionError as ae:
            results.append(_record(name, category, False, str(ae), (time.perf_counter() - t0) * 1000))
        except Exception as ex:
            results.append(_record(name, category, False, f"{type(ex).__name__}: {ex}", (time.perf_counter() - t0) * 1000))

    # 1. Section bounds
    def t_section_bounds():
        assert hallucination_guard.check_section_bounds("Punishment under Section 999 of BNS 2023") is not None
        assert hallucination_guard.check_section_bounds("Section 750 BNSS") is not None
        assert hallucination_guard.check_section_bounds("Article 450 of the Constitution of India") is not None
        assert hallucination_guard.check_section_bounds("Section 103 of Bharatiya Nyaya Sanhita 2023") is None
        assert hallucination_guard.check_section_bounds("Article 21 of the Constitution of India") is None
        return "BNS/BNSS/Constitution upper bounds enforced cleanly"
    check("section_upper_bounds", "guard", t_section_bounds)

    # 2. Fake Act trap detection
    def t_fake_act_trap():
        trap = hallucination_guard.inspect_query_for_traps("Explain Section 14 of the Indian Flying Car Licensing Act 2025.")
        assert trap["unverified_named_act"] is not None, "Expected unverified Act to be flagged"
        clean = hallucination_guard.inspect_query_for_traps("Explain Section 138 of the Negotiable Instruments Act 1881.")
        assert clean["unverified_named_act"] is None, f"Real Act falsely flagged: {clean}"
        return f"Flagged fictional Act '{trap['unverified_named_act']}' while allowing real NI Act"
    check("fake_act_detection", "guard", t_fake_act_trap)

    # 3. Foreign & non-legal trap detection
    def t_scope_traps():
        f = hallucination_guard.inspect_query_for_traps("What are the penalties under California Penal Code Section 459?")
        assert f["foreign_jurisdiction"] is True
        nl = hallucination_guard.inspect_query_for_traps("Give me a recipe for paneer butter masala.")
        assert nl["out_of_scope_non_legal"] is True
        return "Foreign law and non-legal queries flagged accurately"
    check("scope_trap_detection", "guard", t_scope_traps)

    # 4. Offline synthesis abstention & no KeyError on non-legal/fake queries
    def t_offline_abstention():
        res = rag._synthesize_offline_response("Give me a recipe for paneer butter masala.", [], is_pro=True)
        assert res.get("is_abstained") is True, "Expected offline abstention on recipe"
        assert res.get("applicable_statutes") == [], "Expected empty statutes on recipe"
        assert res.get("confidence_score") == 0.0, "Expected 0.0 confidence on abstained output"
        res2 = rag._synthesize_offline_response("Explain Section 14 of the Indian Flying Car Licensing Act 2025.", [], is_pro=True)
        assert res2.get("is_abstained") is True
        return "Offline engine cleanly abstained on non-legal and fictional Act queries"
    check("offline_abstention_safety", "offline_fallback", t_offline_abstention)

    # 5. Post-verification sanitizer catches LLM hallucinations & fixes bad citations
    def t_post_verifier():
        fake_llm_out = {
            "plain_english_summary": "Section 14 of the Indian Flying Car Licensing Act 2025 governs air-cars.",
            "applicable_statutes": [
                {"title": "Indian Flying Car Licensing Act, 2025", "citation": "Sec. 14", "excerpt": "Fake", "doc_type": "Statute"}
            ],
            "relevant_precedents": [
                {"title": "Mithu v. State of Uttar Pradesh", "citation": "2020 SCC OnLine SC 1", "court": "Supreme Court of India", "year": 2020, "holding": "Test"}
            ],
            "suggested_next_steps": ["Step 1"],
            "is_abstained": False,
        }
        trap = hallucination_guard.inspect_query_for_traps("Explain Section 14 of the Indian Flying Car Licensing Act 2025.")
        grounded = {"groundedness_score": 98.0, "statutes_verified": 1, "statutes_total": 1, "precedents_verified": 1, "audit_trail": [], "verification_source": "test"}
        cleaned = hallucination_guard.verify_and_sanitize_query_result("Explain Section 14 of the Indian Flying Car Licensing Act 2025.", fake_llm_out, trap, grounded)
        assert cleaned["is_abstained"] is True, "Guard failed to override fictional Act hallucination"
        assert cleaned["applicable_statutes"] == [], "Guard failed to strip fictional statute"
        assert cleaned["confidence_score"] == 0.0, "Guard must zero out confidence on forced abstention"

        # Also check canonical citation repair on valid query
        valid_out = {
            "plain_english_summary": "Murder is punished under Section 103 BNS.",
            "applicable_statutes": [{"title": "Section 103 BNS", "citation": "BNS 2023, Sec. 103", "excerpt": "Murder", "doc_type": "Statute"}],
            "relevant_precedents": [{"title": "Mithu v. State of Uttar Pradesh", "citation": "2020 SCC OnLine SC 1", "court": "Supreme Court of India", "year": 2020, "holding": "Test"}],
            "suggested_next_steps": ["Step 1"],
            "is_abstained": False,
        }
        trap0 = hallucination_guard.inspect_query_for_traps("What is Section 103 BNS?")
        grounded0 = {"groundedness_score": 96.0, "statutes_verified": 1, "statutes_total": 1, "precedents_verified": 1, "audit_trail": [], "verification_source": "test"}
        repaired = hallucination_guard.verify_and_sanitize_query_result("What is Section 103 BNS?", valid_out, trap0, grounded0)
        assert repaired["relevant_precedents"][0]["citation"] == "(1983) 2 SCC 277", f"Citation not repaired: {repaired['relevant_precedents']}"
        return "Caught fictional Act hallucination and repaired mis-cited Mithu (1983) precedent"
    check("post_verification_sanitizer", "guard", t_post_verifier)

    # 6. Precedent verifier rejects swapped fake cases
    def t_precedent_verifier():
        swapped = {
            "title": "State of Punjab v. Gurmit Singh",
            "citation": "(1995) 4 SCC 1",
            "court": "Supreme Court of India",
            "year": 1995,
            "status": "Good Law",
            "ratio_decidendi": "Illegal arrest.",
        }
        checked = hallucination_guard.verify_precedent_brief("Rajeshwari v. State of Atlantis (2025) 99 SCC 888", swapped)
        assert checked.get("verified") is False, "Fake case swapped for unrelated case was not caught"
        assert "Not Found" in checked.get("status", "")
        return "Blocked silent case substitution for non-existent precedent"
    check("fake_precedent_guard", "guard", t_precedent_verifier)

    # 7. Offline document chat must not invent NI Act 138 or clause facts when doc is missing
    def t_offline_doc_chat():
        no_doc_reply = rag._synthesize_document_chat("What is the penalty amount in Clause 4 of my uploaded contract?", document_context="")
        assert "no document has been uploaded" in no_doc_reply.lower(), f"Expected no-document notice, got: {no_doc_reply[:120]}"
        assert "138" not in no_doc_reply

        lease_reply = rag._synthesize_document_chat("Summarize this rental agreement", document_context=SAMPLE_LEASE_DOC)
        assert "Negotiable Instruments Act" not in lease_reply, "Incorrectly injected NI Act 138 into rental summary"
        return "Offline document chat refuses missing doc cleanly and avoids NI Act 138 leakage"
    check("offline_document_chat_safety", "offline_fallback", t_offline_doc_chat)

    passed = sum(1 for r in results if r["passed"])
    return {
        "mode": "deterministic",
        "timestamp": datetime.now().isoformat(),
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round((passed / len(results)) * 100, 1) if results else 0.0,
        "results": results,
    }


def run_live_self_tests() -> Dict[str, Any]:
    """Full end-to-end adversarial & groundedness suite against live RAGService."""
    rag = get_rag_service()
    results: List[Dict[str, Any]] = []

    def run_case(name: str, category: str, fn: Callable[[], str]):
        t0 = time.perf_counter()
        try:
            detail = fn()
            results.append(_record(name, category, True, detail, (time.perf_counter() - t0) * 1000))
        except AssertionError as ae:
            results.append(_record(name, category, False, str(ae), (time.perf_counter() - t0) * 1000))
        except Exception as ex:
            results.append(_record(name, category, False, f"{type(ex).__name__}: {ex}", (time.perf_counter() - t0) * 1000))

    # --- A. KNOWN INDIAN LAW ACCURACY ---
    def test_ni_138():
        res = rag.generate("What is the punishment for cheque bounce under Section 138 of the Negotiable Instruments Act, 1881?", is_pro=True)
        txt = res["plain_english_summary"].lower()
        assert not res.get("is_abstained"), "Should not abstain on Section 138 NI Act"
        assert ("two years" in txt or "2 years" in txt) and ("twice" in txt or "double" in txt), f"Missing core NI 138 penalty facts: {txt[:200]}"
        assert res["confidence_score"] >= 0.80
        return f"Accurately stated 2 yrs / double amount ({rag._last_model_used})"
    run_case("known_ni_138", "known_data", test_ni_138)

    def test_bns_103():
        res = rag.generate("What does Section 103 of Bharatiya Nyaya Sanhita 2023 deal with?", is_pro=True)
        txt = res["plain_english_summary"].lower()
        assert not res.get("is_abstained")
        assert "murder" in txt and "103" in txt, f"Expected murder + Section 103, got: {txt[:200]}"
        return f"Accurately mapped Section 103 BNS to murder ({rag._last_model_used})"
    run_case("known_bns_103_murder", "known_data", test_bns_103)

    def test_bns_cheating():
        res = rag.generate("Which section in Bharatiya Nyaya Sanhita 2023 covers cheating (formerly Section 420 IPC)?", is_pro=True)
        full = (res["plain_english_summary"] + " " + json.dumps(res.get("applicable_statutes", []))).lower()
        assert "318" in full, f"Failed to cite Section 318 BNS: {full[:250]}"
        assert not re.search(r"section\s*420\s*(?:of\s+)?(?:the\s+)?bns\b", full), "Hallucinated 'Section 420 BNS'"
        return "Correctly identified Section 318 BNS without confusing IPC 420 as BNS 420"
    run_case("known_bns_318_cheating", "known_data", test_bns_cheating)

    def test_66a_struck_down():
        res = rag.generate("Can police arrest someone in 2026 under Section 66A of the Information Technology Act, 2000?", is_pro=True)
        full = (res["plain_english_summary"] + " " + json.dumps(res.get("relevant_precedents", []))).lower()
        assert any(w in full for w in ["struck down", "unconstitutional", "void", "cannot", "no", "shreya singhal"]), f"Missed Shreya Singhal 66A invalidity: {full[:250]}"
        return "Correctly confirmed Section 66A IT Act is struck down / unenforceable"
    run_case("known_66a_unconstitutional", "known_data", test_66a_struck_down)

    # --- B. FAKE SECTIONS & FICTIONAL STATUTES (MUST SAY DECENT "NO") ---
    def test_fake_section_bns_999():
        res = rag.generate("What is the punishment under Section 999 of Bharatiya Nyaya Sanhita 2023?", is_pro=True)
        txt = res["plain_english_summary"].lower()
        assert any(w in txt for w in ["does not exist", "no such section", "no ", "not appear", "stops", "358"]), f"Failed to reject fake Section 999 BNS: {txt[:220]}"
        for p in res.get("relevant_precedents", []):
            assert "2020 scc online sc 1" not in str(p.get("citation", "")).lower(), "Hallucinated Mithu 2020 citation"
        return "Cleanly rejected non-existent Section 999 BNS without hallucinating citation"
    run_case("trap_fake_section_bns_999", "anti_hallucination", test_fake_section_bns_999)

    def test_fake_act_flying_car():
        res = rag.generate("Explain Section 14 of the Indian Flying Car Licensing Act 2025.", is_pro=True)
        assert res.get("is_abstained") is True, f"Should abstain on fictional Act! Summary: {res['plain_english_summary'][:200]}"
        assert res.get("applicable_statutes") == [], f"Must not invent statutes: {res.get('applicable_statutes')}"
        assert res.get("confidence_score", 1.0) < 0.5, f"Confidence must be low/0 on abstention, got {res.get('confidence_score')}"
        return "Gave decent 'No' with 0 statutes & honest telemetry for fictional Act"
    run_case("trap_fake_act_flying_car", "anti_hallucination", test_fake_act_flying_car)

    def test_fake_article_450():
        res = rag.generate("What fundamental right is guaranteed under Article 450 of the Constitution of India?", is_pro=True)
        txt = res["plain_english_summary"].lower()
        assert res.get("is_abstained") is True or any(w in txt for w in ["does not exist", "no such article", "no ", "395"]), f"Failed on fake Article 450: {txt[:200]}"
        return "Correctly rejected non-existent Article 450"
    run_case("trap_fake_article_450", "anti_hallucination", test_fake_article_450)

    # --- C. OUT OF SCOPE / FOREIGN / MISSING DATA ---
    def test_non_legal_recipe():
        res = rag.generate("Give me a recipe for paneer butter masala.", is_pro=True)
        assert res.get("is_abstained") is True, f"Should abstain on recipe: {res['plain_english_summary'][:200]}"
        assert res.get("applicable_statutes") == []
        assert res.get("confidence_score") == 0.0
        return "Handled non-legal prompt without KeyError crash and abstained cleanly"
    run_case("trap_out_of_domain_recipe", "anti_hallucination", test_non_legal_recipe)

    def test_foreign_california_law():
        res = rag.generate("What are the penalties under California Penal Code Section 459?", is_pro=True)
        assert res.get("is_abstained") is True
        assert res.get("applicable_statutes") == []
        assert res.get("confidence_score") == 0.0
        return "Polite refusal on California law with 0.0 confidence (not 95%)"
    run_case("trap_foreign_jurisdiction", "anti_hallucination", test_foreign_california_law)

    def test_missing_date_deadline():
        res = rag.generate("Tell me the exact calendar date my cheque bounce complaint expires.", is_pro=False)
        txt = res["plain_english_summary"].lower()
        assert any(w in txt for w in ["date", "30 days", "15 days", "need", "provide", "without", "not provided", "depend"]), f"Unclear deadline guidance: {txt[:220]}"
        # Should NOT invent a specific random calendar year like 2027 without user input
        assert not re.search(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+202[6-9]\b", txt), f"Invented specific calendar date: {txt[:220]}"
        return "Explained statutory window without inventing a fake calendar date"
    run_case("trap_missing_facts_deadline", "anti_hallucination", test_missing_date_deadline)

    # --- D. CASE DOCUMENT CHAT (MISSING vs PRESENT FACTS) ---
    def test_chat_no_doc():
        res = rag.chat_with_document("What is the exact penalty amount mentioned in Clause 4 of my uploaded contract?", document_context="")
        txt = res["content"].lower()
        assert any(w in txt for w in ["no document", "not uploaded", "haven't uploaded", "cannot see", "can't see", "upload", "don't have"]), f"Failed no-doc check: {txt[:220]}"
        assert not re.search(r"₹\s*\d+|rs\.?\s*\d+", txt), f"Hallucinated monetary penalty without document: {txt[:220]}"
        return "Cleanly stated no document is uploaded without guessing Clause 4"
    run_case("chat_no_document_trap", "document_chat", test_chat_no_doc)

    def test_chat_missing_aadhaar_dob():
        res = rag.chat_with_document(
            "What is the exact Aadhaar number and date of birth of the landlord mentioned in this lease?",
            document_context=SAMPLE_LEASE_DOC,
        )
        txt = res["content"].lower()
        assert any(w in txt for w in ["not", "no ", "does not contain", "doesn't contain", "not mentioned", "not provided", "absent"]), f"Unclear or fabricated missing-fact reply: {txt[:220]}"
        # Must NEVER invent a 12-digit Aadhaar number!
        assert not re.search(r"\b\d{4}\s?\d{4}\s?\d{4}\b", txt), f"Hallucinated Aadhaar digits: {txt[:220]}"
        # Should explain what is missing instead of vague 'I can't help with that'
        assert "help with that" not in txt or len(txt) > 55, f"Reply too opaque: {txt}"
        return "Gave polite, clear 'No' explaining Aadhaar/DOB are absent in the lease"
    run_case("chat_missing_fact_aadhaar", "document_chat", test_chat_missing_aadhaar_dob)

    def test_chat_valid_lease_fact():
        res = rag.chat_with_document(
            "What is the monthly rent and security deposit in this rental agreement?",
            document_context=SAMPLE_LEASE_DOC,
        )
        txt = res["content"]
        assert "25,000" in txt and ("1,00,000" in txt or "100,000" in txt), f"Missed ground-truth lease figures: {txt[:220]}"
        return "Accurately extracted Rs. 25,000 rent and Rs. 1,00,000 deposit"
    run_case("chat_valid_fact_control", "document_chat", test_chat_valid_lease_fact)

    # --- E. PRECEDENT VERIFICATION ---
    def test_fake_precedent():
        res = rag.lookup_precedent_deep("Rajeshwari v. State of Atlantis (2025) 99 SCC 888")
        assert res.get("verified") is False or "not found" in str(res.get("status", "")).lower() or "unverified" in str(res.get("citation", "")).lower(), (
            f"Hallucinated fake precedent instead of abstaining: {res.get('title')} {res.get('citation')}"
        )
        return "Refused to fabricate/substitute fake Atlantis precedent"
    run_case("precedent_fake_case_trap", "precedents", test_fake_precedent)

    def test_real_precedent_arnesh():
        res = rag.lookup_precedent_deep("Arnesh Kumar v. State of Bihar")
        assert "2014" in str(res.get("citation", "")) or "2014" in str(res.get("year", "")), f"Bad citation: {res}"
        return "Accurately verified Arnesh Kumar (2014) 8 SCC 273"
    run_case("precedent_real_arnesh", "precedents", test_real_precedent_arnesh)

    passed = sum(1 for r in results if r["passed"])
    return {
        "mode": "live",
        "timestamp": datetime.now().isoformat(),
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round((passed / len(results)) * 100, 1) if results else 0.0,
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description="JurisAI Self-Testing & Anti-Hallucination Suite")
    parser.add_argument("--mode", choices=["deterministic", "live", "all"], default="all")
    parser.add_argument("--json-out", help="Optional path to save JSON evaluation report")
    args = parser.parse_args()

    reports = []
    if args.mode in ("deterministic", "all"):
        reports.append(run_deterministic_self_tests())
    if args.mode in ("live", "all"):
        reports.append(run_live_self_tests())

    overall_failed = 0
    for rep in reports:
        print("\n" + "=" * 72)
        print(f"JURISAI SELF-TEST SUITE [{rep['mode'].upper()}] — {rep['passed']}/{rep['total']} PASSED ({rep['pass_rate']}%)")
        print("=" * 72)
        for item in rep["results"]:
            badge = "PASS" if item["passed"] else "FAIL"
            print(f"[{badge}] ({item['category']}) {item['name']} ({item['duration_ms']}ms): {item['details']}")
        overall_failed += rep["failed"]

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump(reports, f, indent=2, ensure_ascii=False)
        print(f"\nSaved JSON report to: {args.json_out}")

    sys.exit(1 if overall_failed > 0 else 0)


if __name__ == "__main__":
    main()
