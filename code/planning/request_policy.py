"""Deterministic enforcement of explicit, dated client terms."""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from schemas.interpretation import FinancialTerm


@dataclass(frozen=True)
class SharedCap:
    ad_ids: tuple[str, ...]
    max_spend_usd: float
    effective_on: str
    source_id: str


@dataclass(frozen=True)
class RequestPolicy:
    shared_caps: tuple[SharedCap, ...] = ()
    minimum_confirmed_outcomes: int = 0
    full_budget_reservation: bool = False


def parse_request_policy(request):
    question = request.question or ""
    caps = []
    groups = re.findall(
        r"shared cap covers\s+([^.!?]+?)\s+together",
        question, re.I,
    )
    dated = re.findall(
        r"shared cap published and effective on\s+(\d{4}-\d{2}-\d{2})"
        r"\s+(?:was|is)\s+\$([\d,]+(?:\.\d+)?)",
        question, re.I,
    )
    visible = [
        (day, float(amount.replace(",", "")))
        for day, amount in dated
        if date.fromisoformat(day) <= request.as_of
    ]
    if groups:
        # An explicit group cap with no visible amount cannot justify spend.
        day = max((item[0] for item in visible), default="unavailable at cutoff")
        amount = min((item[1] for item in visible if item[0] == day), default=0.0)
        for group in groups:
            ads = tuple(dict.fromkeys(re.findall(r"\bad_\d+\b", group)))
            if ads:
                caps.append(SharedCap(ads, amount, day, request.case_id))
    matches = re.findall(
        r"at least\s+(\d+)\s+confirmed outcomes\b",
        question, re.I,
    )
    return RequestPolicy(
        shared_caps=tuple(caps),
        minimum_confirmed_outcomes=max(map(int, matches), default=0),
        full_budget_reservation=(
            "full-budget alternatives" in question.lower()
        ),
    )


def resolve_financial_interpretation(evidence, interpretation):
    """Supplement model extraction using explicit structured records."""
    if evidence.request.objective != "net_value":
        return interpretation

    request = evidence.request
    question = request.question or ""
    cutoff = request.as_of.isoformat()

    result = interpretation.model_copy(deep=True)
    for term in result.financial_terms:
        term.source_ids = list(dict.fromkeys(
            request.case_id if source.lower() in {"request", "question", "user_request"}
            else evidence.brief.filename if source.lower() in {"brief", "campaign_brief"}
            else source
            for source in term.source_ids
        ))
    terms = {(t.ad_id, t.scope_id): t for t in result.financial_terms}

    # A supplied retained-outcome unit value uses no extra incentive
    # deduction when none is stated in the request or brief.
    corpus = question + " " + evidence.brief.content
    if (
        request.outcome_value_usd is not None
        and request.incentive_cost_usd is None
        and re.search(r"\b(?:retained|kept|keep|returns?)\b", corpus, re.I)
        and not re.search(
            r"\b(?:incentives?|rebates?|coupons?|discounts?|offer credits?)\b",
            corpus, re.I,
        )
    ):
        key = (None, None)
        existing = terms.get(key)
        if existing is None or existing.incentive_cost_usd is None:
            terms[key] = FinancialTerm(
                outcome_value_usd=request.outcome_value_usd,
                incentive_cost_usd=0.0,
                source_ids=[request.case_id, evidence.brief.filename],
                explanation=(
                    "Supplied retained-outcome value; no separate "
                    "incentive deduction is specified."
                ),
            )

    # Use only published and effective signed contribution records.
    signed = {}
    for row in evidence.ad_limits:
        if row["reported_on"] > cutoff or row["effective_on"] > cutoff:
            continue
        reason = row.get("reason") or ""
        match = re.search(
            r"contribution is\s+\$([\d,]+(?:\.\d+)?)\s+per qualifying",
            reason, re.I,
        )
        if not match or "signed" not in reason.lower():
            continue
        key = (row["ad_id"], row["scope_id"])
        version = (row["effective_on"], row["reported_on"])
        if key not in signed or version > signed[key][0]:
            signed[key] = (
                version,
                FinancialTerm(
                    ad_id=row["ad_id"],
                    scope_id=row["scope_id"],
                    outcome_value_usd=float(match[1].replace(",", "")),
                    value_is_net_of_incentives=(
                        "before" not in reason.lower()
                        and "net of incentives" in reason.lower()
                    ),
                    source_ids=[row["limit_id"]],
                    explanation=reason,
                ),
            )
    for key, (_, term) in signed.items():
        terms[key] = term

    # Explicit dated, per-ad signed terms inside the client question.
    dated_terms = re.search(
        r"signed contribution terms published and effective on\s+"
        r"(\d{4}-\d{2}-\d{2})\s+are\s+(.+?)(?:\.\s|$)",
        question, re.I,
    )
    if dated_terms and dated_terms[1] <= cutoff:
        net = bool(re.search(
            r"already reflect(?:s)? returns and offer credits",
            question, re.I,
        ))
        for price, ad_id in re.findall(
            r"\$([\d,]+(?:\.\d+)?)\s+per qualifying\s+"
            r"(?:unit|order|outcome)\s+for\s+(ad_\d+)",
            dated_terms[2], re.I,
        ):
            terms[(ad_id, None)] = FinancialTerm(
                ad_id=ad_id,
                outcome_value_usd=float(price.replace(",", "")),
                value_is_net_of_incentives=net,
                source_ids=[request.case_id],
                explanation="Visible dated signed contribution term.",
            )

    result.financial_terms = list(terms.values())
    return result


def allocation_violations(request, allocations):
    policy = parse_request_policy(request)
    violations = []
    tolerance = Decimal("0.000001")
    for cap in policy.shared_caps:
        total = sum(
            (Decimal(str(item.allocation_usd)) for item in allocations
             if item.ad_variant_id in cap.ad_ids),
            Decimal("0"),
        )
        if total > Decimal(str(cap.max_spend_usd)) + tolerance:
            violations.append(
                f"Shared cap exceeded for {cap.ad_ids}: "
                f"{total} > {cap.max_spend_usd}"
            )
    if policy.full_budget_reservation and allocations:
        if (
            len(allocations) != 1
            or abs(Decimal(str(allocations[0].allocation_usd))
                   - Decimal(str(request.budget_usd))) > tolerance
        ):
            violations.append("Reservation must use one full-budget booking.")
    return violations
