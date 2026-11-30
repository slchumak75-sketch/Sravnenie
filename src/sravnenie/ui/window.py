"""New native desktop application, top/bottom workbook workflow."""
from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import QSettings, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QMainWindow, QProgressBar, QPushButton,
    QSizePolicy, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .. import __version__
from ..domain import Workbook
from ..export import save_result
from ..matching import MatchResult, compare_names
from ..readers import read_workbook
from ..resources import example_paths
from .pane import WorkbookPane
from .tasks import Task
from .theme import STYLE


class MainWindow(QMainWindow):
    comparisonReady = Signal(object)
    workbookReady = Signal(int, object)

    def __init__(self, use_settings: bool = True):
        super().__init__()
        self.setWindowTitle("Сравнение прайсов")
        self.setMinimumSize(980, 680)
        self.resize(1440, 980)
        self.settings = QSettings("Sravnenie", "SravnenieQt") if use_settings else None
        self.books: list[Workbook | None] = [None, None]
        self.result: MatchResult | None = None
        self.last_error = ""
        self._generation = 0
        self._load_tokens = [0, 0]
        self._load_cancel = [None, None]
        self._loading = [False, False]
        self._match_cancel: Event | None = None
        self._tasks: set[Task] = set()
        self._closing = False
        self.active_source: tuple[int, int] | None = None
        self.active_pairs = []
        self.active_position = 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self._build_ui()
        self.setStyleSheet(STYLE)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(350)
        self.debounce.timeout.connect(self.recompare)
        self.threshold.valueChanged.connect(self._threshold_changed)
        self._add_shortcuts()
        if self.settings:
            self.threshold.setValue(int(self.settings.value("threshold", 70)))
            geometry = self.settings.value("geometry")
            if geometry:
                self.restoreGeometry(geometry)
            sizes = self.settings.value("splitter")
            if sizes:
                self.splitter.setSizes([int(value) for value in sizes])
        self._refresh_controls()

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("workspace")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        top_row = QHBoxLayout(top)
        top_row.setContentsMargins(20, 14, 20, 14)
        mark = QLabel("≋")
        mark.setObjectName("brandMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_row.addWidget(mark)
        title = QVBoxLayout()
        title.setSpacing(2)
        brand = QLabel("Сравнение прайсов")
        brand.setObjectName("brand")
        subtitle = QLabel("Два Excel-файла. Совпадения по названиям. Весь контекст на месте.")
        subtitle.setObjectName("subtitle")
        title.addWidget(brand)
        title.addWidget(subtitle)
        top_row.addLayout(title, 1)
        self.examples_button = QPushButton("Открыть прайсы-примеры")
        self.examples_button.setToolTip("Оба файла из репозитория уже входят в программу")
        self.examples_button.clicked.connect(self.load_examples)
        top_row.addWidget(self.examples_button)
        version = QLabel(f"v{__version__}  ·  WINDOWS")
        version.setObjectName("subtitle")
        top_row.addWidget(version)
        layout.addWidget(top)
        controls = QFrame()
        controls.setObjectName("controls")
        bar = QHBoxLayout(controls)
        bar.setContentsMargins(20, 9, 20, 9)
        label = QLabel("Совпадение названий, от")
        label.setObjectName("controlLabel")
        bar.addWidget(label)
        self.threshold = QSpinBox()
        self.threshold.setObjectName("threshold")
        self.threshold.setRange(0, 100)
        self.threshold.setSuffix(" %")
        self.threshold.setValue(70)
        self.threshold.setKeyboardTracking(False)
        self.threshold.setAccessibleName("Минимальный процент совпадения названий")
        self.threshold.setToolTip("0–100 %. Больше процент — строже сравнение. Цена не влияет на результат.")
        label.setBuddy(self.threshold)
        bar.addWidget(self.threshold)
        explanation = QLabel("Порядок слов и регистр не важны · цены не сравниваются")
        explanation.setObjectName("explanation")
        explanation.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(explanation, 1)
        self.compare_button = QPushButton("Сравнить  ↻")
        self.compare_button.setObjectName("primary")
        self.compare_button.setToolTip("F5 — пересчитать совпадения")
        self.compare_button.clicked.connect(self.recompare)
        bar.addWidget(self.compare_button)
        self.export_button = QPushButton("Экспорт CSV")
        self.export_button.setToolTip("Ctrl+E — сохранить все найденные пары")
        self.export_button.clicked.connect(self.export_csv)
        bar.addWidget(self.export_button)
        layout.addWidget(controls)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setStyleSheet("background:#fff0ed;color:#a43c2a;padding:8px 20px;")
        self.error_label.hide()
        layout.addWidget(self.error_label)
        inner = QVBoxLayout()
        inner.setContentsMargins(12, 10, 12, 10)
        inner.setSpacing(8)
        self.pairbar = QFrame()
        self.pairbar.setObjectName("pairbar")
        pair_layout = QHBoxLayout(self.pairbar)
        pair_layout.setContentsMargins(10, 6, 10, 6)
        self.pair_label = QLabel()
        self.pair_label.setObjectName("pairtext")
        self.pair_label.setWordWrap(True)
        self.pair_label.setTextFormat(Qt.TextFormat.PlainText)
        pair_layout.addWidget(self.pair_label, 1)
        self.previous_button = QPushButton("←")
        self.previous_button.setToolTip("Предыдущая пара этой строки (Alt+←)")
        self.previous_button.clicked.connect(lambda: self.step_pair(-1))
        self.next_button = QPushButton("→")
        self.next_button.setToolTip("Следующая пара этой строки (Alt+→)")
        self.next_button.clicked.connect(lambda: self.step_pair(1))
        self.all_button = QPushButton("Все варианты")
        self.all_button.clicked.connect(self.show_all_pairs)
        close_button = QPushButton("×")
        close_button.setToolTip("Снять подсветку (Escape)")
        close_button.clicked.connect(self.clear_pair)
        for button in (self.previous_button, self.next_button, self.all_button, close_button):
            pair_layout.addWidget(button)
        inner.addWidget(self.pairbar)
        self.pairbar.hide()
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setObjectName("horizontalSplit")
        self.splitter.setAccessibleName("Горизонтальный разделитель верхнего и нижнего прайса")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(10)
        self.panes = [WorkbookPane(0), WorkbookPane(1)]
        for side, pane in enumerate(self.panes):
            self.splitter.addWidget(pane)
            pane.openRequested.connect(lambda side=side: self.pick_file(side))
            pane.canvas.fileDropped.connect(lambda path, side=side: self.load_file(side, path))
            pane.canvas.matchClicked.connect(lambda index, side=side: self.activate_match(side, index))
        self.splitter.setSizes([420, 420])
        inner.addWidget(self.splitter, 1)
        layout.addLayout(inner, 1)
        self.setCentralWidget(root)
        self.counts = QLabel("ВЕРХНИЙ → НИЖНИЙ")
        self.statusBar().addPermanentWidget(self.counts)
        self.statusBar().showMessage("Откройте два прайса или нажмите «Открыть прайсы-примеры»")

    def _add_shortcuts(self):
        for shortcut, callback in (
            ("Ctrl+1", lambda: self.pick_file(0)), ("Ctrl+2", lambda: self.pick_file(1)),
            ("F5", self.recompare), ("Ctrl+E", self.export_csv),
            ("Alt+Left", lambda: self.step_pair(-1)), ("Alt+Right", lambda: self.step_pair(1)),
            ("Escape", self.clear_pair),
        ):
            action = QAction(self)
            action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            self.addAction(action)

    def _submit(self, function, success, failure):
        task = Task(function)
        self._tasks.add(task)
        task.signals.result.connect(success, Qt.ConnectionType.QueuedConnection)
        task.signals.error.connect(failure, Qt.ConnectionType.QueuedConnection)
        task.signals.finished.connect(lambda task=task: self._task_finished(task), Qt.ConnectionType.QueuedConnection)
        self.progress.show()
        self.pool.start(task)

    def _task_finished(self, task):
        self._tasks.discard(task)
        if not self._tasks:
            self.progress.hide()

    def _show_error(self, message: str):
        self.last_error = message
        self.error_label.setText(message)
        self.error_label.show()
        self.statusBar().showMessage("Не удалось выполнить операцию. Подробности указаны над таблицами.")

    def _clear_error(self):
        self.last_error = ""
        self.error_label.clear()
        self.error_label.hide()

    def _invalidate(self):
        self._generation += 1
        self.debounce.stop()
        if self._match_cancel:
            self._match_cancel.set()
        self.result = None
        self.clear_pair()
        for pane in self.panes:
            pane.canvas.set_matches({})
        self.counts.setText("Совпадения ещё не рассчитаны")
        self._refresh_controls()

    def _refresh_controls(self):
        ready = all(book is not None and bool(book.products) for book in self.books) and not any(self._loading)
        self.compare_button.setEnabled(ready)
        self.export_button.setEnabled(self.result is not None and bool(self.result.pairs) and not any(self._loading))

    def pick_file(self, side: int):
        filename, _ = QFileDialog.getOpenFileName(self, "Открыть верхний прайс" if side == 0 else "Открыть нижний прайс", "", "Книги Excel (*.xls *.xlsx *.xlsm);;Все файлы (*)")
        if filename:
            self.load_file(side, filename)

    def load_examples(self):
        for side, path in enumerate(example_paths()):
            self.load_file(side, path)

    def load_file(self, side: int, filename: str | Path):
        if self._closing or side not in (0, 1):
            return
        path = Path(filename)
        self._clear_error()
        self._load_tokens[side] += 1
        token = self._load_tokens[side]
        if self._load_cancel[side]:
            self._load_cancel[side].set()
        cancel = Event()
        self._load_cancel[side] = cancel
        self._loading[side] = True
        self._invalidate()
        self.panes[side].set_loading(path)
        self.statusBar().showMessage(f"Чтение «{path.name}»…")
        self._submit(lambda: read_workbook(path, cancel),
                     lambda book: self._accept_book(side, token, book),
                     lambda message: self._load_failed(side, token, message))

    def _accept_book(self, side: int, token: int, book: Workbook):
        if self._closing or token != self._load_tokens[side]:
            return
        self._loading[side] = False
        self.books[side] = book
        self.panes[side].set_workbook(book)
        self._refresh_controls()
        self.statusBar().showMessage(f"Открыт «{book.name}»: {len(book.products)} товаров · {len(book.sheets)} листов")
        self.workbookReady.emit(side, book)
        if not any(self._loading):
            self.debounce.start()

    def _load_failed(self, side: int, token: int, message: str):
        if self._closing or token != self._load_tokens[side]:
            return
        self._loading[side] = False
        self.panes[side].restore_title()
        self._show_error(message)
        self._refresh_controls()

    def _threshold_changed(self, _value):
        self._invalidate()
        self._clear_error()
        self.statusBar().showMessage("Порог изменён. Пересчитываем совпадения…")
        self.debounce.start()

    def recompare(self):
        self.debounce.stop()
        if self._closing or any(self._loading) or not all(book is not None and book.products for book in self.books):
            return
        self._invalidate()
        self._clear_error()
        generation = self._generation
        left, right = self.books
        threshold = self.threshold.value()
        cancel = Event()
        self._match_cancel = cancel
        self.statusBar().showMessage(f"Сравнение названий при пороге {threshold} %…")
        self._submit(lambda: compare_names(left.products, right.products, threshold, cancel),
                     lambda result: self._accept_result(generation, result),
                     lambda message: self._comparison_failed(generation, message))

    def _accept_result(self, generation: int, result: MatchResult):
        if self._closing or generation != self._generation:
            return
        self.result = result
        self.panes[0].canvas.set_matches(result.forward)
        self.panes[1].canvas.set_matches(result.backward)
        self.counts.setText(f"С парой: {len(result.forward)} / {len(self.books[0].products)} сверху  ·  {len(result.backward)} / {len(self.books[1].products)} снизу")
        self.statusBar().showMessage(f"Найдено {len(result.pairs):,} пар · порог {result.threshold} % · нажмите зелёную кнопку у строки".replace(",", " "))
        self._refresh_controls()
        self.comparisonReady.emit(result)

    def _comparison_failed(self, generation: int, message: str):
        if not self._closing and generation == self._generation:
            self._show_error(message)
            self._refresh_controls()

    def activate_match(self, side: int, product_index: int):
        if self.result is None:
            return
        mapping = self.result.forward if side == 0 else self.result.backward
        pairs = mapping.get(product_index, [])
        if not pairs:
            return
        self.active_source = side, product_index
        self.active_pairs = pairs
        self.active_position = 0
        self._show_active_pair()

    def _show_active_pair(self):
        if self.active_source is None or not self.active_pairs:
            return
        side, product_index = self.active_source
        pair = self.active_pairs[self.active_position]
        target_index = pair.right if side == 0 else pair.left
        self.panes[side].canvas.select_product(product_index, "source", scroll=False)
        self.panes[1 - side].canvas.select_product(target_index, "target", scroll=True)
        product = self.books[1 - side].products[target_index]
        sheet = self.books[1 - side].sheets[product.sheet]
        direction = "Сверху → вниз" if side == 0 else "Снизу → вверх"
        self.pair_label.setText(f"{direction}  ·  {self.active_position + 1} из {len(self.active_pairs)}  ·  {pair.score:.1f} %  ·  {sheet.name}, строка {product.row + 1}\n{product.name}")
        self.pair_label.setToolTip("Жёлтым отмечена найденная строка, голубым — исходная. Все соседние строки сохранены.")
        self.previous_button.setEnabled(self.active_position > 0)
        self.next_button.setEnabled(self.active_position + 1 < len(self.active_pairs))
        self.all_button.setEnabled(len(self.active_pairs) > 1)
        self.pairbar.show()

    def step_pair(self, direction: int):
        if not self.active_pairs:
            return
        self.active_position = max(0, min(len(self.active_pairs) - 1, self.active_position + direction))
        self._show_active_pair()

    def clear_pair(self):
        self.active_source = None
        self.active_pairs = []
        self.active_position = 0
        self.pairbar.hide()
        for pane in self.panes:
            pane.canvas.clear_selection()

    def show_all_pairs(self):
        if not self.active_source:
            return
        side, _ = self.active_source
        book = self.books[1 - side]
        dialog = QDialog(self)
        dialog.setWindowTitle("Все варианты для выбранной строки")
        dialog.resize(820, 460)
        layout = QVBoxLayout(dialog)
        note = QLabel("Выберите вариант — приложение прокрутит исходную таблицу к этой строке.")
        layout.addWidget(note)
        choices = QListWidget()
        for pair in self.active_pairs:
            product = book.products[pair.right if side == 0 else pair.left]
            prices = " · ".join(f"{title}: {value}" for title, value in product.prices)
            item = QListWidgetItem(f"{pair.score:.1f} %   {product.name}\n{book.sheets[product.sheet].name} · строка {product.row + 1}" + (f"\n{prices}" if prices else ""))
            item.setToolTip(item.text())
            choices.addItem(item)
        choices.setCurrentRow(self.active_position)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Open).setText("Показать в таблице")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        choices.itemDoubleClicked.connect(lambda _: dialog.accept())
        if dialog.exec() == QDialog.DialogCode.Accepted and choices.currentRow() >= 0:
            self.active_position = choices.currentRow()
            self._show_active_pair()

    def export_csv(self):
        if self.result is None or not self.result.pairs:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Сохранить найденные пары", "Сравнение.csv", "CSV (*.csv)")
        if not filename:
            return
        left, right, result = self.books[0], self.books[1], self.result
        self._submit(lambda: save_result(Path(filename), left, right, result),
                     lambda _: self.statusBar().showMessage("Сохранено: " + filename), self._show_error)

    def closeEvent(self, event: QCloseEvent):
        self._closing = True
        self.debounce.stop()
        for cancel in [*self._load_cancel, self._match_cancel]:
            if cancel:
                cancel.set()
        if self.settings:
            self.settings.setValue("threshold", self.threshold.value())
            self.settings.setValue("geometry", self.saveGeometry())
            self.settings.setValue("splitter", self.splitter.sizes())
        self.pool.clear()
        self.pool.waitForDone(10_000)
        event.accept()
