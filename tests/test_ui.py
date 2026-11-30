"""Real Qt events, not DOM mocks. Also run against the supplied price lists."""
import os
from pathlib import Path

import pytest

pytest.importorskip('PySide6.QtWidgets', exc_type=ImportError)
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from sravnenie.domain import Cell, CellStyle, Product, Sheet, Workbook
from sravnenie.matching import compare_names
from sravnenie.ui.window import MainWindow

pytestmark = pytest.mark.gui


def sample_book(name):
    sheet = Sheet('Основной', row_count=40, col_count=2,
                  cells={(row, 0): Cell(f'Замок Аллюр {row}') for row in range(40)},
                  col_widths={0: 420, 1: 100})
    sheet.cells.update({(row, 1): Cell(row + 10) for row in range(40)})
    second = Sheet('Другой лист', row_count=5, col_count=1, cells={(0, 0): Cell('Товар 222')})
    return Workbook(Path(name), [sheet, second], [CellStyle()], [Product(0, row, f'Замок Аллюр {row}') for row in range(40)])


@pytest.fixture
def window(qtbot):
    main = MainWindow(use_settings=False)
    qtbot.addWidget(main)
    main.show()
    qtbot.wait(30)
    return main


def install(window):
    window.books = [sample_book('верх.xls'), sample_book('низ.xlsx')]
    for pane, book in zip(window.panes, window.books):
        pane.set_workbook(book)
    result = compare_names(window.books[0].products, window.books[1].products, 100)
    window.threshold.blockSignals(True)
    window.threshold.setValue(100)
    window.threshold.blockSignals(False)
    window._accept_result(window._generation, result)
    return result


def test_fully_new_interface_uses_top_and_bottom_not_side_by_side(window):
    assert window.splitter.orientation() == Qt.Orientation.Vertical
    top = window.panes[0].mapTo(window, window.panes[0].rect().topLeft()).y()
    bottom = window.panes[1].mapTo(window, window.panes[1].rect().topLeft()).y()
    assert bottom > top + window.panes[0].height()
    assert window.panes[0].width() == window.panes[1].width()
    window.splitter.setSizes([200, 400])
    assert window.panes[1].height() > window.panes[0].height()


def test_click_both_directions_highlights_inside_complete_table(window, qtbot):
    result = install(window)
    top, bottom = (pane.canvas for pane in window.panes)
    top.select_product(20)
    qtbot.wait(30)
    rect = top.button_rect(20)
    assert rect is not None
    qtbot.mouseClick(top.viewport(), Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert bottom.selected == (0, 20)
    assert bottom.selection_kind == 'target'
    assert top.selection_kind == 'source'
    assert len(bottom.geometry_model.sheets[0].rows) == 40
    assert len(bottom.geometry_model.sheets) == 2
    g = bottom.geometry_model.sheets[0]
    visible = g.visible_rows(bottom.verticalScrollBar().value() / bottom.zoom, (bottom.verticalScrollBar().value() + bottom.viewport().height()) / bottom.zoom)
    assert 20 in visible and 19 in visible and 21 in visible
    qtbot.wait(30)
    rect = bottom.button_rect(20)
    qtbot.mouseClick(bottom.viewport(), Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert top.selected == (0, 20) and top.selection_kind == 'target'
    assert bottom.selection_kind == 'source'
    assert window.pairbar.isVisible()
    assert window.result is result


def test_resize_and_zoom_do_not_remove_match_buttons(window, qtbot):
    install(window)
    canvas = window.panes[0].canvas
    canvas.select_product(10)
    window.resize(1100, 900)
    canvas.set_zoom(0.75)
    qtbot.wait(40)
    assert canvas._buttons
    assert canvas.matches
    assert window.export_button.isEnabled()
    canvas.set_zoom(None)
    qtbot.wait(20)
    assert canvas._buttons


def test_threshold_recalculates_and_stale_replies_are_rejected(window, qtbot):
    old = install(window)
    old_generation = window._generation
    with qtbot.waitSignal(window.comparisonReady, timeout=5000):
        window.threshold.setValue(75)
        assert window.result is None
        assert not window.export_button.isEnabled()
    new = window.result
    assert new.threshold == 75
    window._accept_result(old_generation, old)
    assert window.result is new
    before = window.books[0]
    window._load_tokens[0] = 2
    window._accept_book(0, 1, sample_book('устаревший.xlsx'))
    assert window.books[0] is before


def test_clear_and_copy_selected_row(window, qtbot):
    install(window)
    window.activate_match(0, 20)
    canvas = window.panes[1].canvas
    canvas.setFocus()
    qtbot.keyClick(canvas, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert 'Замок Аллюр 20' in QApplication.clipboard().text()
    window.clear_pair()
    assert not window.pairbar.isVisible()
    assert all(pane.canvas.selected is None for pane in window.panes)


def test_real_workbooks_in_native_ui(window, qtbot):
    with qtbot.waitSignal(window.comparisonReady, timeout=45000):
        window.load_examples()
    assert not window.last_error
    assert len(window.result.pairs) > 1000
    first_index = next(iter(window.result.forward))
    window.panes[0].canvas.select_product(first_index)
    qtbot.wait(50)
    rect = window.panes[0].canvas.button_rect(first_index)
    qtbot.mouseClick(window.panes[0].canvas.viewport(), Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
    assert window.panes[1].canvas.selected is not None
    assert not window.grab().isNull()
