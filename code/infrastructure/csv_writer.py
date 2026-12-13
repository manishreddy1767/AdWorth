
import csv
import json
import os
from pathlib import Path

from config import OUTPUT_COLUMNS
from schemas.campaign_plan import CampaignPlan


class CSVWriter:

    def write(
        self,
        plans: list[CampaignPlan],
        path,
        expected_case_ids=None,
    ):

        path = Path(path)

        ids = [
            plan.case_id
            for plan in plans
        ]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate case IDs")

        if expected_case_ids is not None:

            expected = list(expected_case_ids)

            missing = set(expected) - set(ids)
            unexpected = set(ids) - set(expected)

            if missing or unexpected:

                raise ValueError(
                    f"Missing cases: {sorted(missing)}; "
                    f"Unexpected cases: {sorted(unexpected)}"
                )

            order = {
                case_id: index
                for index, case_id in enumerate(expected)
            }

            plans = sorted(
                plans,
                key=lambda plan: order[plan.case_id],
            )

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        temporary = path.with_suffix(
            path.suffix + ".tmp"
        )

        with temporary.open(
            "w",
            encoding="utf-8",
            newline="",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=OUTPUT_COLUMNS,
                lineterminator="\n",
            )

            writer.writeheader()

            for plan in plans:

                row = plan.to_csv_row()

                for column in OUTPUT_COLUMNS:

                    if column.endswith("_json"):

                        value = json.loads(row[column])

                        if not isinstance(value, list):

                            raise ValueError(
                                f"{column} must be an array"
                            )

                        if not all(
                            isinstance(item, dict)
                            for item in value
                        ):

                            raise ValueError(
                                f"{column} must contain objects"
                            )

                writer.writerow(row)

        os.replace(temporary, path)

        return path

    def validate(self, path):

        with open(
            path,
            encoding="utf-8-sig",
            newline="",
        ) as file:

            reader = csv.DictReader(file)

            if reader.fieldnames != list(OUTPUT_COLUMNS):
                raise ValueError("Invalid CSV header")

            rows = list(reader)

        ids = [row["case_id"] for row in rows]

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate case IDs")

        for row in rows:

            for column in OUTPUT_COLUMNS:

                if column.endswith("_json"):

                    value = json.loads(row[column])

                    if not isinstance(value, list):
                        raise ValueError(
                            f"Invalid JSON array: {column}"
                        )

                    if not all(
                        isinstance(item, dict)
                        for item in value
                    ):
                        raise ValueError(
                            f"Invalid JSON objects: {column}"
                        )

        return {
            "valid": True,
            "rows": len(rows),
            "columns": len(OUTPUT_COLUMNS),
        }
