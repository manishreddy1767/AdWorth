"""Quota-aware evaluator routing; local checks are not semantic judgments."""
import hashlib
import os

from schemas.evaluation_result import EvaluationResult

HARD = ("budget_valid", "eligibility_valid", "constraints_valid", "citations_valid")


def settings():
    mode = os.getenv("ADWORTH_EVAL_MODE", "full").strip().lower()
    if mode not in {"full", "hybrid", "deterministic"}:
        raise ValueError("ADWORTH_EVAL_MODE must be full, hybrid, or deterministic")
    sample = float(os.getenv("ADWORTH_SEMANTIC_SAMPLE_RATE", "0.05"))
    if not 0 <= sample <= 1:
        raise ValueError("Semantic sample rate must be between zero and one")
    return mode, sample


def needs_semantic(case_id, checks, mode, sample):
    if mode == "full":
        return True
    if mode == "deterministic":
        return False
    if not all(checks["flags"][key] for key in HARD):
        return True
    if any(issue.severity in {"critical", "major"} for issue in checks["issues"]):
        return True
    # Stable, case-agnostic sampling; no test-label lookup.
    fraction = int.from_bytes(hashlib.sha256(case_id.encode()).digest()[:8], "big") / 2**64
    return fraction < sample


def deterministic_result(case_id, checks):
    flags = {key: bool(checks["flags"][key]) for key in HARD}
    issues = list(checks["issues"])
    major = any(issue.severity in {"critical", "major"} for issue in issues)
    hard_ok = all(flags.values())
    verdict = "fail" if major or not hard_ok else "review" if issues else "pass"

    # These are mechanical-check scores, not ratings of natural-language quality.
    return EvaluationResult(
        case_id=case_id,
        verdict=verdict,
        evidence_score=float(flags["citations_valid"]),
        reasoning_score=0.4 if major else 0.8 if issues else 1.0,
        decision_score=float(all(flags[key] for key in HARD[:3])),
        **flags,
        issues=issues,
        semantic_evaluated=False,
        summary=(
            "Deterministic checks only. No independent LLM semantic assessment "
            "was performed for this case; scores measure automated consistency, "
            "not the quality of free-text reasoning."
        ),
    )
