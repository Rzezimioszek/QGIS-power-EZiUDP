# -*- coding: utf-8 -*-
"""
Widok wyników: lista kart (lewa strona) + szczegóły wybranego zbioru (prawa strona).

Lista to QListView z modelem i delegatem rysującym karty - działa płynnie także dla
kilkunastu tysięcy rekordów. Szczegóły to zwykłe widżety budowane dla jednego zbioru.
Akcje (dodawanie warstw, walidacja, przybliżanie) wykonuje kontroler - główna klasa wtyczki.
"""
import html
from urllib.parse import quote_plus

from qgis.PyQt.QtCore import (
    Qt, QAbstractListModel, QModelIndex, QSortFilterProxyModel, QRect, QSize, QEvent,
    QSettings, QTimer, QUrl, pyqtSignal
)
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPalette, QDesktopServices
from qgis.PyQt.QtCore import QPoint
from qgis.PyQt.QtWidgets import (
    QLayout, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QListView, QStyledItemDelegate, QStyle,
    QSplitter, QLineEdit, QComboBox, QLabel, QScrollArea, QFrame, QToolButton, QPushButton,
    QMenu, QAbstractItemView, QSizePolicy
)

from .core import ows
from .core.models import CATEGORIES, CATEGORY_LABELS


def _e(cls, scope, name):
    """Enum zgodny z PyQt5 (bez zakresu) i PyQt6 (z zakresem)."""
    holder = getattr(cls, scope, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    return getattr(cls, name)


USER_ROLE = _e(Qt, "ItemDataRole", "UserRole")
DISPLAY_ROLE = _e(Qt, "ItemDataRole", "DisplayRole")
TOOLTIP_ROLE = _e(Qt, "ItemDataRole", "ToolTipRole")
AL_LEFT = _e(Qt, "AlignmentFlag", "AlignLeft")
AL_RIGHT = _e(Qt, "AlignmentFlag", "AlignRight")
AL_VCENTER = _e(Qt, "AlignmentFlag", "AlignVCenter")
AL_CENTER = _e(Qt, "AlignmentFlag", "AlignCenter")
AL_TOP = _e(Qt, "AlignmentFlag", "AlignTop")
ELIDE_RIGHT = _e(Qt, "TextElideMode", "ElideRight")
ST_SELECTED = _e(QStyle, "StateFlag", "State_Selected")
ST_HOVER = _e(QStyle, "StateFlag", "State_MouseOver")
ANTIALIAS = _e(QPainter, "RenderHint", "Antialiasing")
EV_RELEASE = _e(QEvent, "Type", "MouseButtonRelease")
EV_MOVE = _e(QEvent, "Type", "MouseMove")
LEFT_BUTTON = _e(Qt, "MouseButton", "LeftButton")
HORIZONTAL = _e(Qt, "Orientation", "Horizontal")
VERTICAL = _e(Qt, "Orientation", "Vertical")
SCROLL_PER_PIXEL = _e(QAbstractItemView, "ScrollMode", "ScrollPerPixel")
SINGLE_SELECTION = _e(QAbstractItemView, "SelectionMode", "SingleSelection")
CUR_POINTING = _e(Qt, "CursorShape", "PointingHandCursor")
CUR_ARROW = _e(Qt, "CursorShape", "ArrowCursor")
NO_FRAME = _e(QFrame, "Shape", "NoFrame")
H_LINE = _e(QFrame, "Shape", "HLine")
TEXT_SELECTABLE = _e(Qt, "TextInteractionFlag", "TextSelectableByMouse")
TEXT_BROWSER = _e(Qt, "TextInteractionFlag", "TextBrowserInteraction")
INSTANT_POPUP = _e(QToolButton, "ToolButtonPopupMode", "InstantPopup")
ADJUST_MIN_CONTENTS = _e(QComboBox, "SizeAdjustPolicy", "AdjustToMinimumContentsLengthWithIcon")
SCROLLBAR_OFF = _e(Qt, "ScrollBarPolicy", "ScrollBarAlwaysOff")
SP_IGNORED = _e(QSizePolicy, "Policy", "Ignored")
SP_PREFERRED = _e(QSizePolicy, "Policy", "Preferred")
SP_MAXIMUM = _e(QSizePolicy, "Policy", "Maximum")
C_BASE = _e(QPalette, "ColorRole", "Base")
C_TEXT = _e(QPalette, "ColorRole", "Text")
C_MID = _e(QPalette, "ColorRole", "Mid")
C_HIGHLIGHT = _e(QPalette, "ColorRole", "Highlight")
C_ALT = _e(QPalette, "ColorRole", "AlternateBase")
SORT_ASC = _e(Qt, "SortOrder", "AscendingOrder")

KIND_COLORS = {
    "WMS": "#2e7d32", "WMTS": "#00897b", "WFS": "#1565c0", "WCS": "#5e35b1",
    "ATOM": "#e65100", "CSW": "#6d4c41", "SOS": "#c62828", "WPS": "#546e7a",
    "OAPIF": "#0277bd",
}
# stała kolejność chipów na kartach (wyszukiwania, przeglądania, pobierania, pozostałe)
KIND_ORDER = ("CSW", "WMS", "WMTS", "WFS", "OAPIF", "WCS", "ATOM", "SOS", "WPS")
CATEGORY_ICONS = {
    "przegladania": "🗺", "pobierania": "⬇", "wyszukiwania": "🔍",
    "przeksztalcania": "⚙", "uruchamiania": "⚙",
}
CHIP_HEIGHT = 20
TERYT_CHIP = "__TERYT__"


def _pos(event):
    return event.position().toPoint() if hasattr(event, "position") else event.pos()


def _text_width(fm, text):
    return fm.horizontalAdvance(text)  # Qt >= 5.11 (QGIS 3.40+)


class FlowLayout(QLayout):
    """Układ zawijający elementy do kolejnej linii (przykład z dokumentacji Qt)."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        """Wszystkie elementy w jednym wierszu - przy węższym miejscu działa heightForWidth."""
        if not self._items:
            return QSize(0, 0)
        hints = [i.sizeHint() for i in self._items]
        width = sum(h.width() for h in hints) + self._spacing * (len(hints) - 1)
        return QSize(width, max(h.height() for h in hints))

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _do_layout(self, rect, test_only):
        x, y, line_h = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._spacing
            if next_x - self._spacing > rect.right() and line_h > 0:
                x = rect.x()
                y += line_h + self._spacing
                next_x = x + hint.width() + self._spacing
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y()


# ======================================================================
# MODEL
# ======================================================================
class ResultsModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []   # [(Zbior, {typ: liczba}, tekst_do_filtrowania)]

    def set_items(self, zbiory):
        self.beginResetModel()
        self._items = []
        for z in zbiory:
            haystack = " ".join((z.nazwa, z.organ, z.obszar, z.teryt, z.idiip, z.jednostka, z.opis)).lower()
            counts = z.service_counts()
            ordered = sorted(counts.items(),
                             key=lambda kv: KIND_ORDER.index(kv[0]) if kv[0] in KIND_ORDER else 99)
            # lista par, nie słownik - Qt sortowałby klucze słownika alfabetycznie
            self._items.append((z, ordered, haystack))
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._items)

    def data(self, index, role=DISPLAY_ROLE):
        if not index.isValid() or index.row() >= len(self._items):
            return None
        z, counts, _ = self._items[index.row()]
        if role == USER_ROLE:
            return z
        if role == USER_ROLE + 1:
            return counts
        if role == DISPLAY_ROLE:
            return z.nazwa
        if role == TOOLTIP_ROLE:
            return f"{z.nazwa}\n{z.organ}\n{z.idiip}"
        return None

    def item(self, row):
        return self._items[row]

    def kinds(self):
        seen = []
        for _, counts, _ in self._items:
            for k, _n in counts:
                if k not in seen:
                    seen.append(k)
        return sorted(seen, key=lambda k: KIND_ORDER.index(k) if k in KIND_ORDER else 99)


class ResultsFilter(QSortFilterProxyModel):
    SORT_KEYS = ("", "nazwa", "teryt", "organ", "data_dodania")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tokens = []
        self.kind = ""
        self.sort_key = ""

    def set_text(self, text):
        self.tokens = [t for t in text.lower().split() if t]
        self.invalidateFilter()

    def set_kind(self, kind):
        self.kind = kind or ""
        self.invalidateFilter()

    def set_sort_key(self, key):
        self.sort_key = key
        self.invalidate()
        self.sort(0, SORT_ASC)

    def filterAcceptsRow(self, source_row, source_parent):
        z, counts, haystack = self.sourceModel().item(source_row)
        if self.tokens and not all(t in haystack for t in self.tokens):
            return False
        if self.kind == "BRAK":
            return not counts
        if self.kind:
            return any(k == self.kind for k, _n in counts)
        return True

    def lessThan(self, left, right):
        if not self.sort_key:
            return left.row() < right.row()
        a = getattr(self.sourceModel().item(left.row())[0], self.sort_key, "") or ""
        b = getattr(self.sourceModel().item(right.row())[0], self.sort_key, "") or ""
        if self.sort_key == "data_dodania":
            return a > b  # najnowsze pierwsze
        return a.lower() < b.lower()


# ======================================================================
# DELEGAT - KARTA
# ======================================================================
class CardDelegate(QStyledItemDelegate):
    chipClicked = pyqtSignal(QModelIndex, str)   # indeks (proxy), typ usługi albo TERYT_CHIP

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        # szerokość minimalna - QListView rozciąga karty do szerokości widoku;
        # zgłaszanie szerokości widoku powodowało poziome przewijanie i "puchnięcie" listy
        return QSize(120, self._layout(option)["height"])

    def _layout(self, option):
        """Wspólne pozycje dla rysowania i wykrywania kliknięć."""
        bold = QFont(option.font)
        bold.setBold(True)
        line_h = QFontMetrics(bold).height()
        fm_h = QFontMetrics(option.font).height()
        inner = self._inner(option.rect)
        top = inner.top() + 7
        y2 = top + line_h + 2
        chip_y = y2 + fm_h + 5
        height = 3 + 7 + line_h + 2 + fm_h + 5 + CHIP_HEIGHT + 7 + 3
        return {"top": top, "y2": y2, "chip_y": chip_y, "height": height}

    # --------------------------------------------------------- geometria
    @staticmethod
    def _inner(rect):
        return rect.adjusted(6, 3, -6, -3)

    def _chip_font(self, base_font):
        f = QFont(base_font)
        f.setPointSizeF(max(7.0, base_font.pointSizeF() - 1))
        f.setBold(True)
        return f

    def _chips(self, option, index):
        z = index.data(USER_ROLE)
        counts = index.data(USER_ROLE + 1) or []
        fm = QFontMetrics(self._chip_font(option.font))
        inner = self._inner(option.rect)
        x = inner.left() + 10
        y = self._layout(option)["chip_y"]
        items = []
        if z.teryt:
            items.append((TERYT_CHIP, f"📍 {z.teryt}"))
        for kind, n in counts:
            label = ows.kind_label(kind)
            items.append((kind, f"{label} ({n})" if n > 1 else label))
        out = []
        for kind, label in items:
            w = _text_width(fm, label) + 16
            if x + w > inner.right() - 8:
                break
            out.append((QRect(x, y, w, CHIP_HEIGHT), kind, label))
            x += w + 6
        return out

    # --------------------------------------------------------- rysowanie
    def paint(self, painter, option, index):
        z = index.data(USER_ROLE)
        if z is None:
            return
        pal = option.palette
        painter.save()
        painter.setRenderHint(ANTIALIAS)
        inner = self._inner(option.rect)
        selected = bool(option.state & ST_SELECTED)
        hover = bool(option.state & ST_HOVER)

        hl = QColor(pal.color(C_HIGHLIGHT))
        if selected:
            fill = QColor(hl)
            fill.setAlpha(45)
            border = hl
        else:
            fill = pal.color(C_ALT) if hover else pal.color(C_BASE)
            border = pal.color(C_MID)
        painter.setPen(QPen(border, 1.5 if selected else 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(inner, 6, 6)

        text_color = pal.color(C_TEXT)
        muted = QColor(text_color)
        muted.setAlpha(150)
        x = inner.left() + 10
        geo = self._layout(option)
        top = geo["top"]

        # identyfikator po prawej
        small = QFont(option.font)
        small.setPointSizeF(max(7.0, option.font.pointSizeF() - 1))
        fm_small = QFontMetrics(small)
        id_w = _text_width(fm_small, z.idiip) if z.idiip else 0
        if z.idiip:
            painter.setFont(small)
            painter.setPen(muted)
            painter.drawText(QRect(inner.right() - 10 - id_w, top, id_w, fm_small.height()),
                             AL_RIGHT | AL_VCENTER, z.idiip)

        # skrót zbioru (np. EGIB)
        chip_font = self._chip_font(option.font)
        fm_chip = QFontMetrics(chip_font)
        bold = QFont(option.font)
        bold.setBold(True)
        fm_bold = QFontMetrics(bold)
        line_h = fm_bold.height()
        if z.baza and z.baza != "X" and len(z.baza) <= 12:
            bw = _text_width(fm_chip, z.baza) + 12
            badge = QRect(x, top + (line_h - CHIP_HEIGHT + 2) // 2, bw, CHIP_HEIGHT - 2)
            painter.setPen(QPen(hl, 1))
            bfill = QColor(hl)
            bfill.setAlpha(35)
            painter.setBrush(bfill)
            painter.drawRoundedRect(badge, 4, 4)
            painter.setFont(chip_font)
            painter.setPen(text_color)
            painter.drawText(badge, AL_CENTER, z.baza)
            x = badge.right() + 8

        # nazwa
        painter.setFont(bold)
        painter.setPen(text_color)
        name_w = max(20, inner.right() - 18 - id_w - x)
        painter.drawText(QRect(x, top, name_w, line_h), AL_LEFT | AL_VCENTER,
                         fm_bold.elidedText(z.nazwa, ELIDE_RIGHT, name_w))

        # organ · obszar
        painter.setFont(option.font)
        painter.setPen(muted)
        fm = QFontMetrics(option.font)
        second = " · ".join(p for p in (z.organ, z.obszar) if p)
        y2 = geo["y2"]
        w2 = inner.width() - 20
        painter.drawText(QRect(inner.left() + 10, y2, w2, fm.height()), AL_LEFT | AL_VCENTER,
                         fm.elidedText(second, ELIDE_RIGHT, w2))

        # chipy
        painter.setFont(chip_font)
        for rect, kind, label in self._chips(option, index):
            if kind == TERYT_CHIP:
                painter.setPen(QPen(pal.color(C_MID), 1))
                painter.setBrush(pal.color(C_BASE))
                painter.drawRoundedRect(rect, CHIP_HEIGHT // 2, CHIP_HEIGHT // 2)
                painter.setPen(text_color)
            else:
                color = QColor(KIND_COLORS.get(kind, "#607d8b"))
                painter.setPen(QPen(color, 1))
                painter.setBrush(color)
                painter.drawRoundedRect(rect, CHIP_HEIGHT // 2, CHIP_HEIGHT // 2)
                painter.setPen(QColor("#ffffff"))
            painter.drawText(rect, AL_CENTER, label)
        painter.restore()

    # --------------------------------------------------------- kliknięcia
    def editorEvent(self, event, model, option, index):
        etype = event.type()
        if etype in (EV_RELEASE, EV_MOVE):
            pos = _pos(event)
            hit = None
            for rect, kind, _label in self._chips(option, index):
                if rect.contains(pos):
                    hit = kind
                    break
            if etype == EV_MOVE:
                self.view.viewport().setCursor(CUR_POINTING if hit else CUR_ARROW)
                return False
            if hit and event.button() == LEFT_BUTTON:
                self.chipClicked.emit(index, hit)
                return True
        return super().editorEvent(event, model, option, index)


# ======================================================================
# PANEL SZCZEGÓŁÓW
# ======================================================================
def _kind_badge(kind):
    label = QLabel(ows.kind_label(kind))
    color = KIND_COLORS.get(kind, "#607d8b")
    label.setStyleSheet(
        f"QLabel {{ background: {color}; color: white; border-radius: 8px; padding: 1px 8px; font-weight: bold; }}")
    label.setFixedHeight(18)
    return label


class DetailsPanel(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(NO_FRAME)
        self.setHorizontalScrollBarPolicy(SCROLLBAR_OFF)
        self.setObjectName("eziudpDetails")
        self.setMinimumWidth(320)
        self.controller = None
        self._sections = {}
        self._generation = 0
        self.show_empty()

    def show_empty(self, text="Wybierz zbiór z listy, aby zobaczyć jego usługi i szczegóły."):
        self._generation += 1
        self._sections = {}
        label = QLabel(text)
        label.setAlignment(AL_CENTER)
        label.setWordWrap(True)
        label.setStyleSheet("color: gray; padding: 24px;")
        self.setWidget(label)

    # --------------------------------------------------------------
    def set_zbior(self, z, url=""):
        self._generation += 1
        self._sections = {}
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        self._add_header(lay, z)
        links = self._link_buttons(z, url)
        if links is not None:
            lay.addWidget(links)
        if not self._add_service_sections(lay, z):
            lay.addWidget(self._separator())
            none = QLabel("Brak adresów usług w ewidencji dla tego zbioru.")
            none.setStyleSheet("color: gray;")
            lay.addWidget(none)
        lay.addWidget(self._separator())
        lay.addWidget(self._metadata_section(z))
        lay.addStretch()
        self.setWidget(content)

    def _add_header(self, lay, z):
        c = self.controller
        title = QLabel(f"<span style='font-size:11pt; font-weight:600'>{html.escape(z.nazwa)}</span>")
        title.setWordWrap(True)
        title.setTextInteractionFlags(TEXT_SELECTABLE)
        title.setMinimumWidth(80)
        lay.addWidget(title)

        sub = QLabel(html.escape(" · ".join(p for p in (z.organ, z.obszar) if p)))
        sub.setWordWrap(True)
        sub.setTextInteractionFlags(TEXT_SELECTABLE)
        sub.setStyleSheet("color: gray;")
        lay.addWidget(sub)

        head = QHBoxLayout()
        if z.idiip:
            ident = QLabel(f"<code>{html.escape(z.idiip)}</code>")
            ident.setTextInteractionFlags(TEXT_SELECTABLE)
            head.addWidget(ident)
        if z.teryt:
            btn_teryt = QPushButton(f"📍 {z.teryt}")
            btn_teryt.setToolTip("Przybliż do jednostki")
            btn_teryt.clicked.connect(lambda _=False, t=z.teryt: c and c.zoom_to(t))
            head.addWidget(btn_teryt)
        head.addStretch()
        lay.addLayout(head)

    @staticmethod
    def _links_for(z, url):
        links = []
        if z.inspect_url:
            label, tip = {"wbudowane": ("📃 Otwórz adres usługi", "Adres usługi w przeglądarce"),
                          "gugik": ("📃 Wykaz usług Geoportalu", "Wykaz usług na stronie geoportal.gov.pl")}.get(
                z.zrodlo, ("📃 Karta zbioru w EZiUDP", "Strona zbioru w ewidencji EZiUDP"))
            links.append((label, z.inspect_url, tip))
        if z.organ and z.zrodlo != "gugik":
            organ_q = quote_plus(z.organ)
            links.append(("🏛 Zbiory organu", f"https://integracja.gugik.gov.pl/eziudp/index.php?nazwa={organ_q}",
                          "Wszystkie zbiory tego organu na stronie EZiUDP"))
            links.append(("🔎 Google: organ", f"https://www.google.com/search?q={organ_q}",
                          "Wyszukaj organ w Google (np. kontakt do ośrodka dokumentacji)"))
        if url and url.startswith("http") and z.zrodlo != "gugik":
            links.append(("{ } Zapytanie API", url, "Odpowiedź API EZiUDP dla bieżącego wyszukiwania"))
        return links

    def _link_buttons(self, z, url):
        links = self._links_for(z, url)
        if not links:
            return None
        flow_box = QWidget()
        flow_box.setSizePolicy(SP_PREFERRED, SP_MAXIMUM)
        flow = FlowLayout(flow_box, spacing=6)
        for text, link, tip in links:
            b = QPushButton(text)
            b.setObjectName("linkButton")
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, u=link: QDesktopServices.openUrl(QUrl(u)))
            flow.addWidget(b)
        return flow_box

    def _add_service_sections(self, lay, z):
        """Sekcje usług wg kategorii. Zwraca True, jeśli zbiór ma jakiekolwiek usługi."""
        any_service = False
        for cat in CATEGORIES:
            refs = z.services(cat)
            if not refs:
                continue
            any_service = True
            kinds = list(dict.fromkeys(ows.kind_label(r.kind) for r in refs))
            lay.addWidget(self._separator())
            header = QLabel(f"{CATEGORY_ICONS.get(cat, '')} <b>{CATEGORY_LABELS[cat]}</b> "
                            f"<span style='color:gray'>({' / '.join(kinds)})</span>")
            lay.addWidget(header)
            for ref in refs:
                self._sections.setdefault(ref.kind, header)
                lay.addWidget(self._service_row(z, ref))
            if cat == "wyszukiwania" and z.idiip.startswith("PL.") and self.controller is not None:
                lay.addWidget(self._csw_block(z, [r for r in refs if r.kind == "CSW"]))
        return any_service

    def _service_row(self, z, ref):
        c = self.controller
        record_id = z.idiip if z.idiip.startswith("PL.") else ""
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(14, 0, 0, 0)
        h.addWidget(_kind_badge(ref.kind))
        url_label = QLabel(html.escape(ows.short_url(ref.url, 70)))
        url_label.setToolTip(ref.url)
        url_label.setMinimumWidth(40)
        url_label.setSizePolicy(SP_IGNORED, SP_PREFERRED)  # zwęża się zamiast wypychać przyciski
        url_label.setTextInteractionFlags(TEXT_SELECTABLE)
        h.addWidget(url_label, 1)

        if ref.kind in ows.ADDABLE_KINDS:
            add = QPushButton("Dodaj")
            add.setToolTip(f"Wybierz warstwy {ref.kind} i dodaj do projektu")
            add.clicked.connect(lambda _=False, r=ref: c and c.add_layers(r))
            h.addWidget(add)
        if ref.kind == "WMS":
            prev = QToolButton()
            prev.setText("🌐")
            prev.setToolTip("Podgląd w Geoportalu")
            prev.clicked.connect(lambda _=False, r=ref: c and c.open_geoportal_preview(z.teryt, r.url))
            h.addWidget(prev)
        if ref.kind == "CSW":
            csw = QPushButton("Wyszukiwarka CSW")
            csw.setToolTip("Otwórz wyszukiwarkę metadanych CSW GUGiK"
                           + (f" dla zbioru {record_id}" if record_id else ""))
            csw.clicked.connect(lambda _=False, u=ows.csw_browser_url(ref.url, record_id):
                                QDesktopServices.openUrl(QUrl(u)))
            h.addWidget(csw)
        elif ref.kind in ("ATOM", "SOS"):
            browse = QPushButton("Przeglądaj")
            browse.setToolTip("Zbiory i pliki do pobrania" if ref.kind == "ATOM"
                              else "Oferty i stacje pomiarowe usługi SOS")
            browse.clicked.connect(lambda _=False, r=ref: c and (c.open_atom(r) if r.kind == "ATOM" else c.open_sos(r)))
            h.addWidget(browse)
        elif ref.kind not in ows.ADDABLE_KINDS:
            gc = QPushButton("GetCapabilities")
            gc.setToolTip("Otwórz dokument GetCapabilities w przeglądarce")
            gc.clicked.connect(lambda _=False, u=ows.capabilities_url(ref): QDesktopServices.openUrl(QUrl(u)))
            h.addWidget(gc)

        if ref.kind in ("WMS", "WMTS", "WFS", "WCS", "CSW"):
            info = QToolButton()
            info.setText("ℹ")
            info.setToolTip("Informacje o usłudze: co obsługuje (stronicowanie, filtry, GetFeatureInfo, "
                            "formaty, limity…) i dostęp z przeglądarki (CORS)")
            info.clicked.connect(lambda _=False, r=ref: c and c.open_service_info(r))
            h.addWidget(info)

        more = QToolButton()
        more.setText("⋯")
        more.setToolTip("Więcej: kopiowanie adresów, zapis połączenia w QGIS, walidator…")
        more.setPopupMode(INSTANT_POPUP)
        menu = QMenu(more)
        if c is not None:
            c._fill_service_menu(menu, ref, z.teryt, z.baza, record_id, zbior=z)
        more.setMenu(menu)
        h.addWidget(more)
        return row

    def _csw_block(self, z, csw_refs):
        """Metadane zbioru z CSW - pobierane na żądanie (bez zapytań przy samym przeglądaniu)."""
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 2, 0, 2)
        if not csw_refs:
            return box
        button = QPushButton(f"📄 Pobierz metadane zbioru {z.idiip} z CSW")
        button.setObjectName("linkButton")
        v.addWidget(button)
        generation = self._generation

        def show(html_text):
            if generation != self._generation:
                return  # w międzyczasie wybrano inny zbiór
            label = QLabel(html_text)
            label.setWordWrap(True)
            label.setOpenExternalLinks(True)
            label.setTextInteractionFlags(TEXT_BROWSER)
            button.hide()
            v.addWidget(label)

        def fetch():
            button.setEnabled(False)
            button.setText("Pobieranie metadanych…")
            self.controller.fetch_csw_metadata(csw_refs[0], z.idiip, show)

        button.clicked.connect(fetch)
        return box

    def _metadata_section(self, z):
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        toggle = QToolButton()
        toggle.setCheckable(True)
        toggle.setObjectName("sectionToggle")
        expanded = QSettings().value("Power_EZiUDP/details_expanded", False, type=bool)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(14, 2, 0, 2)

        tematy = []
        for i, kod in enumerate(z.kody):
            nazwa = z.tematy[i] if i < len(z.tematy) else ""
            tematy.append(f"{kod} – {nazwa}" if nazwa else kod)
        if not z.kody and z.tematy:
            tematy = list(z.tematy)
        rows = [
            ("Opis", z.opis), ("Miejsce w wykazie", z.obszar if z.zrodlo == "gugik" else ""),
            ("Numer w ewidencji", z.numer), ("Jednostka", z.jednostka), ("REGON", z.regon),
            ("Tematy INSPIRE", "\n".join(tematy)), ("Podstawa prawna", z.przepis),
            ("Data zgłoszenia", z.data_zgloszenia), ("Data dodania", z.data_dodania),
            ("Źródło danych", {"api": "API EZiUDP (online)", "offline": "baza offline (backup)",
                               "wbudowane": "Krajowa Integracja (lista wtyczki)",
                               "gugik": "Wykaz usług Geoportalu Krajowego (GUGiK)"}.get(z.zrodlo, z.zrodlo)),
        ]
        r = 0
        for label, value in rows:
            if not value:
                continue
            key = QLabel(f"<span style='color:gray'>{label}:</span>")
            key.setAlignment(AL_TOP | AL_LEFT)
            val = QLabel(html.escape(value).replace("\n", "<br>"))
            val.setWordWrap(True)
            val.setTextInteractionFlags(TEXT_SELECTABLE)
            grid.addWidget(key, r, 0)
            grid.addWidget(val, r, 1)
            r += 1
        grid.setColumnStretch(1, 1)

        def apply(checked):
            toggle.setText(("▾ " if checked else "▸ ") + "Szczegóły zbioru")
            body.setVisible(checked)
            QSettings().setValue("Power_EZiUDP/details_expanded", checked)

        toggle.toggled.connect(apply)
        toggle.setChecked(expanded)
        apply(expanded)
        v.addWidget(toggle)
        v.addWidget(body)
        return box

    @staticmethod
    def _separator():
        line = QFrame()
        line.setFrameShape(H_LINE)
        line.setStyleSheet("color: rgba(128,128,128,80);")
        return line

    def scroll_to_kind(self, kind):
        widget = self._sections.get(kind)
        if widget is not None:
            QTimer.singleShot(0, lambda: self.ensureWidgetVisible(widget, 0, 30))


# ======================================================================
# WIDOK ZŁOŻONY
# ======================================================================
class ResultsView(QWidget):
    NARROW_WIDTH = 760
    SORT_LABELS = ("Kolejność z ewidencji", "Nazwa", "TERYT", "Organ", "Najnowsze")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.controller = None
        self._url = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        bar = QHBoxLayout()
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filtruj wyniki: nazwa, organ, obszar, TERYT, identyfikator…")
        self.filter_edit.setClearButtonEnabled(True)
        self.kind_combo = QComboBox()
        self.kind_combo.setToolTip("Pokaż tylko zbiory z usługą danego typu")
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(self.SORT_LABELS)
        self.sort_combo.setToolTip("Sortowanie listy")
        for combo in (self.kind_combo, self.sort_combo):
            combo.setSizeAdjustPolicy(ADJUST_MIN_CONTENTS)
            combo.setMinimumContentsLength(9)
        self.filter_edit.setMinimumWidth(120)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet("color: gray;")
        bar.addWidget(self.filter_edit, 1)
        bar.addWidget(self.kind_combo)
        bar.addWidget(self.sort_combo)
        bar.addWidget(self.count_label)
        root.addLayout(bar)

        self.model = ResultsModel(self)
        self.proxy = ResultsFilter(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setDynamicSortFilter(False)

        self.list_view = QListView()
        self.list_view.setModel(self.proxy)
        self.delegate = CardDelegate(self.list_view)
        self.list_view.setItemDelegate(self.delegate)
        self.list_view.setUniformItemSizes(True)
        self.list_view.setVerticalScrollMode(SCROLL_PER_PIXEL)
        self.list_view.setSelectionMode(SINGLE_SELECTION)
        self.list_view.setMouseTracking(True)
        self.list_view.setFrameShape(NO_FRAME)
        self.list_view.setSpacing(0)
        self.list_view.setHorizontalScrollBarPolicy(SCROLLBAR_OFF)
        self.list_view.setMinimumWidth(260)

        self.details = DetailsPanel()

        self.splitter = QSplitter(HORIZONTAL)
        self.splitter.addWidget(self.list_view)
        self.splitter.addWidget(self.details)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        root.addWidget(self.splitter, 1)

        self.filter_edit.textChanged.connect(self._on_filter_text)
        self.kind_combo.currentIndexChanged.connect(self._on_kind)
        self.sort_combo.currentIndexChanged.connect(self._on_sort)
        self.list_view.selectionModel().currentChanged.connect(self._on_current)
        self.delegate.chipClicked.connect(self._on_chip)
        self.splitter.splitterMoved.connect(self._save_splitter)
        self._restore_splitter()
        self._fill_kind_combo([])
        self._update_count()

    # ---------------------------------------------------------- API
    def set_controller(self, controller):
        self.controller = controller
        self.details.controller = controller

    def set_results(self, zbiory, url="", source=""):
        self._url = url
        self.model.set_items(zbiory)
        self._fill_kind_combo(self.model.kinds())
        self.proxy.set_sort_key(ResultsFilter.SORT_KEYS[self.sort_combo.currentIndex()])
        self.details.show_empty()
        self._update_count()
        if self.proxy.rowCount() == 1:
            self.list_view.setCurrentIndex(self.proxy.index(0, 0))

    def clear(self):
        self.set_results([])

    # ---------------------------------------------------------- zdarzenia
    def _fill_kind_combo(self, kinds):
        current = self.kind_combo.currentData()
        self.kind_combo.blockSignals(True)
        self.kind_combo.clear()
        self.kind_combo.addItem("Wszystkie usługi", "")
        for k in kinds:
            self.kind_combo.addItem(ows.kind_label(k), k)
        self.kind_combo.addItem("Bez usług", "BRAK")
        idx = self.kind_combo.findData(current)
        self.kind_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.kind_combo.blockSignals(False)
        self.proxy.set_kind(self.kind_combo.currentData())

    def _on_filter_text(self, text):
        self.proxy.set_text(text)
        self._update_count()

    def _on_kind(self, _i):
        self.proxy.set_kind(self.kind_combo.currentData())
        self._update_count()

    def _on_sort(self, i):
        self.proxy.set_sort_key(ResultsFilter.SORT_KEYS[i])

    def _on_current(self, current, _previous):
        z = current.data(USER_ROLE) if current.isValid() else None
        if z is None:
            self.details.show_empty()
        else:
            self.details.set_zbior(z, self._url)

    def _on_chip(self, index, kind):
        z = index.data(USER_ROLE)
        if kind == TERYT_CHIP:
            if self.controller is not None and z is not None:
                self.controller.zoom_to(z.teryt)
            return
        if self.list_view.currentIndex() != index:
            self.list_view.setCurrentIndex(index)
        self.details.scroll_to_kind(kind)

    def _update_count(self):
        shown, total = self.proxy.rowCount(), self.model.rowCount()
        self.count_label.setText(f"{shown}" if shown == total else f"{shown} / {total}")

    # ---------------------------------------------------------- układ
    def resizeEvent(self, event):
        super().resizeEvent(event)
        orientation = VERTICAL if self.width() < self.NARROW_WIDTH else HORIZONTAL
        if self.splitter.orientation() != orientation:
            self.splitter.setOrientation(orientation)

    SPLITTER_KEY = "Power_EZiUDP/results_splitter_v2"

    def _save_splitter(self, *_args):
        QSettings().setValue(self.SPLITTER_KEY, self.splitter.saveState())

    def _restore_splitter(self):
        """Zapisany podział albo domyślnie pół na pół."""
        state = QSettings().value(self.SPLITTER_KEY)
        restored = False
        if state is not None:
            try:
                restored = bool(self.splitter.restoreState(state))
            except Exception:
                restored = False
        if not restored:
            self.splitter.setSizes([500, 500])
