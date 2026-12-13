import json

from infrastructure.context_compactor import compact_payload
from evaluation.fast_evaluation import settings, needs_semantic, deterministic_result

from dataclasses import asdict
from pathlib import Path

from pydantic import BaseModel, Field

from config import EVALUATION_MODEL

from schemas.evaluation_result import (
    EvaluationIssue,
    EvaluationResult,
)

from evaluation.deterministic_evaluator import (
    DeterministicEvaluator,
)


class SemanticEvaluation(BaseModel):

    case_id: str

    evidence_score: float = Field(
        ge=0,
        le=1,
        allow_inf_nan=False,
    )

    reasoning_score: float = Field(
        ge=0,
        le=1,
        allow_inf_nan=False,
    )

    decision_score: float = Field(
        ge=0,
        le=1,
        allow_inf_nan=False,
    )

    issues: list[EvaluationIssue] = Field(
        default_factory=list
    )

    summary: str


class EvaluatorAgent:

    def __init__(
        self,
        llm_client,
        model=None,
        deterministic_evaluator=None,
    ):

        self.llm = llm_client

        self.model = model or EVALUATION_MODEL

        self.deterministic = (
            deterministic_evaluator

            if deterministic_evaluator is not None

            else DeterministicEvaluator()
        )

        prompt_path = (
            Path(__file__).resolve().parent
            / "prompts"
            / "evaluator_system.txt"
        )

        self.system_prompt = prompt_path.read_text(
            encoding="utf-8"
        )

    def trace(
        self,
        case_id,
        event,
        data,
    ):

        logger = getattr(
            self.llm,
            "trace_logger",
            None,
        )

        if logger is not None:

            logger.log(
                case_id,
                "evaluator_agent",
                event,
                data,
            )

    def prepare_case(
        self,
        plan,
        case_context,
        checks,
    ):

        evidence = case_context["evidence"]
        interpretation = case_context["interpretation"]
        patch = case_context["patch"]

        plan_data = plan.model_dump(
            mode="json",

            exclude_none=True,
        )

        references = {
            reference.source_id

            for reference in plan.evidence_refs
        }

        references.update(
            reference.source_id

            for reference in (
                checks["expected_plan"].evidence_refs
            )
        )

        # Include relevant creative and peer evidence.

        references.update(
            ad["ad_id"]

            for ad in (
                evidence.ads + evidence.peer_ads
            )
        )

        for metric in evidence.peer_outcome_reports:

            references.add(
                metric["report_id"]
            )

        for metric in evidence.peer_secondary_reports:

            references.add(
                metric["report_id"]
            )

        for segment in evidence.video_segments:

            references.add(
                segment["segment_report_id"]
            )

        compact_sources = {
            source_id: detail

            for source_id, detail in (
                checks["source_index"].items()
            )

            if source_id in references
        }

        # Avoid repeating every citation in both the
        # plan and the evidence index.

        plan_data["evidence_refs"] = [
            reference.source_id

            for reference in plan.evidence_refs
        ]

        view = evidence.comparison_view()

        measurement_definitions = [
            {
                "report_id": item["report_id"],

                "event": item["event"],

                "definition": item.get(
                    "measurement_definition"
                ),

                "settles_on": item.get(
                    "settles_on"
                ),
            }

            for item in (
                view.outcome_reports
                + evidence.peer_outcome_reports
            )

            if item["report_id"] in references
        ]

        return {
            "case_id": plan.case_id,

            "request": evidence.request.model_dump(
                mode="json"
            ),

            "campaign_brief": (
                evidence.brief.content
            ),

            "interpretation": (
                interpretation.model_dump(
                    mode="json",
                    exclude_none=True,
                )
            ),

            "plan": plan_data,

            "source_index": compact_sources,

            "measurement_definitions": (
                measurement_definitions
            ),

            "creative_observations": (
                case_context.get(
                    "creative_observations",
                    [],
                )
            ),

            "restrictions": [
                item.model_dump(mode="json")

                for item in patch.restrictions
            ],

            "experiment_assumptions": [
                item.model_dump(
                    mode="json",
                    exclude_none=True,
                )

                for item in patch.proposed_experiments
            ],

            "deterministic_checks": {
                "flags": checks["flags"],

                "issues": [
                    item.model_dump(mode="json")

                    for item in checks["issues"]
                ],
            },

            "retrieval_warnings": evidence.warnings,
        }

    @staticmethod
    def combine(
        semantic,
        checks,
    ):

        flags = checks["flags"]

        issues = (
            list(checks["issues"])
            + list(semantic.issues)
        )

        # Remove exact duplicate issues.

        unique = {}

        for issue in issues:

            key = (
                issue.category,
                issue.severity,
                issue.description,
            )

            unique[key] = issue

        issues = list(unique.values())

        evidence_score = semantic.evidence_score

        reasoning_score = semantic.reasoning_score

        decision_score = semantic.decision_score

        if not flags["citations_valid"]:

            evidence_score = min(
                evidence_score,
                0.4,
            )

        if any(
            issue.category in {
                "metrics",
                "sensitivity",
                "comparisons",
                "experiment_cost",
                "experiment_timing",
            }

            and issue.severity in {
                "critical",
                "major",
            }

            for issue in checks["issues"]
        ):

            reasoning_score = min(
                reasoning_score,
                0.4,
            )

        if not all([
            flags["budget_valid"],
            flags["eligibility_valid"],
            flags["constraints_valid"],
        ]):

            decision_score = 0.0

        if any(
            item.severity in {
                "critical",
                "major",
            }

            for item in issues
        ):

            verdict = "fail"

        elif min(
            evidence_score,
            reasoning_score,
            decision_score,
        ) < 0.75:

            verdict = "review"

        elif not all(flags.values()):

            verdict = "review"

        else:

            verdict = "pass"

        return EvaluationResult(
            case_id=semantic.case_id,

            verdict=verdict,

            evidence_score=evidence_score,

            reasoning_score=reasoning_score,

            decision_score=decision_score,

            budget_valid=flags["budget_valid"],

            eligibility_valid=flags[
                "eligibility_valid"
            ],

            constraints_valid=flags[
                "constraints_valid"
            ],

            citations_valid=flags[
                "citations_valid"
            ],

            issues=issues,

            summary=semantic.summary,
        )

    def evaluate_batch(
        self,
        plans,
        case_contexts,
    ):

        if not plans:

            return []

        checks_by_case = {}
        local_results = {}
        mode, sample = settings()
        payload_cases = []

        for plan in plans:

            case_id = plan.case_id

            if case_id in checks_by_case:

                raise ValueError(
                    f"Duplicate evaluation case: {case_id}"
                )

            if case_id not in case_contexts:

                raise ValueError(
                    f"Missing evaluation context: {case_id}"
                )

            case_context = case_contexts[
                case_id
            ]

            checks = self.deterministic.evaluate(
                plan,
                case_context,
            )

            checks_by_case[case_id] = (
                checks
            )

            self.trace(
                case_id,
                "deterministic_evaluation",
                {
                    "flags": checks["flags"],

                    "issues": checks["issues"],
                },
            )

            if not needs_semantic(case_id, checks, mode, sample):
                result = deterministic_result(case_id, checks)
                local_results[case_id] = result
                self.trace(case_id, "evaluation_result", result)
                continue

            payload = self.prepare_case(
                plan,
                case_context,
                checks,
            )

            self.trace(
                case_id,
                "semantic_evaluation_input",
                payload,
            )

            payload_cases.append(
                payload
            )

        if not payload_cases:
            return [local_results[plan.case_id] for plan in plans]

        semantic_ids = {case["case_id"] for case in payload_cases}
        payload = {
            "schema": (
                SemanticEvaluation.model_json_schema()
            ),

            "cases": payload_cases,
        }

        payload = compact_payload(payload)

        response = self.llm.complete_json(
            case_id=payload_cases[0]["case_id"],

            agent="evaluator_agent",

            model=self.model,

            messages=[
                {
                    "role": "system",

                    "content": self.system_prompt,
                },
                {
                    "role": "user",

                    "content": json.dumps(
                        payload,
                        ensure_ascii=False,
                        separators=(",", ":"),
                        default=str,
                    ),
                },
            ],
        )

        if isinstance(response, dict):

            evaluations = response.get(
                "evaluations"
            )

        elif isinstance(response, list):

            evaluations = response

        else:

            raise ValueError(
                "Invalid evaluator response type"
            )

        if not isinstance(evaluations, list):

            raise ValueError(
                "Missing evaluations array"
            )

        semantic_by_case = {}

        for raw in evaluations:

            semantic = SemanticEvaluation.model_validate(
                raw
            )

            case_id = semantic.case_id

            if case_id not in semantic_ids:

                raise ValueError(
                    f"Unexpected case ID: {case_id}"
                )

            if case_id in semantic_by_case:

                raise ValueError(
                    f"Duplicate evaluator output: {case_id}"
                )

            valid_sources = set(
                checks_by_case[case_id]["source_index"]
            )

            for issue in semantic.issues:

                unknown = (
                    set(issue.source_ids)
                    - valid_sources
                )

                if unknown:

                    raise ValueError(
                        f"Evaluator invented sources: {sorted(unknown)}"
                    )

            semantic_by_case[case_id] = (
                semantic
            )

        if set(semantic_by_case) != semantic_ids:

            raise ValueError(
                "Incomplete semantic evaluation coverage"
            )

        results = []

        for plan in plans:

            case_id = plan.case_id

            if case_id in local_results:
                results.append(local_results[case_id])
                continue

            result = self.combine(
                semantic_by_case[case_id],

                checks_by_case[case_id],
            )

            self.trace(
                case_id,
                "evaluation_result",
                result,
            )

            results.append(
                result
            )

        return results

    def evaluate(
        self,
        plan,
        case_context,
    ):

        return self.evaluate_batch(
            [plan],

            {
                plan.case_id: case_context
            },
        )[0]
