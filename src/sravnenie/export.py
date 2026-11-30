"""Excel-friendly UTF-8 CSV; untrusted text cannot become a formula."""
import csv
import io
from pathlib import Path

from .domain import Workbook
from .matching import MatchResult


def safe_text(value: object) -> str:
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def result_csv(left: Workbook, right: Workbook, result: MatchResult) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(["Файл сверху", "Лист сверху", "Строка Excel", "Название сверху", "Файл снизу", "Лист снизу", "Строка Excel", "Название снизу", "Совпадение, %"])
    for pair in result.pairs:
        a, b = left.products[pair.left], right.products[pair.right]
        writer.writerow([
            safe_text(left.name), safe_text(left.sheets[a.sheet].name), a.row + 1, safe_text(a.name),
            safe_text(right.name), safe_text(right.sheets[b.sheet].name), b.row + 1, safe_text(b.name),
            f"{pair.score:.2f}".replace(".", ","),
        ])
    return "\ufeff" + output.getvalue()


def save_result(path: Path, left: Workbook, right: Workbook, result: MatchResult) -> None:
    # Replace atomically only after writing the whole result.
    import os
    import tempfile
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(result_csv(left, right, result))
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
