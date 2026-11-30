from pathlib import Path
from threading import Event

import pytest

from sravnenie.domain import Cell, CellStyle, Merge, Product, Sheet, Workbook
from sravnenie.matching import Cancelled, TooManyMatches, compare_names, extract_products, normalize_name


def product(name, **kwargs):
    return Product(0, 1, name, **kwargs)


def test_normalization_cyrillic_homoglyphs_and_punctuation():
    assert normalize_name('  АЛЛЮР, ЗВ4-70.06 Ё / AB  ') == normalize_name('аллюр зв4 70 06 е АВ')


def test_word_order_does_not_matter_at_100_percent():
    result = compare_names([product('Замок Аллюр 123')], [product('123 АЛЛЮР замок')], 100)
    assert len(result.pairs) == 1
    assert result.pairs[0].score == 100


def test_prices_do_not_influence_matching():
    a = product('Аллюр 100', prices=(("Цена", "999"),))
    b = product('Аллюр 100', prices=(("Цена", "1"),))
    assert compare_names([a], [b], 100).pairs[0].score == 100


def test_threshold_removes_weaker_pairs():
    left = [product('Аллюр замок ЗВ4 70 06 бронза')]
    right = [product('Аллюр замок ЗВ4 70 06 бронза'), product('Аллюр замок ЗВ4 70 09 хром'), product('Ручка дверная красная')]
    low = compare_names(left, right, 50)
    high = compare_names(left, right, 100)
    assert len(low.pairs) > len(high.pairs) == 1
    assert all(pair.score >= 50 for pair in low.pairs)


def test_all_pairs_reciprocal_even_with_more_than_40_variants():
    result = compare_names([product('Замок 100')] * 2, [product('Замок 100')] * 60, 100)
    assert len(result.pairs) == 120
    assert sum(map(len, result.forward.values())) == sum(map(len, result.backward.values())) == 120
    for pair in result.pairs:
        assert pair in result.forward[pair.left]
        assert pair in result.backward[pair.right]


def test_empty_names_have_no_matches():
    assert not compare_names([product('?!')], [product('')], 0).pairs


def test_limits_are_explicit_not_silent_truncation():
    with pytest.raises(TooManyMatches, match='Увеличьте процент'):
        compare_names([product('Один')] * 3, [product('Один')] * 3, 0, max_pairs=4)


def test_cancel_and_invalid_threshold():
    cancel = Event()
    cancel.set()
    with pytest.raises(Cancelled):
        compare_names([product('Один')], [product('Один')], cancel=cancel)
    for value in (-1, 101):
        with pytest.raises(ValueError):
            compare_names([], [], value)


def test_variants_inherit_names_but_section_headings_are_not_products():
    sheet = Sheet('Лист', row_count=6, col_count=3, cells={
        (0, 0): Cell('Наименование'), (0, 1): Cell('Цвет'), (0, 2): Cell('Цена'),
        (1, 0): Cell('ЗАМКИ'),
        (2, 0): Cell('Аллюр 123'), (2, 1): Cell('Хром'), (2, 2): Cell(10),
        (3, 1): Cell('Бронза'), (3, 2): Cell(12),
        (4, 0): Cell('РУЧКИ'),
        (5, 2): Cell(5),
    })
    book = Workbook(Path('demo.xls'), [sheet], [CellStyle()])
    result = extract_products(book)
    assert [p.row for p in result] == [2, 3]
    assert [p.name for p in result] == ['Аллюр 123', 'Аллюр 123']
