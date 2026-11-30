from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout

from .canvas import WorkbookCanvas


class WorkbookPane(QFrame):
    openRequested = Signal()

    def __init__(self, side: int, parent=None):
        super().__init__(parent)
        self.side = side
        self.setObjectName("pane")
        self.setMinimumHeight(150)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        head = QFrame()
        head.setObjectName("paneHead")
        row = QHBoxLayout(head)
        row.setContentsMargins(10, 8, 10, 8)
        badge = QLabel("01  ВЕРХНИЙ" if side == 0 else "02  НИЖНИЙ")
        badge.setObjectName("paneBadgeA" if side == 0 else "paneBadgeB")
        row.addWidget(badge)
        names = QVBoxLayout()
        names.setSpacing(1)
        self.filename = QLabel("Файл не выбран")
        self.filename.setTextFormat(Qt.TextFormat.PlainText)
        self.filename.setObjectName("filename")
        self.filename.setMinimumWidth(40)
        self.filename.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.info = QLabel("Excel · .xls / .xlsx")
        self.info.setObjectName("fileinfo")
        names.addWidget(self.filename)
        names.addWidget(self.info)
        row.addLayout(names, 1)
        self.sheet_picker = QComboBox()
        self.sheet_picker.setAccessibleName("Перейти к листу верхнего прайса" if side == 0 else "Перейти к листу нижнего прайса")
        self.sheet_picker.addItem("Все листы · переход")
        self.sheet_picker.setMaximumWidth(200)
        self.sheet_picker.setEnabled(False)
        row.addWidget(self.sheet_picker)
        self.scale = QComboBox()
        self.scale.setAccessibleName("Масштаб таблицы")
        for title, value in (("По ширине", None), ("60 %", 0.6), ("75 %", 0.75), ("90 %", 0.9), ("100 %", 1.0), ("125 %", 1.25), ("150 %", 1.5)):
            self.scale.addItem(title, value)
        self.scale.setCurrentIndex(3)
        row.addWidget(self.scale)
        self.open_button = QPushButton("Открыть файл…")
        self.open_button.setToolTip("Ctrl+1" if side == 0 else "Ctrl+2")
        self.open_button.clicked.connect(self.openRequested)
        row.addWidget(self.open_button)
        layout.addWidget(head)
        self.canvas = WorkbookCanvas(side)
        layout.addWidget(self.canvas, 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 6, 0)
        self.foot = QLabel("Нажмите зелёную кнопку у строки, чтобы перейти к её паре в другом прайсе")
        self.foot.setObjectName("paneFoot")
        footer.addWidget(self.foot, 1)
        self.notes = QPushButton("О файле")
        self.notes.setObjectName("quiet")
        self.notes.setVisible(False)
        self.notes.clicked.connect(self.show_notes)
        footer.addWidget(self.notes)
        layout.addLayout(footer)
        self.canvas.openRequested.connect(self.openRequested)
        self.sheet_picker.activated.connect(lambda index: self.canvas.jump_to_sheet(self.sheet_picker.itemData(index)) if index > 0 else None)
        self.scale.currentIndexChanged.connect(lambda index: self.canvas.set_zoom(self.scale.itemData(index)))
        self.canvas.positionChanged.connect(self._position)

    def set_loading(self, path: Path):
        self.filename.setText("Чтение: " + path.name)
        self.info.setText("Загрузка в фоне — интерфейс остаётся доступным")

    def set_workbook(self, book):
        self.filename.setText(book.name)
        self.filename.setToolTip(str(book.path))
        self.info.setText(f"Листов: {len(book.sheets)}  ·  товаров: {len(book.products):,}".replace(",", " "))
        self.canvas.set_workbook(book)
        self.sheet_picker.clear()
        self.sheet_picker.addItem("Все листы · переход", None)
        for index, sheet in enumerate(book.sheets):
            self.sheet_picker.addItem(sheet.name, index)
        self.sheet_picker.setEnabled(len(book.sheets) > 1)
        self.notes.setVisible(bool(book.warnings or book.skipped_sheets))
        self.notes.setText("⚠ О файле" if book.warnings else "О файле")
        self.notes.setToolTip("\n".join(book.warnings + ["Не показаны: " + ", ".join(book.skipped_sheets)] if book.skipped_sheets else book.warnings))

    def restore_title(self):
        book = self.canvas.book
        if book:
            self.filename.setText(book.name)
            self.info.setText(f"Листов: {len(book.sheets)} · товаров: {len(book.products)}")
        else:
            self.filename.setText("Файл не выбран")
            self.info.setText("Excel · .xls / .xlsx")

    def _position(self, sheet_index: int, row: int):
        if self.canvas.book:
            self.foot.setText(f"{self.canvas.book.sheets[sheet_index].name} · строка Excel {row + 1}  |  Ctrl+C — копировать выбранную строку")

    def show_notes(self):
        book = self.canvas.book
        if book:
            text = "\n\n".join(book.warnings)
            if book.skipped_sheets:
                text += "\n\nНе показаны скрытые / пустые листы:\n" + "\n".join(book.skipped_sheets)
            QMessageBox.information(self, "Сведения о книге", text.strip() or "Книга прочитана без предупреждений.")
