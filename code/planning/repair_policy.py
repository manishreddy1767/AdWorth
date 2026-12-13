"""Select a revised campaign only when it improves internal evaluation safely."""
HARD_CHECKS = ("budget_valid", "eligibility_valid", "constraints_valid", "citations_valid")
VERDICT_RANK = {"fail": 0, "review": 1, "pass": 2}


def evaluation_rank(result):
    flags = [getattr(result, key) for key in HARD_CHECKS]
    critical = sum(issue.severity == "critical" for issue in result.issues)
    major = sum(issue.severity == "major" for issue in result.issues)
    return (all(flags), sum(flags), -critical, -major,
            VERDICT_RANK[result.verdict], result.overall_score)


def improved(original, candidate):
    if original.case_id != candidate.case_id:
        raise ValueError("Repair evaluation case ID mismatch")
    if original.semantic_evaluated and not candidate.semantic_evaluated:
        return False
    # Never exchange an already-valid hard constraint for a better semantic score.
    if any(getattr(original, key) and not getattr(candidate, key) for key in HARD_CHECKS):
        return False
    return evaluation_rank(candidate) > evaluation_rank(original)


def summary(result):
    return {
        "verdict": result.verdict,
        "semantic_evaluated": result.semantic_evaluated,
        "overall_score": result.overall_score,
        "flags": {key: getattr(result, key) for key in HARD_CHECKS},
        "issues": [issue.model_dump(mode="json") for issue in result.issues],
    }

