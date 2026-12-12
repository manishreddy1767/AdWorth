
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from config import DATASET_DIR


class SQLiteReader:
    def __init__(self, dataset_dir: Path = DATASET_DIR):
        self.dataset_dir = Path(dataset_dir).resolve()

    def connect(self, database: str):
        path = (self.dataset_dir / database).resolve()

        if not path.is_relative_to(self.dataset_dir):
            raise ValueError("Invalid database path")

        if not path.is_file():
            raise FileNotFoundError(path)

        connection = sqlite3.connect(
            path.as_uri() + "?mode=ro",
            uri=True,
            timeout=30,
        )

        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")

        return connection

    def query(
        self,
        database: str,
        sql: str,
        params: tuple = (),
    ) -> list[dict[str, Any]]:

        with closing(self.connect(database)) as connection:
            cursor = connection.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    def integrity_check(self, database: str) -> bool:
        with closing(self.connect(database)) as connection:
            result = connection.execute(
                "PRAGMA integrity_check"
            ).fetchall()

            return len(result) == 1 and result[0][0] == "ok"


def placeholders(values) -> str:
    if not values:
        raise ValueError("Empty SQL parameter list")

    return ",".join("?" for _ in values)
