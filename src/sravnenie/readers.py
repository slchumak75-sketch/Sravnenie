"""Safe, read-only Excel import with source formatting and product photographs."""
from __future__ import annotations

from io import BytesIO
import math
from pathlib import Path
import re
from threading import Event
import warnings
from zipfile import ZipFile, BadZipFile
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException

from PIL import Image
import openpyxl
from openpyxl.styles.colors import COLOR_INDEX
from openpyxl.utils import column_index_from_string
import xlrd

from .domain import Border, Cell, CellStyle, Merge, Picture, Sheet, Workbook
from .matching import Cancelled, extract_products
from .xls_images import attach_xls_pictures

MAX_FILE_BYTES = 150 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLS = 256
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _check(cancel: Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise Cancelled()


def _finite(value):
    return None if isinstance(value, float) and not math.isfinite(value) else value


def read_workbook(path: str | Path, cancel: Event | None = None) -> Workbook:
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Файл не найден: {path.name}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Файл больше 150 МБ. Разделите книгу на несколько прайсов.")
    _check(cancel)
    try:
        with path.open("rb") as stream:
            signature = stream.read(8)
        if signature.startswith(b"\xd0\xcf\x11\xe0"):
            book = _read_xls(path, cancel)
        elif signature.startswith(b"PK"):
            book = _read_xlsx(path, cancel)
        else:
            raise ValueError("Это не книга Excel. Поддерживаются .xls, .xlsx и .xlsm.")
        _check(cancel)
        if not book.sheets:
            raise ValueError("В книге нет видимых непустых листов.")
        for sheet in book.sheets:
            sheet.index_merges()
        book.products = extract_products(book)
        if not book.products:
            book.warnings.append("Не найдена колонка «Наименование». Таблица открыта для просмотра, сравнение недоступно.")
        return book
    except DefusedXmlException as error:
        raise ValueError("Не удалось прочитать Excel: небезопасные XML-сущности в файле запрещены.") from error
    except (xlrd.XLRDError, BadZipFile, ET.ParseError, KeyError) as error:
        raise ValueError(f"Не удалось прочитать Excel: {error}. Возможно, файл повреждён или защищён паролем.") from error


def _bounds(cells: dict[tuple[int, int], Cell], formula_cells: set[tuple[int, int]] | None = None):
    keys = [key for key, cell in cells.items() if cell.value is not None and cell.value != "" and key not in (formula_cells or ())]
    if not keys:
        return 0, 0
    rows, cols = max(r for r, _ in keys) + 1, max(c for _, c in keys) + 1
    if rows > MAX_ROWS or cols > MAX_COLS:
        raise ValueError(f"Слишком большой лист: предел {MAX_ROWS:,} строк и {MAX_COLS} столбцов.".replace(",", " "))
    return rows, cols


def _xls_color(book, index: int, fallback: str) -> str:
    rgb = book.colour_map.get(index)
    return "#%02x%02x%02x" % rgb if rgb is not None else fallback


def _read_xls(path: Path, cancel: Event | None) -> Workbook:
    source = xlrd.open_workbook(str(path), formatting_info=True, on_demand=True)
    try:
        styles = []
        for xf in source.xf_list:
            font = source.font_list[xf.font_index]
            border = xf.border
            edges = []
            for side in ("left", "top", "right", "bottom"):
                kind = getattr(border, side + "_line_style")
                edges.append(Border(_xls_color(source, getattr(border, side + "_colour_index"), "#64748b"), {2: "medium", 5: "thick", 6: "double", 3: "dashed", 4: "dotted"}.get(kind, "thin")) if kind else None)
            styles.append(CellStyle(
                family=font.name or "Calibri", size=max(5, min(72, font.height / 20)), bold=bool(font.bold),
                italic=bool(font.italic), underline=bool(font.underline_type),
                foreground=_xls_color(source, font.colour_index, "#172033"),
                background=_xls_color(source, xf.background.pattern_colour_index, "#ffffff") if xf.background.fill_pattern else "#ffffff",
                horizontal={1: "left", 2: "center", 3: "right"}.get(xf.alignment.hor_align, "general"),
                vertical={0: "top", 1: "center", 2: "bottom"}.get(xf.alignment.vert_align, "center"),
                wrap=bool(xf.alignment.text_wrapped),
                number_format=source.format_map[xf.format_key].format_str if xf.format_key in source.format_map else "General",
                borders=tuple(edges),
            ))
        book = Workbook(path, [], styles or [CellStyle()])
        for raw in source.sheets():
            _check(cancel)
            if raw.visibility:
                book.skipped_sheets.append(raw.name + " (скрытый)")
                continue
            sheet = Sheet(raw.name, default_height=max(12, raw.default_row_height / 20 * 96 / 72) if raw.default_row_height else 20)
            for row in range(raw.nrows):
                if row % 200 == 0:
                    _check(cancel)
                for col in range(raw.row_len(row)):
                    cell = raw.cell(row, col)
                    value = cell.value
                    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        value = None
                    elif cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            value = xlrd.xldate_as_datetime(cell.value, source.datemode)
                        except (ValueError, OverflowError):
                            pass
                    elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                        value = bool(value)
                    elif cell.ctype == xlrd.XL_CELL_ERROR:
                        value = xlrd.error_text_from_code.get(value, "#ОШИБКА")
                    if value is not None or cell.xf_index:
                        sheet.cells[row, col] = Cell(_finite(value), cell.xf_index or 0)
            sheet.row_count, sheet.col_count = _bounds(sheet.cells)
            if not sheet.row_count:
                book.skipped_sheets.append(sheet.name + " (пустой)")
                continue
            for row, info in raw.rowinfo_map.items():
                if info.hidden:
                    sheet.hidden_rows.add(row)
                if info.height > 0 and info.has_default_height == 0:
                    sheet.row_heights[row] = max(2, info.height / 20 * 96 / 72)
            for col, info in raw.colinfo_map.items():
                sheet.col_widths[col] = max(8, info.width / 256 * 7 + 5)
                if info.hidden:
                    sheet.hidden_cols.add(col)
            sheet.merges = [Merge(r0, c0, min(r1 - 1, sheet.row_count - 1), min(c1 - 1, sheet.col_count - 1)) for r0, r1, c0, c1 in raw.merged_cells if r0 < sheet.row_count and c0 < sheet.col_count]
            book.sheets.append(sheet)
        _check(cancel)
        try:
            unsupported = attach_xls_pictures(path, book.sheets)
            if unsupported:
                book.warnings.append(f"Не поддерживается рисунков OfficeArt: {unsupported} (например, WMF/EMF). Ячейки сохранены.")
        except (ValueError, OSError, IndexError) as error:
            book.warnings.append(f"Некоторые рисунки .xls не удалось прочитать: {error}")
        return book
    finally:
        source.release_resources()


def _theme_colors(source) -> list[str]:
    if not source.loaded_theme:
        return []
    try:
        root = ET.fromstring(source.loaded_theme)
        scheme = root.find(".//{*}clrScheme")
        return ["#" + (list(node)[0].get("lastClr") or list(node)[0].get("val", "000000")) for node in scheme] if scheme is not None else []
    except ET.ParseError:
        return []


def _xlsx_color(color, theme: list[str], fallback: str) -> str:
    if color is None:
        return fallback
    value = fallback
    if color.type == "rgb" and isinstance(color.rgb, str):
        value = "#" + color.rgb[-6:]
    elif color.type == "indexed" and 0 <= color.indexed < len(COLOR_INDEX):
        value = "#" + COLOR_INDEX[color.indexed][-6:]
    elif color.type == "theme" and 0 <= color.theme < len(theme):
        value = theme[color.theme]
    if color.tint and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        rgb = [int(value[i:i + 2], 16) for i in (1, 3, 5)]
        tint = color.tint
        rgb = [round(v * (1 + tint) if tint < 0 else v + (255 - v) * tint) for v in rgb]
        value = "#%02x%02x%02x" % tuple(rgb)
    return value


def _cached_formulas(path: Path) -> dict[str, dict[str, object]]:
    """Read cached values only; formulas at Excel's last row don't inflate bounds."""
    result = {}
    with ZipFile(path) as archive:
        if sum(info.file_size for info in archive.infolist()) > 512 * 1024 * 1024:
            raise ValueError("Распакованный Excel больше 512 МБ.")
        root = ET.fromstring(archive.read("xl/workbook.xml"))
        relations = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        paths = {rel.get("Id"): rel.get("Target", "") for rel in relations if rel.get("TargetMode") != "External"}
        for sheet in root.findall("s:sheets/s:sheet", NS):
            rid = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = paths.get(rid, "")
            if not target:
                continue
            name = target.lstrip("/") if target.startswith("/") else "xl/" + target
            values = {}
            for _, cell in ET.iterparse(BytesIO(archive.read(name)), events=("end",)):
                if cell.tag == "{" + NS["s"] + "}c":
                    if cell.find("s:f", NS) is not None:
                        value = cell.findtext("s:v", default="", namespaces=NS)
                        typ = cell.get("t", "n")
                        if typ == "b":
                            values[cell.get("r")] = value == "1"
                        elif typ in ("str", "e"):
                            values[cell.get("r")] = value
                        else:
                            try:
                                values[cell.get("r")] = _finite(float(value))
                            except ValueError:
                                values[cell.get("r")] = None
                    cell.clear()
            result[sheet.get("name")] = values
    return result


def _read_xlsx(path: Path, cancel: Event | None) -> Workbook:
    formulas = _cached_formulas(path)
    _check(cancel)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        source = openpyxl.load_workbook(path, data_only=False, keep_links=False)
    try:
        theme = _theme_colors(source)
        styles = []
        for raw in source._cell_styles:
            font, fill, alignment, border = (source._fonts[raw.fontId], source._fills[raw.fillId], source._alignments[raw.alignmentId], source._borders[raw.borderId])
            edges = tuple(Border(_xlsx_color(side.color, theme, "#64748b"), side.style) if side is not None and side.style else None for side in (border.left, border.top, border.right, border.bottom))
            fmt = openpyxl.styles.numbers.BUILTIN_FORMATS.get(raw.numFmtId, "General") if raw.numFmtId < 164 else source._number_formats[raw.numFmtId - 164]
            styles.append(CellStyle(
                family=font.name or "Calibri", size=max(5, min(72, font.sz or 11)), bold=bool(font.b), italic=bool(font.i), underline=bool(font.u),
                foreground=_xlsx_color(font.color, theme, "#172033"),
                background=_xlsx_color(fill.fgColor, theme, "#ffffff") if fill.patternType == "solid" else "#ffffff",
                horizontal=alignment.horizontal or "general", vertical=alignment.vertical or "center", wrap=bool(alignment.wrap_text), number_format=fmt, borders=edges,
            ))
        book = Workbook(path, [], styles or [CellStyle()])
        for raw in source.worksheets:
            _check(cancel)
            if raw.sheet_state != "visible":
                book.skipped_sheets.append(raw.title + " (скрытый)")
                continue
            sheet = Sheet(raw.title, default_height=(raw.sheet_format.defaultRowHeight or 15) * 96 / 72)
            formula_keys = set()
            missing_cache = False
            # Sparse dictionary deliberately avoids iterating A1:I1048576.
            for (row, col), cell in raw._cells.items():
                key = row - 1, col - 1
                value = cell.value
                if cell.data_type == "f":
                    formula_keys.add(key)
                    value = formulas.get(raw.title, {}).get(cell.coordinate)
                    missing_cache |= value is None
                sheet.cells[key] = Cell(_finite(value), cell.style_id)
            sheet.row_count, sheet.col_count = _bounds(sheet.cells, formula_keys)
            if not sheet.row_count:
                book.skipped_sheets.append(sheet.name + " (пустой)")
                continue
            if missing_cache:
                book.warnings.append(f"«{raw.title}»: формулы без сохранённых значений показаны пустыми. Пересчитайте и сохраните файл в Excel.")
            sheet.cells = {key: cell for key, cell in sheet.cells.items() if key[0] < sheet.row_count and key[1] < sheet.col_count}
            for row, dimension in raw.row_dimensions.items():
                if dimension.hidden:
                    sheet.hidden_rows.add(row - 1)
                if dimension.height:
                    sheet.row_heights[row - 1] = dimension.height * 96 / 72
            for label, dimension in raw.column_dimensions.items():
                start = dimension.min or column_index_from_string(label)
                end = dimension.max or start
                for col in range(start - 1, min(end, MAX_COLS)):
                    if dimension.width is not None:
                        sheet.col_widths[col] = max(8, dimension.width * 7 + 5)
                    if dimension.hidden:
                        sheet.hidden_cols.add(col)
            sheet.merges = [Merge(m.min_row - 1, m.min_col - 1, min(m.max_row - 1, sheet.row_count - 1), min(m.max_col - 1, sheet.col_count - 1)) for m in raw.merged_cells.ranges if m.min_row <= sheet.row_count and m.min_col <= sheet.col_count]
            for picture in raw._images:
                try:
                    anchor = picture.anchor
                    if not hasattr(anchor, "_from"):
                        continue
                    start = anchor._from
                    row, col = start.row, start.col
                    x, y = start.colOff / 9525, start.rowOff / 9525
                    if hasattr(anchor, "to"):
                        end = anchor.to
                        width = sum(sheet.col_widths.get(c, sheet.default_width) for c in range(col, end.col)) + end.colOff / 9525 - x
                        height = sum(sheet.row_heights.get(r, sheet.default_height) for r in range(row, end.row)) + end.rowOff / 9525 - y
                    else:
                        width, height = anchor.ext.cx / 9525, anchor.ext.cy / 9525
                    data = picture._data()
                    with Image.open(BytesIO(data)) as image:
                        image.verify()
                    if row < sheet.row_count and col < sheet.col_count and width > 0 and height > 0:
                        sheet.pictures.append(Picture(data, row, col, min(width, 4000), min(height, 4000), x, y))
                except (OSError, ValueError, AttributeError, Image.DecompressionBombError):
                    book.warnings.append(f"«{raw.title}»: один из рисунков не поддерживается.")
            book.sheets.append(sheet)
        return book
    finally:
        source.close()
