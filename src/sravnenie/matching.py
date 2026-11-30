"""Name-only matching. All accepted edges have a reciprocal link."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from threading import Event

from rapidfuzz import fuzz, process

from .domain import Product, Workbook, display_value

NAME_HEADER = re.compile(r"наименован|название|номенклатур|описание\s+товара", re.I)
PRICE_HEADER = re.compile(r"цен[аы]|стоимост|опт|розн|price", re.I)
COLOR_HEADER = re.compile(r"цвет|материал", re.I)
CODE_HEADER = re.compile(r"^код$|артикул|^sku$", re.I)
HOMOGLYPHS = str.maketrans("abcehkmoptxy", "авсенкмортху")


class Cancelled(Exception):
    """A newer request superseded this task."""


class TooManyMatches(ValueError):
    pass


def normalize_name(value: str) -> str:
    value = value.casefold().replace("ё", "е").translate(HOMOGLYPHS)
    return re.sub(r"[^a-zа-я0-9]+", " ", value).strip()


def extract_products(book: Workbook) -> list[Product]:
    products: list[Product] = []
    for sheet_index, sheet in enumerate(book.sheets):
        header_row = name_col = -1
        prices: list[tuple[int, str]] = []
        color_col = code_col = -1
        for row in range(min(30, sheet.row_count)):
            for col in range(sheet.col_count):
                value = sheet.cell(row, col).value
                if isinstance(value, str) and len(value) < 80 and NAME_HEADER.search(value):
                    header_row, name_col = row, col
                    break
            if name_col >= 0:
                for col in range(sheet.col_count):
                    text = str(sheet.cell(row, col, merged=True).value or "").strip()
                    if PRICE_HEADER.search(text) and len(text) < 100:
                        if not any(c == col for c, _ in prices):
                            prices.append((col, text))
                    if COLOR_HEADER.search(text) and len(text) < 60:
                        color_col = col
                    if CODE_HEADER.search(text) and len(text) < 60:
                        code_col = col
                break
        if name_col < 0:
            continue
        last_name, last_name_row = "", -100
        for row in range(header_row + 1, sheet.row_count):
            if row in sheet.hidden_rows:
                continue
            value = sheet.cell(row, name_col, merged=True).value
            name = " ".join(str(value or "").split())
            color = str(sheet.cell(row, color_col, merged=True).value or "").strip() if color_col >= 0 else ""
            code = sheet.cell(row, code_col).value if code_col >= 0 else None
            row_prices = tuple(
                (title, display_value(sheet.cell(row, col, merged=True), book.styles))
                for col, title in prices
                if isinstance(sheet.cell(row, col, merged=True).value, (int, float))
                and not isinstance(sheet.cell(row, col, merged=True).value, bool)
            )
            details = bool(row_prices or color or code)
            merge = sheet.merge_map.get((row, name_col))
            section = bool(name and not details and (not re.search(r"\d", name) or (merge and merge.right > merge.left)))
            if section or (name and NAME_HEADER.fullmatch(name)):
                last_name = ""
                continue
            if name:
                last_name, last_name_row = name, row
            elif details and row - last_name_row <= 40:
                name = last_name
            if name and len(name) >= 3 and details:
                products.append(Product(sheet_index, row, name, color, row_prices))
    return products


@dataclass(frozen=True)
class Match:
    left: int
    right: int
    score: float


@dataclass
class MatchResult:
    threshold: int
    pairs: list[Match] = field(default_factory=list)
    forward: dict[int, list[Match]] = field(default_factory=dict)
    backward: dict[int, list[Match]] = field(default_factory=dict)


def compare_names(
    left: list[Product], right: list[Product], threshold: int = 70,
    cancel: Event | None = None, max_pairs: int = 150_000,
) -> MatchResult:
    if not 0 <= threshold <= 100:
        raise ValueError("Процент совпадения должен быть от 0 до 100.")
    result = MatchResult(threshold)
    names = [normalize_name(p.name) for p in right]
    for i, product in enumerate(left):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        name = normalize_name(product.name)
        if not name:
            continue
        for _, score, j in process.extract_iter(name, names, scorer=fuzz.token_sort_ratio, score_cutoff=threshold):
            if not names[j]:
                continue
            pair = Match(i, j, round(score, 6))
            result.pairs.append(pair)
            result.forward.setdefault(i, []).append(pair)
            result.backward.setdefault(j, []).append(pair)
            if len(result.pairs) > max_pairs:
                raise TooManyMatches(
                    f"Больше {max_pairs:,} пар. Увеличьте процент совпадения, чтобы сузить поиск.".replace(",", " ")
                )
    for mapping in (result.forward, result.backward):
        for matches in mapping.values():
            matches.sort(key=lambda pair: (-pair.score, pair.left, pair.right))
    return result
