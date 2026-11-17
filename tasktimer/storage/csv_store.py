"""Reading and writing the sheet as CSV (the source of truth on startup)."""

import csv
from typing import List, Sequence


def write_csv(path: str, headers: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    with open(path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for r in rows:
            writer.writerow(r)


def read_csv(path: str) -> List[List[str]]:
    """All rows of the file, header included."""
    with open(path, mode="r", newline="", encoding="utf-8") as f:
        return list(csv.reader(f))
