"""Plain Python data. Readers and matching never create GUI objects."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Border:
    color: str = "#cdd6df"
    kind: str = "thin"


@dataclass(frozen=True)
class CellStyle:
    family: str = "Calibri"
    size: float = 11
    bold: bool = False
    italic: bool = False
    underline: bool = False
    foreground: str = "#1e293b"
    background: str = "#ffffff"
    horizontal: str = "general"
    vertical: str = "center"
    wrap: bool = False
    number_format: str = "General"
    # left, top, right, bottom
    borders: tuple[Border | None, ...] = (None, None, None, None)


@dataclass(frozen=True)
class Cell:
    value: Any = None
    style: int = 0


@dataclass(frozen=True)
class Merge:
    """Inclusive source coordinates (zero-based)."""
    top: int
    left: int
    bottom: int
    right: int


@dataclass(frozen=True)
class Picture:
    data: bytes
    row: int
    col: int
    width: float
    height: float
    x: float = 0
    y: float = 0


@dataclass
class Sheet:
    name: str
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)
    row_count: int = 0
    col_count: int = 0
    row_heights: dict[int, float] = field(default_factory=dict)
    col_widths: dict[int, float] = field(default_factory=dict)
    hidden_rows: set[int] = field(default_factory=set)
    hidden_cols: set[int] = field(default_factory=set)
    merges: list[Merge] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)
    default_height: float = 20
    default_width: float = 64
    merge_map: dict[tuple[int, int], Merge] = field(default_factory=dict, repr=False)

    def index_merges(self) -> None:
        self.merge_map.clear()
        for m in self.merges:
            # Ignore pathological whole-sheet formatting, never allocate 1M x 16K.
            if (m.bottom - m.top + 1) * (m.right - m.left + 1) > 250_000:
                continue
            for row in range(max(0, m.top), min(self.row_count, m.bottom + 1)):
                for col in range(max(0, m.left), min(self.col_count, m.right + 1)):
                    self.merge_map[row, col] = m

    def cell(self, row: int, col: int, merged: bool = False) -> Cell:
        if merged and (m := self.merge_map.get((row, col))):
            return self.cells.get((m.top, m.left), Cell())
        return self.cells.get((row, col), Cell())


@dataclass(frozen=True)
class Product:
    sheet: int
    row: int
    name: str
    color: str = ""
    prices: tuple[tuple[str, str], ...] = ()


@dataclass
class Workbook:
    path: Path
    sheets: list[Sheet]
    styles: list[CellStyle]
    products: list[Product] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped_sheets: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.path.name


def display_value(cell: Cell, styles: list[CellStyle]) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "ИСТИНА" if value else "ЛОЖЬ"
    if isinstance(value, (date, datetime)):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, (int, float)):
        fmt = styles[cell.style].number_format if cell.style < len(styles) else "General"
        # Preserve the common price formats, but never use scientific notation for codes.
        import re
        decimals = re.search(r"[.,](0{1,6})(?:[^0#]|$)", fmt.split(";")[0])
        if decimals and not re.search(r"[dmyhs]", fmt, re.I):
            return f"{value:.{len(decimals[1])}f}".replace(".", ",")
        if int(value) == value:
            return str(int(value))
        return f"{value:.6f}".rstrip("0").rstrip(".").replace(".", ",")
    return str(value)
