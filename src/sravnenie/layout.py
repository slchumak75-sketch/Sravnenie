"""Geometry for one continuous, virtualized workbook, independent of Qt.

Every sheet retains its own column widths and row heights. Coordinates are
logical pixels at 100%; hidden rows/columns do not occupy screen space.
"""
from bisect import bisect_right
from dataclasses import dataclass, field

from .domain import Merge, Sheet, Workbook

SHEET_TITLE = 32
COLUMN_HEADER = 23
SHEET_GAP = 14
GUTTER = 146
NUMBER_WIDTH = 42


def column_letter(col: int) -> str:
    name = ""
    while col >= 0:
        col, rem = divmod(col, 26)
        name = chr(65 + rem) + name
        col -= 1
    return name


@dataclass
class SheetGeometry:
    sheet: Sheet
    index: int
    top: float
    rows: list[int] = field(default_factory=list)
    columns: list[int] = field(default_factory=list)
    row_tops: list[float] = field(default_factory=list)
    col_lefts: list[float] = field(default_factory=list)
    row_positions: dict[int, int] = field(default_factory=dict)
    col_positions: dict[int, int] = field(default_factory=dict)
    height: float = 0
    width: float = 0

    def __post_init__(self):
        self.rows = [r for r in range(self.sheet.row_count) if r not in self.sheet.hidden_rows]
        used_cols = {c for (_, c), cell in self.sheet.cells.items() if cell.value is not None and cell.value != "" and not isinstance(cell.value, bool)}
        used_cols.update(p.col for p in self.sheet.pictures)
        for m in self.sheet.merges:
            if self.sheet.cell(m.top, m.left).value not in (None, ""):
                used_cols.update(range(m.left, min(self.sheet.col_count, m.right + 1)))
        self.columns = sorted(c for c in used_cols if c not in self.sheet.hidden_cols and 0 <= c < self.sheet.col_count)
        self.row_positions = {row: i for i, row in enumerate(self.rows)}
        self.col_positions = {col: i for i, col in enumerate(self.columns)}
        self.row_tops = [self.top + SHEET_TITLE + COLUMN_HEADER]
        for row in self.rows:
            self.row_tops.append(self.row_tops[-1] + max(10, min(1500, self.sheet.row_heights.get(row, self.sheet.default_height))))
        self.col_lefts = [0]
        for col in self.columns:
            self.col_lefts.append(self.col_lefts[-1] + max(12, min(1800, self.sheet.col_widths.get(col, self.sheet.default_width))))
        self.height = self.row_tops[-1] - self.top + SHEET_GAP
        self.width = self.col_lefts[-1]

    def visible_rows(self, top: float, bottom: float):
        first = max(0, bisect_right(self.row_tops, top) - 1)
        last = min(len(self.rows), bisect_right(self.row_tops, bottom))
        return self.rows[first:last]

    def row_rect(self, row: int):
        i = self.row_positions.get(row)
        if i is None:
            return None
        return 0, self.row_tops[i], self.width, self.row_tops[i + 1] - self.row_tops[i]

    def cell_rect(self, row: int, col: int, merge: Merge | None = None):
        if merge:
            rows = [r for r in self.rows if merge.top <= r <= merge.bottom]
            cols = [c for c in self.columns if merge.left <= c <= merge.right]
            if not rows or not cols:
                return None
            first_r, last_r = self.row_positions[rows[0]], self.row_positions[rows[-1]]
            first_c, last_c = self.col_positions[cols[0]], self.col_positions[cols[-1]]
        else:
            if row not in self.row_positions or col not in self.col_positions:
                return None
            first_r = last_r = self.row_positions[row]
            first_c = last_c = self.col_positions[col]
        x, y = self.col_lefts[first_c], self.row_tops[first_r]
        return x, y, self.col_lefts[last_c + 1] - x, self.row_tops[last_r + 1] - y


class WorkbookGeometry:
    def __init__(self, book: Workbook):
        self.sheets = []
        top = 0.0
        for index, sheet in enumerate(book.sheets):
            geometry = SheetGeometry(sheet, index, top)
            self.sheets.append(geometry)
            top += geometry.height
        self.height = top
        self.width = max((sheet.width for sheet in self.sheets), default=0)
        self.sheet_tops = [sheet.top for sheet in self.sheets]

    def sheet_at(self, y: float) -> SheetGeometry | None:
        if not self.sheets:
            return None
        return self.sheets[max(0, min(len(self.sheets) - 1, bisect_right(self.sheet_tops, y) - 1))]
