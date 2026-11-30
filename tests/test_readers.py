from io import BytesIO
from threading import Event
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.drawing.image import Image as ExcelImage
from PIL import Image
import pytest

from sravnenie.domain import display_value
from sravnenie.matching import Cancelled
from sravnenie.readers import read_workbook
from sravnenie.resources import EXAMPLE_NAMES, example_paths


def test_both_original_workbooks_are_used(example_books):
    a, b = example_books
    assert [a.name, b.name] == list(EXAMPLE_NAMES)
    assert len(a.sheets) == 11  # Includes the visible cover, not hidden invoice / empty sheet.
    assert len(b.sheets) == 1
    assert len(a.products) == 1533
    assert len(b.products) == 2885
    assert any('АЛЛЮР' in p.name and '70.06' in p.name for p in a.products)
    assert any('APEC' in p.name.upper() for p in b.products)
    assert all(p.row < a.sheets[p.sheet].row_count for p in a.products)


def test_photographs_and_source_styles_are_preserved(example_books):
    a, b = example_books
    assert sum(len(sheet.pictures) for sheet in a.sheets) >= 350
    assert len(b.sheets[0].pictures) == 2874
    assert all(picture.width > 0 and picture.height > 0 for book in (a, b) for sheet in book.sheets for picture in sheet.pictures)
    assert any(style.bold for style in a.styles)
    assert any(style.background != '#ffffff' for style in a.styles)
    assert any(style.borders != (None, None, None, None) for style in b.styles)
    assert any(sheet.merges for sheet in a.sheets)
    assert b.sheets[0].row_count == 3009  # Never trust A1:I1048576 dimension.


def test_xlsx_merged_hidden_styles_image_and_sparse_formula(tmp_path):
    path = tmp_path / 'Проверка.xlsx'
    raw = openpyxl.Workbook()
    sheet = raw.active
    sheet.title = 'Прайс'
    sheet.append(['Наименование', 'Цена', 'Цвет', 'Фото'])
    sheet.append(['Аллюр 123', 123.4, 'Хром'])
    sheet.append(['Аллюр 456', 12.0, 'Бронза'])
    sheet.append([None, 13.0, 'Хром'])
    sheet.merge_cells('A3:A4')
    sheet['A2'].font = Font(name='Arial', size=14, bold=True, color='00FF0000')
    sheet['A2'].fill = PatternFill('solid', fgColor='00DDEEFF')
    sheet['A2'].border = Border(left=Side(style='thin', color='0000FF00'))
    sheet['A2'].alignment = Alignment(horizontal='center', wrap_text=True)
    sheet['B2'].number_format = '0.00'
    sheet.row_dimensions[2].height = 40
    sheet.column_dimensions['A'].width = 45
    sheet.column_dimensions['C'].hidden = True
    sheet.row_dimensions[3].hidden = True
    photo = BytesIO()
    Image.new('RGB', (32, 24), 'red').save(photo, format='PNG')
    photo.seek(0)
    sheet.add_image(ExcelImage(photo), 'D2')
    sheet['B1048576'] = '=SUM(B2:B4)'
    hidden = raw.create_sheet('Служебный')
    hidden['A1'] = 'секрет'
    hidden.sheet_state = 'hidden'
    raw.create_sheet('Пустой')
    raw.save(path)
    result = read_workbook(path)
    data = result.sheets[0]
    assert data.row_count == 4
    assert len(result.sheets) == 1
    assert len(result.skipped_sheets) == 2
    assert data.cell(3, 0, merged=True).value == 'Аллюр 456'
    assert data.hidden_rows == {2}
    assert data.hidden_cols == {2}
    assert data.row_heights[1] == pytest.approx(40 * 96 / 72)
    assert len(data.pictures) == 1
    style = result.styles[data.cells[1, 0].style]
    assert style.family == 'Arial' and style.bold and style.wrap
    assert style.background.lower() == '#ddeeff'
    assert style.borders[0].color.lower() == '#00ff00'
    assert display_value(data.cells[1, 1], result.styles) == '123,40'


def test_cached_formula_values_inside_data_are_shown_without_execution(tmp_path):
    path = tmp_path / 'formula.xlsx'
    raw = openpyxl.Workbook()
    raw.active.append(['Наименование', 'Цена'])
    raw.active.append(['Аллюр 100', '=100+20'])
    raw.save(path)
    with ZipFile(path) as source:
        files = {info.filename: source.read(info.filename) for info in source.infolist()}
    ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    tree = ET.fromstring(files['xl/worksheets/sheet1.xml'])
    cell = tree.find('.//s:c[@r="B2"]', ns)
    cell.find('s:v', ns).text = '120'
    files['xl/worksheets/sheet1.xml'] = ET.tostring(tree)
    with ZipFile(path, 'w', ZIP_DEFLATED) as output:
        for name, content in files.items():
            output.writestr(name, content)
    book = read_workbook(path)
    assert book.sheets[0].cell(1, 1).value == 120
    assert len(book.products) == 1


def test_missing_invalid_and_cancelled_input(tmp_path):
    with pytest.raises(ValueError, match='Файл не найден'):
        read_workbook(tmp_path / 'not-found.xls')
    invalid = tmp_path / 'bad.xls'
    invalid.write_bytes(b'not an Excel workbook')
    with pytest.raises(ValueError, match='не книга Excel'):
        read_workbook(invalid)
    cancel = Event()
    cancel.set()
    with pytest.raises(Cancelled):
        read_workbook(example_paths()[0], cancel)


def test_xml_entities_are_rejected_before_openpyxl(tmp_path):
    path = tmp_path / 'entities.xlsx'
    raw = openpyxl.Workbook()
    raw.active.append(['Наименование', 'Цена'])
    raw.active.append(['Аллюр 100', 10])
    raw.save(path)
    with ZipFile(path) as source:
        files = {info.filename: source.read(info.filename) for info in source.infolist()}
    xml = files['xl/workbook.xml']
    files['xl/workbook.xml'] = b'<!DOCTYPE workbook [<!ENTITY unsafe "entity">]>' + xml
    with ZipFile(path, 'w', ZIP_DEFLATED) as output:
        for name, content in files.items():
            output.writestr(name, content)
    with pytest.raises(ValueError, match='Не удалось прочитать Excel'):
        read_workbook(path)
