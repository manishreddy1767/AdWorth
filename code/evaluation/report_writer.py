from collections import Counter
from pathlib import Path


class EvaluationReportWriter:

    @staticmethod
    def clean(value):

        return str(value).replace(
            "|", "\\|"
        ).replace(
            "\n", " "
        ).strip()

    def write(
        self,
        results,
        path,
        expected_case_ids=None,
    ):

        path = Path(path)

        case_ids = [
            result.case_id

            for result in results
        ]

        if len(case_ids) != len(set(case_ids)):

            raise ValueError(
                "Duplicate evaluation case IDs"
            )

        if expected_case_ids is not None:

            if set(case_ids) != set(expected_case_ids):

                raise ValueError(
                    "Evaluation coverage is incomplete"
                )

        counts = Counter(
            result.verdict

            for result in results
        )

        total = len(results)
        semantic_count = sum(result.semantic_evaluated for result in results)
        local_count = total - semantic_count

        average_score = (
            sum(
                result.overall_score

                for result in results
            ) / total

            if total

            else 0
        )

        lines = [
            "# AdWorth — Campaign Evaluation",
            "",
            "## Evaluation methodology",
            "",
            "All cases receive deterministic campaign checks. "
            "Independent LLM-based semantic assessment is performed "
            "only on the cases marked SEMANTIC+DETERMINISTIC below.",
            "",
            "Deterministic checks verify budget reconciliation, "
            "eligibility, spending caps, decision metrics, "
            "evidence references and experiment arithmetic.",
            "",
            "Semantic evaluation checks the relationship between "
            "the request, source evidence, creative analysis "
            "and campaign recommendations.",
            "",
            "These are internal assessment results, not "
            "official HackerRank scores.",
            "",
            "## Summary",
            "",
            f"- Evaluated requests: {total}",
            f"- Semantic + deterministic: {semantic_count}",
            f"- Deterministic only: {local_count}",
            f"- Passed: {counts['pass']}",
            f"- Failed: {counts['fail']}",
            f"- Requires review: {counts['review']}",
            f"- Mean internal score: {average_score:.4f}",
            "  (Mixed-method score; deterministic-only scores are mechanical consistency checks, not semantic quality.)",
            "",
            "## Per-case results",
            "",
            "| Case ID | Method | Verdict | Evidence | Reasoning | Decision | Overall | Budget | Eligibility | Constraints | Citations |",
            "|---|---|---|---:|---:|---:|---:|---|---|---|---|",
        ]

        for result in results:

            lines.append(
                f"| {result.case_id} "
                f"| {'SEMANTIC+DETERMINISTIC' if result.semantic_evaluated else 'DETERMINISTIC ONLY'} "
                f"| {result.verdict.upper()} "
                f"| {result.evidence_score:.3f} "
                f"| {result.reasoning_score:.3f} "
                f"| {result.decision_score:.3f} "
                f"| {result.overall_score:.3f} "
                f"| {result.budget_valid} "
                f"| {result.eligibility_valid} "
                f"| {result.constraints_valid} "
                f"| {result.citations_valid} |"
            )

        lines.extend([
            "",
            "## Detailed case evaluations",
            "",
        ])

        for result in results:

            lines.extend([
                f"### {result.case_id} — {result.verdict.upper()}",
                "",
                f"**Method:** {'Semantic + deterministic' if result.semantic_evaluated else 'Deterministic only'}",
                f"**Score:** {result.overall_score:.4f}",
                "",
                self.clean(result.summary),
                "",
            ])

            if not result.issues:

                lines.extend([
                    "No evaluation issues identified.",
                    "",
                ])

                continue

            for issue in result.issues:

                lines.append(
                    f"- **{issue.severity.upper()} — "
                    f"{self.clean(issue.category)}:** "
                    f"{self.clean(issue.description)}"
                )

                if issue.source_ids:

                    lines.append(
                        "  - Sources: "
                        + ", ".join(issue.source_ids)
                    )

                if issue.suggested_fix:

                    lines.append(
                        "  - Suggested correction: "
                        + self.clean(
                            issue.suggested_fix
                        )
                    )

            lines.append("")

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with path.open(
            "w",
            encoding="utf-8",
            newline="\n",
        ) as file:

            file.write(
                "\n".join(lines) + "\n"
            )

        return path
