import csv
from io import StringIO
from pathlib import Path

import pytest

from sravnenie.domain import Border, Cell, CellStyle, Merge, Product, Sheet, Workbook, display_value
from sravnenie.export import result_csv, save_result
from sravnenie.layout import GUTTER, WorkbookGeometry, column_letter
from sravnenie.matching import compare_names


def test_each_sheet_keeps_its_own_geometry_and_merges():
    a = Sheet('Первый', cells={(0, 0): Cell('Заголовок'), (2, 0): Cell('Товар'), (2, 2): Cell(42)}, row_count=4, col_count=3,
              col_widths={0: 300, 1: 100, 2: 70}, row_heights={0: 40}, hidden_cols={1}, hidden_rows={1}, merges=[Merge(0, 0, 1, 2)])
    b = Sheet('Второй', cells={(0, 0): Cell('Другое')}, row_count=2, col_count=1, col_widths={0: 550})
    for sheet in (a, b):
        sheet.index_merges()
    geometry = WorkbookGeometry(Workbook(Path('x.xls'), [a, b], [CellStyle()]))
    first, second = geometry.sheets
    assert first.columns == [0, 2]
    assert first.rows == [0, 2, 3]
    assert first.width == 370
    assert second.width == 550
    assert second.top > first.row_tops[-1]
    rect = first.cell_rect(0, 0, a.merges[0])
    assert rect[2:] == (370, 40)
    assert first.visible_rows(first.row_tops[1] + 1, first.row_tops[2] - 1) == [2]


def test_hidden_merge_anchor_projects_to_visible_coordinates():
    sheet = Sheet('Лист', cells={(0, 0): Cell('Имя')}, row_count=3, col_count=3, hidden_cols={0}, hidden_rows={0}, merges=[Merge(0, 0, 2, 2)])
    sheet.index_merges()
    geometry = WorkbookGeometry(Workbook(Path('x'), [sheet], [CellStyle()])).sheets[0]
    assert geometry.cell_rect(1, 1, sheet.merges[0]) is not None
    assert sheet.cell(1, 1, merged=True).value == 'Имя'


def test_column_letters_and_number_formats():
    assert [column_letter(c) for c in (0, 25, 26, 255)] == ['A', 'Z', 'AA', 'IV']
    assert display_value(Cell(1234567890123), [CellStyle()]) == '1234567890123'
    assert display_value(Cell(4.5), [CellStyle(number_format='0.00')]) == '4,50'
    assert display_value(Cell(True), [CellStyle()]) == 'ИСТИНА'


def test_csv_contains_all_pairs_sheet_names_and_original_row_numbers(tmp_path):
    a = Workbook(Path('верх.xls'), [Sheet('Лист А')], [CellStyle()], [Product(0, 7, '=опасное;"имя"\nтовар')])
    b = Workbook(Path('низ.xlsx'), [Sheet('Лист Б')], [CellStyle()], [Product(0, 12, '=опасное;"имя"\nтовар')])
    result = compare_names(a.products, b.products, 100)
    text = result_csv(a, b, result)
    assert text.startswith('\ufeff')
    rows = list(csv.reader(StringIO(text.lstrip('\ufeff')), delimiter=';'))
    assert len(rows) == 2
    assert rows[1][2] == '8' and rows[1][6] == '13'
    assert rows[1][3].startswith("'=")
    assert rows[1][8] == '100,00'
    path = tmp_path / 'результат.csv'
    save_result(path, a, b, result)
    assert path.read_bytes().startswith(b'\xef\xbb\xbf')


def test_export_failure_does_not_destroy_existing_file(tmp_path, monkeypatch):
    import os
    a = Workbook(Path('a'), [], [])
    result = compare_names([], [])
    output = tmp_path / 'result.csv'
    output.write_text('original')
    def fail(*_args):
        raise PermissionError('locked')
    monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(PermissionError):
        save_result(output, a, a, result)
    assert output.read_text() == 'original'
    assert list(tmp_path.iterdir()) == [output]
