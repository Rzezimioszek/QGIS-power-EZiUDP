# -*- coding: utf-8 -*-
"""
Panel wyszukiwania dopasowujący układ do szerokości doku.

Szeroko (dok poziomy):            Wąsko (dok pionowy):
[TERYT/nazwa][rodzaj][Szukaj]…    [TERYT/nazwa                ]
[organ][fraza][adres][KI]…        [rodzaj      ][Szukaj][📍][🧹]
                                  [Filtry ▸]   [KI][GUGiK]
                                  (organ / fraza / adres - po rozwinięciu)

Używa istniejących widżetów z pliku .ui (te same nazwy obiektów), więc logika
wtyczki się nie zmienia.
"""
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QToolButton, QSizePolicy


def _e(cls, scope, name):
    holder = getattr(cls, scope, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    return getattr(cls, name)


SP_EXPANDING = _e(QSizePolicy, "Policy", "Expanding")
SP_PREFERRED = _e(QSizePolicy, "Policy", "Preferred")
SP_FIXED = _e(QSizePolicy, "Policy", "Fixed")
SP_IGNORED = _e(QSizePolicy, "Policy", "Ignored")
AL_LEFT_VCENTER = _e(Qt, "AlignmentFlag", "AlignLeft") | _e(Qt, "AlignmentFlag", "AlignVCenter")
QWIDGETSIZE_MAX = 16777215


class SearchPanel(QWidget):
    COMPACT_BELOW = 800   # przejście w układ wąski
    WIDE_ABOVE = 860      # powrót do szerokiego (histereza - bez migotania)

    def __init__(self, dock, parent=None):
        super().__init__(parent)
        self.d = dock
        self.compact = None
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 4, 0, 0)
        self.outer.setSpacing(6)

        self.filters_toggle = QToolButton()
        self.filters_toggle.setObjectName("filtersToggle")
        self.filters_toggle.setCheckable(True)
        self.filters_toggle.toggled.connect(self._apply_filters_visibility)

        # układ szeroki nie może wymuszać minimalnej szerokości doku - inaczej wąski dok
        # nie dałby się zwęzić, zanim panel przełączy się na układ wąski
        self.setSizePolicy(SP_IGNORED, SP_PREFERRED)
        self.setMinimumWidth(300)
        self._prepare_widgets()
        self._build(False)

    # ------------------------------------------------------------------
    @property
    def filters(self):
        return (self.d.jednInput, self.d.frazInput, self.d.adresInput)

    def _prepare_widgets(self):
        d = self.d
        d.searchButton.setText("🔎 Szukaj")
        d.searchButton.setIcon(QIcon())
        d.searchButton.setToolTip("Wyszukaj zbiory (Enter w dowolnym polu)")
        d.pointButton.setText("📍 Wskaż")
        d.pointButton.setToolTip("Wskaż punkt na mapie - jednostka zostanie ustalona automatycznie")
        d.btnClear.setToolTip("Wyczyść pola, wyniki i podświetlenie")
        for button in (d.searchButton, d.pointButton, d.btnClear, d.integracjaButton, d.gugikButton):
            button.setMinimumSize(0, 0)
            button.setMaximumSize(QWIDGETSIZE_MAX, QWIDGETSIZE_MAX)
            button.setSizePolicy(SP_PREFERRED, SP_FIXED)
        d.btnClear.setFixedWidth(40)
        d.integracjaButton.setText("🗂 Krajowa Integracja")
        d.integracjaButton.setToolTip("Usługi Krajowej Integracji i inne usługi centralne (lista wtyczki)")
        d.gugikButton.setText("🗺 Usługi GUGiK")
        d.gugikButton.setToolTip("Wykaz usług Geoportalu Krajowego: WMS, WMTS, WFS, WCS, ATOM i OGC API "
                                 "(geoportal.gov.pl/pl/usluga/wykaz-uslug)")

        d.terytInput.setAlignment(AL_LEFT_VCENTER)
        d.terytInput.setPlaceholderText("TERYT lub nazwa jednostki")
        d.jednInput.setPlaceholderText("Organ / nazwa jednostki")
        d.frazInput.setPlaceholderText("Fraza w nazwie zbioru")
        d.adresInput.setPlaceholderText("Fragment adresu usługi")
        for line_edit in (d.terytInput,) + self.filters:
            line_edit.setMinimumWidth(80)
            line_edit.setMaximumWidth(QWIDGETSIZE_MAX)
            line_edit.setSizePolicy(SP_EXPANDING, SP_FIXED)
            line_edit.textChanged.connect(self._update_toggle_text)
        d.comboBox.setMinimumWidth(130)
        d.comboBox.setSizePolicy(SP_PREFERRED, SP_FIXED)

    # ------------------------------------------------------------------
    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            child = item.layout()
            if child is not None:
                self._clear_layout(child)
                child.deleteLater()

    def _row(self, *items):
        row = QHBoxLayout()
        row.setSpacing(6)
        for item in items:
            if item is None:
                row.addStretch()
            else:
                widget, stretch = item
                row.addWidget(widget, stretch)
        return row

    def _build(self, compact):
        self._clear_layout(self.outer)
        self.compact = compact
        d = self.d
        if not compact:
            self.outer.addLayout(self._row((d.terytInput, 3), (d.comboBox, 0), (d.searchButton, 0),
                                           (d.pointButton, 0), (d.btnClear, 0)))
            self.outer.addLayout(self._row((d.jednInput, 1), (d.frazInput, 1), (d.adresInput, 1),
                                           (d.integracjaButton, 0), (d.gugikButton, 0)))
            self.filters_toggle.hide()
            for widget in self.filters:
                widget.show()
        else:
            self.outer.addLayout(self._row((d.terytInput, 1)))
            self.outer.addLayout(self._row((d.comboBox, 1), (d.searchButton, 0), (d.pointButton, 0),
                                           (d.btnClear, 0)))
            self.outer.addLayout(self._row((self.filters_toggle, 0), None, (d.integracjaButton, 0),
                                           (d.gugikButton, 0)))
            for widget in self.filters:
                self.outer.addWidget(widget)
            self.filters_toggle.show()
            if any(w.text().strip() for w in self.filters):
                self.filters_toggle.setChecked(True)
            self._apply_filters_visibility(self.filters_toggle.isChecked())
        self._update_toggle_text()

    def _apply_filters_visibility(self, checked):
        if self.compact:
            for widget in self.filters:
                widget.setVisible(checked)
        self._update_toggle_text()

    def _update_toggle_text(self, *_args):
        used = sum(1 for w in self.filters if w.text().strip())
        arrow = "▾" if self.filters_toggle.isChecked() else "▸"
        self.filters_toggle.setText(f"{arrow} Filtry" + (f" ({used})" if used else ""))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = self.width()
        if self.compact is not True and width < self.COMPACT_BELOW:
            self._build(True)
        elif self.compact is not False and width > self.WIDE_ABOVE:
            self._build(False)
