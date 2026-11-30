"""A virtual workbook canvas: only visible rows and photos are painted.

Unlike a global QTableWidget, each sheet can keep its original column widths,
merged ranges, and floating image anchors in a single scrollable document.
"""
from __future__ import annotations

from collections import OrderedDict
import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QFrame, QToolTip

from ..domain import CellStyle, Workbook, display_value
from ..layout import COLUMN_HEADER, GUTTER, NUMBER_WIDTH, SHEET_TITLE, WorkbookGeometry, column_letter


class WorkbookCanvas(QAbstractScrollArea):
    matchClicked = Signal(int)
    fileDropped = Signal(str)
    openRequested = Signal()
    positionChanged = Signal(int, int)

    def __init__(self, side: int, parent=None):
        super().__init__(parent)
        self.side = side
        self.book: Workbook | None = None
        self.geometry_model: WorkbookGeometry | None = None
        self.zoom = 0.9
        self.fit_mode = False
        self.matches = {}
        self.product_by_row = {}
        self.selected: tuple[int, int] | None = None
        self.selection_kind = "target"
        self._buttons = []
        self._pixmaps: OrderedDict[tuple[int, int], QPixmap] = OrderedDict()
        self._fonts = {}
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().setSingleStep(42)
        self.horizontalScrollBar().setSingleStep(48)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda _: self.viewport().update())
        self.setAccessibleName("Верхняя таблица" if side == 0 else "Нижняя таблица")

    def sizeHint(self):
        return QSize(1100, 300)

    def set_workbook(self, book: Workbook):
        self.book = book
        self.geometry_model = WorkbookGeometry(book)
        self.product_by_row = {(p.sheet, p.row): i for i, p in enumerate(book.products)}
        self.matches = {}
        self.selected = None
        self._pixmaps.clear()
        self._fonts.clear()
        self._update_ranges()
        self.verticalScrollBar().setValue(0)
        self.horizontalScrollBar().setValue(0)
        self.viewport().update()

    def set_matches(self, matches):
        self.matches = matches
        self.viewport().update()

    def set_zoom(self, zoom: float | None):
        self.fit_mode = zoom is None
        self.zoom = zoom if zoom is not None else self._fit_zoom()
        self.zoom = min(1.75, max(0.25, self.zoom))
        self._update_ranges()
        self.viewport().update()

    def _fit_zoom(self):
        if self.geometry_model is None or not self.geometry_model.width:
            return 0.9
        return min(1.0, max(0.25, (self.viewport().width() - GUTTER - 4) / self.geometry_model.width))

    def _update_ranges(self):
        if self.geometry_model is None:
            return
        if self.fit_mode:
            self.zoom = self._fit_zoom()
        width = math.ceil(self.geometry_model.width * self.zoom)
        height = math.ceil(self.geometry_model.height * self.zoom)
        self.verticalScrollBar().setRange(0, max(0, height - self.viewport().height()))
        self.verticalScrollBar().setPageStep(self.viewport().height())
        self.horizontalScrollBar().setRange(0, max(0, width - self.viewport().width() + GUTTER))
        self.horizontalScrollBar().setPageStep(max(50, self.viewport().width() - GUTTER))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_ranges()

    def _scrolled(self, _value):
        self.viewport().update()
        if self.geometry_model:
            sheet = self.geometry_model.sheet_at(self.verticalScrollBar().value() / self.zoom)
            if sheet:
                rows = sheet.visible_rows(self.verticalScrollBar().value() / self.zoom, (self.verticalScrollBar().value() + self.viewport().height()) / self.zoom)
                self.positionChanged.emit(sheet.index, rows[0] if rows else 0)

    def jump_to_sheet(self, sheet_index: int):
        if self.geometry_model and 0 <= sheet_index < len(self.geometry_model.sheets):
            self.verticalScrollBar().setValue(round(self.geometry_model.sheets[sheet_index].top * self.zoom))

    def select_product(self, index: int, kind: str = "target", scroll: bool = True):
        if self.book is None or not 0 <= index < len(self.book.products):
            return
        product = self.book.products[index]
        self.selected = product.sheet, product.row
        self.selection_kind = kind
        if scroll:
            rect = self.geometry_model.sheets[product.sheet].row_rect(product.row)
            if rect:
                # Center, don't filter: neighbors stay in the same original table.
                self.verticalScrollBar().setValue(round((rect[1] + rect[3] / 2) * self.zoom - self.viewport().height() / 2))
        self.viewport().update()

    def clear_selection(self):
        self.selected = None
        self.viewport().update()

    def button_rect(self, product_index: int) -> QRectF | None:
        if not self.book or product_index not in self.matches:
            return None
        product = self.book.products[product_index]
        rect = self.geometry_model.sheets[product.sheet].row_rect(product.row)
        if not rect:
            return None
        y, h = rect[1] * self.zoom - self.verticalScrollBar().value(), rect[3] * self.zoom
        height = min(24.0, max(12.0, h - 3))
        return QRectF(NUMBER_WIDTH + 5, y + (h - height) / 2, GUTTER - NUMBER_WIDTH - 10, height)

    def _font(self, style_id: int):
        if style_id not in self._fonts:
            style = self.book.styles[style_id] if style_id < len(self.book.styles) else CellStyle()
            font = QFont(style.family)
            font.setPointSizeF(style.size)
            font.setBold(style.bold)
            font.setItalic(style.italic)
            font.setUnderline(style.underline)
            self._fonts[style_id] = font
        return self._fonts[style_id]

    def _paint_cell(self, painter, geometry, row, col, seen):
        sheet = geometry.sheet
        merge = sheet.merge_map.get((row, col))
        key = (merge.top, merge.left) if merge else (row, col)
        if key in seen:
            return
        seen.add(key)
        raw_rect = geometry.cell_rect(row, col, merge)
        if raw_rect is None:
            return
        rect = QRectF(*raw_rect)
        if rect.right() * self.zoom < self.horizontalScrollBar().value() or rect.left() * self.zoom > self.horizontalScrollBar().value() + self.viewport().width():
            return
        cell = sheet.cell(*key)
        style = self.book.styles[cell.style] if cell.style < len(self.book.styles) else CellStyle()
        painter.fillRect(rect, QColor(style.background))
        painter.setPen(QPen(QColor("#e1e5eb"), 0.65))
        painter.drawRect(rect)
        for border, start, end in zip(style.borders,
            (rect.topLeft(), rect.topLeft(), rect.topRight(), rect.bottomLeft()),
            (rect.bottomLeft(), rect.topRight(), rect.bottomRight(), rect.bottomRight())):
            if border:
                pen = QPen(QColor(border.color), 2 if border.kind in ("medium", "thick", "double") else 0.9)
                if border.kind in ("dashed", "dotted", "dashDot", "dashDotDot"):
                    pen.setStyle(Qt.PenStyle.DashLine if border.kind != "dotted" else Qt.PenStyle.DotLine)
                painter.setPen(pen)
                painter.drawLine(start, end)
        text = display_value(cell, self.book.styles)
        if text:
            painter.save()
            painter.setClipRect(rect.adjusted(1, 1, -1, -1), Qt.ClipOperation.IntersectClip)
            painter.setFont(self._font(cell.style))
            painter.setPen(QColor(style.foreground))
            flags = Qt.AlignmentFlag.AlignLeft
            if style.horizontal in ("center", "centerContinuous"):
                flags = Qt.AlignmentFlag.AlignHCenter
            elif style.horizontal == "right" or (style.horizontal == "general" and isinstance(cell.value, (int, float))):
                flags = Qt.AlignmentFlag.AlignRight
            flags |= {"top": Qt.AlignmentFlag.AlignTop, "bottom": Qt.AlignmentFlag.AlignBottom}.get(style.vertical, Qt.AlignmentFlag.AlignVCenter)
            flags |= Qt.TextFlag.TextWordWrap if style.wrap else Qt.TextFlag.TextSingleLine
            painter.drawText(rect.adjusted(4, 1, -4, -1), int(flags), text)
            painter.restore()

    def _paint_pictures(self, painter, geometry, top, bottom):
        for picture_index, picture in enumerate(geometry.sheet.pictures):
            raw_rect = geometry.cell_rect(picture.row, picture.col)
            if raw_rect is None:
                continue
            rect = QRectF(raw_rect[0] + picture.x, raw_rect[1] + picture.y, picture.width, picture.height)
            if rect.bottom() < top or rect.top() > bottom:
                continue
            key = geometry.index, picture_index
            pixmap = self._pixmaps.get(key)
            if pixmap is None:
                pixmap = QPixmap()
                pixmap.loadFromData(picture.data)
                self._pixmaps[key] = pixmap
                while len(self._pixmaps) > 96:
                    self._pixmaps.popitem(last=False)
            else:
                self._pixmaps.move_to_end(key)
            if not pixmap.isNull():
                fitted = pixmap.size().scaled(QSize(max(1, round(rect.width())), max(1, round(rect.height()))), Qt.AspectRatioMode.KeepAspectRatio)
                destination = QRectF(rect.x() + (rect.width() - fitted.width()) / 2, rect.y() + (rect.height() - fitted.height()) / 2, fitted.width(), fitted.height())
                painter.drawPixmap(destination, pixmap, QRectF(pixmap.rect()))

    def paintEvent(self, _event):
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.viewport().rect(), QColor("#f8fafc"))
        self._buttons = []
        if self.book is None:
            self._paint_empty(painter)
            return
        offset = self.verticalScrollBar().value()
        top, bottom = offset / self.zoom, (offset + self.viewport().height()) / self.zoom
        visible = [g for g in self.geometry_model.sheets if g.top <= bottom and g.top + g.height >= top]
        painter.save()
        painter.setClipRect(QRectF(GUTTER, 0, max(0, self.viewport().width() - GUTTER), self.viewport().height()))
        painter.translate(GUTTER - self.horizontalScrollBar().value(), -offset)
        painter.scale(self.zoom, self.zoom)
        for geometry in visible:
            painter.fillRect(QRectF(0, geometry.top, max(geometry.width, self.viewport().width() / self.zoom), SHEET_TITLE), QColor("#eaf0f6"))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
            painter.setPen(QColor("#486079"))
            painter.drawText(QRectF(10, geometry.top, max(600, geometry.width - 20), SHEET_TITLE), Qt.AlignmentFlag.AlignVCenter, geometry.sheet.name)
            painter.setFont(QFont("Segoe UI", 8))
            for i, col in enumerate(geometry.columns):
                rect = QRectF(geometry.col_lefts[i], geometry.top + SHEET_TITLE, geometry.col_lefts[i + 1] - geometry.col_lefts[i], COLUMN_HEADER)
                painter.fillRect(rect, QColor("#f1f5f9"))
                painter.setPen(QPen(QColor("#d3dce7"), 0.8))
                painter.drawRect(rect)
                painter.setPen(QColor("#8492a4"))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, column_letter(col))
            seen = set()
            rows = geometry.visible_rows(top, bottom)
            for row in rows:
                for col in geometry.columns:
                    self._paint_cell(painter, geometry, row, col, seen)
            self._paint_pictures(painter, geometry, top, bottom)
            if self.selected and self.selected[0] == geometry.index:
                rect = geometry.row_rect(self.selected[1])
                if rect:
                    target = self.selection_kind == "target"
                    painter.fillRect(QRectF(*rect), QColor(255, 211, 74, 75) if target else QColor(76, 144, 233, 42))
                    painter.setPen(QPen(QColor("#e7ac20" if target else "#5b98dc"), 2))
                    painter.drawRect(QRectF(*rect).adjusted(1, 1, -1, -1))
        painter.restore()
        # Fixed, readable row numbers and match controls, independent of horizontal scroll.
        painter.fillRect(QRectF(0, 0, GUTTER, self.viewport().height()), QColor("#f5f8fb"))
        painter.setPen(QColor("#dbe3ed"))
        painter.drawLine(GUTTER - 1, 0, GUTTER - 1, self.viewport().height())
        for geometry in visible:
            for row in geometry.visible_rows(top, bottom):
                rect = geometry.row_rect(row)
                y, h = rect[1] * self.zoom - offset, rect[3] * self.zoom
                if self.selected == (geometry.index, row):
                    painter.fillRect(QRectF(0, y, GUTTER, h), QColor("#fff0bb" if self.selection_kind == "target" else "#dceafc"))
                painter.setFont(QFont("Segoe UI", 8))
                painter.setPen(QColor("#99a6b6"))
                painter.drawText(QRectF(0, y, NUMBER_WIDTH - 5, h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(row + 1))
                product_index = self.product_by_row.get((geometry.index, row))
                matches = self.matches.get(product_index)
                if matches:
                    button = self.button_rect(product_index)
                    self._buttons.append((button, product_index))
                    painter.setPen(QPen(QColor("#b5d9c9"), 1))
                    painter.setBrush(QColor("#e6f4ec"))
                    painter.drawRoundedRect(button, 5, 5)
                    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
                    painter.setPen(QColor("#216c50"))
                    label = f"{'↓' if self.side == 0 else '↑'} {len(matches)} · {matches[0].score:.0f}%"
                    painter.drawText(button, Qt.AlignmentFlag.AlignCenter, label)
        painter.end()

    def _paint_empty(self, painter):
        rect = self.viewport().rect()
        center = rect.center()
        painter.setPen(QColor("#355771"))
        painter.setFont(QFont("Segoe UI", 15, QFont.Weight.DemiBold))
        painter.drawText(QRectF(0, center.y() - 36, rect.width(), 32), Qt.AlignmentFlag.AlignCenter, "Первый прайс — сверху" if self.side == 0 else "Второй прайс — снизу")
        painter.setPen(QColor("#8b9bae"))
        painter.setFont(QFont("Segoe UI", 10))
        painter.drawText(QRectF(0, center.y() + 1, rect.width(), 28), Qt.AlignmentFlag.AlignCenter, "Откройте или перетащите сюда файл .xls / .xlsx")
        painter.drawText(QRectF(0, center.y() + 30, rect.width(), 24), Qt.AlignmentFlag.AlignCenter, "Все листы появятся в одной прокручиваемой таблице")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            if self.book is None:
                self.openRequested.emit()
                return
            for rect, product_index in self._buttons:
                if rect.contains(event.position()):
                    self.matchClicked.emit(product_index)
                    return
            y = (event.position().y() + self.verticalScrollBar().value()) / self.zoom
            geometry = self.geometry_model.sheet_at(y)
            rows = geometry.visible_rows(y, y) if geometry else []
            if rows:
                self.selected = geometry.index, rows[0]
                self.viewport().update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        over = any(rect.contains(event.position()) for rect, _ in self._buttons)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over or self.book is None else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            for rect, product_index in self._buttons:
                if rect.contains(QPointF(event.pos())):
                    product = self.book.products[product_index]
                    QToolTip.showText(event.globalPos(), f"{product.name}\nПоказать лучшую пару в {'нижнем' if self.side == 0 else 'верхнем'} прайсе. Все варианты — на панели переходов.", self.viewport())
                    return True
        return super().viewportEvent(event)

    def keyPressEvent(self, event):
        if self.book and self.selected:
            sheet_index, row = self.selected
            product_index = self.product_by_row.get(self.selected)
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and product_index in self.matches:
                self.matchClicked.emit(product_index)
                return
            if event.matches(QKeySequence.StandardKey.Copy):
                geometry = self.geometry_model.sheets[sheet_index]
                QApplication.clipboard().setText("\t".join(display_value(geometry.sheet.cell(row, c, merged=True), self.book.styles) for c in geometry.columns))
                return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.fileDropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
