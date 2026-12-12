
import csv
import json
import sqlite3

from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset"


def inspect_csv(path):
    print(f"\nCSV: {path.name}")

    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        rows = list(reader)

        print("Columns:", reader.fieldnames)
        print("Rows:", len(rows))

        if rows:
            print("Sample row:")
            print(json.dumps(rows[0], indent=2))


def inspect_database(path):
    print(f"\nDATABASE: {path.name}")

    connection = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True
    )

    try:
        tables = connection.execute(
            """
            SELECT name, sql
            FROM sqlite_master
            WHERE type = 'table'
            AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()

        for table, schema in tables:
            safe_name = '"' + table.replace('"', '""') + '"'

            count = connection.execute(
                f"SELECT COUNT(*) FROM {safe_name}"
            ).fetchone()[0]

            print(f"\nTable: {table}")
            print(f"Rows: {count}")
            print(schema)

            connection.row_factory = sqlite3.Row

            sample = connection.execute(
                f"SELECT * FROM {safe_name} LIMIT 1"
            ).fetchone()

            if sample:
                print("Sample record:")
                print(json.dumps(
                    dict(sample),
                    indent=2,
                    default=str
                ))
    finally:
        connection.close()


def main():
    if not DATASET.exists():
        raise FileNotFoundError(
            f"Dataset directory not found: {DATASET}"
        )

    print("=" * 60)
    print("ADWORTH DATASET INSPECTION")
    print("=" * 60)

    for path in sorted(DATASET.glob("*.csv")):
        inspect_csv(path)

    for path in sorted(DATASET.glob("*.sqlite")):
        inspect_database(path)

    briefs = DATASET / "campaign_briefs"

    if briefs.exists():
        files = sorted(
            p for p in briefs.rglob("*") if p.is_file()
        )

        print("\nCAMPAIGN BRIEFS")
        print("Total files:", len(files))

        if files:
            print("Example:", files[0].name)
            print(files[0].read_text(
                encoding="utf-8",
                errors="replace"
            ))

    media = DATASET / "media"

    if media.exists():
        formats = Counter(
            p.suffix.lower()
            for p in media.rglob("*")
            if p.is_file()
        )

        print("\nMEDIA FILES")
        print(json.dumps(dict(formats), indent=2))

    print("\nDataset inspection complete.")


if __name__ == "__main__":
    main()
