"""Manuál přímo v programu. Text je v ``data/manual/<jazyk>/manual.md`` a dá se číst i na GitHubu."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (
    QImage,
    QKeySequence,
    QShortcut,
    QTextBlock,
    QTextCursor,
    QTextDocument,
    QTextFragment,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..i18n import language, tr
from .fields import mark_invalid

WIDEST = 740         # největší šířka obrázku
FOLDER = Path(__file__).parent.parent / "data" / "manual"


def manual_file(lang: str) -> Path:
    return FOLDER / lang / "manual.md"


class ManualWindow(QDialog):
    """Obsah vlevo, text vpravo, nahoře hledání."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(tr("Manuál"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1160, 780)
        file = manual_file(language())
        self.text = QTextBrowser(openExternalLinks=True)
        self.text.document().setBaseUrl(QUrl.fromLocalFile(str(file)))
        self.text.document().setDocumentMargin(18)
        self.text.setMarkdown(file.read_text(encoding="utf-8"))
        self._space_out()
        self.contents = QListWidget()
        self.contents.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        block = self.text.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() == 2:
                item = QListWidgetItem(block.text())
                item.setData(Qt.ItemDataRole.UserRole, block.position())
                self.contents.addItem(item)
            block = block.next()
        self.contents.currentItemChanged.connect(self._go)
        self.search = QLineEdit(placeholderText=tr("Hledat v manuálu"), clearButtonEnabled=True)
        self.search.returnPressed.connect(self.find_next)
        self.search.textEdited.connect(lambda _t: mark_invalid(self.search, None))
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self, self.search.setFocus)
        split = QSplitter()
        split.addWidget(self.contents)
        split.addWidget(self.text)
        split.setSizes([280, 880])
        split.setStretchFactor(1, 1)
        top = QHBoxLayout()
        top.addWidget(self.search)
        box = QVBoxLayout(self)
        box.addLayout(top)
        box.addWidget(split, 1)
        self.text.moveCursor(QTextCursor.MoveOperation.Start)

    def _space_out(self) -> None:
        """Řádky a tabulky z Markdownu jsou na sobě nalepené."""
        document: QTextDocument = self.text.document()
        for frame in document.rootFrame().childFrames():
            form = frame.frameFormat()
            if hasattr(frame, "rows"):
                form = frame.format()
                form.setCellPadding(5)
                form.setCellSpacing(0)
                form.setBorderCollapse(True)
                form.setTopMargin(4)
                form.setBottomMargin(12)
                frame.setFormat(form)
        block: QTextBlock = document.begin()
        while block.isValid():
            for piece in block.begin():
                if piece.fragment().charFormat().isImageFormat():
                    self._fit(piece.fragment())
            form = block.blockFormat()
            if form.headingLevel():
                form.setTopMargin(20 if form.headingLevel() == 2 else 4)
                form.setBottomMargin(8)
                QTextCursor(block).setBlockFormat(form)
            block = block.next()

    def _fit(self, piece: QTextFragment) -> None:
        """Obrázek širší než text se zmenší."""
        form = piece.charFormat().toImageFormat()
        url = self.text.document().baseUrl().resolved(QUrl(form.name()))
        picture = QImage(url.toLocalFile())
        if picture.width() > WIDEST:
            fine = picture.scaledToWidth(round(WIDEST * self.devicePixelRatioF()),
                                         Qt.TransformationMode.SmoothTransformation)
            self.text.document().addResource(QTextDocument.ResourceType.ImageResource, url, fine)
            form.setWidth(WIDEST)
            form.setHeight(WIDEST * picture.height() / picture.width())
            cursor = QTextCursor(self.text.document())
            cursor.setPosition(piece.position())
            cursor.setPosition(piece.position() + piece.length(), QTextCursor.MoveMode.KeepAnchor)
            cursor.setCharFormat(form)

    def _go(self, item: QListWidgetItem | None, _old=None) -> None:
        if item is None:
            return
        cursor = self.text.textCursor()
        cursor.setPosition(item.data(Qt.ItemDataRole.UserRole))
        self.text.setTextCursor(cursor)
        top = self.text.cursorRect(cursor).top()
        bar = self.text.verticalScrollBar()
        bar.setValue(bar.value() + top - 8)

    def find_next(self) -> bool:
        """Další výskyt hledaného textu; za koncem pokračuje od začátku."""
        what = self.search.text().strip()
        if not what:
            return False
        found = self.text.find(what)
        if not found:
            self.text.moveCursor(QTextCursor.MoveOperation.Start)
            found = self.text.find(what)
        mark_invalid(self.search, None if found else tr("V manuálu to není."))
        return found

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.search.hasFocus():
            return                               # Enter hledá, okno nezavírá
        super().keyPressEvent(e)
