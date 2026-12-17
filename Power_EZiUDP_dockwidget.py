# -*- coding: utf-8 -*-
"""
/***************************************************************************
 Power_EZiUDPDockwidget
 ***************************************************************************/
"""

import os
from qgis.PyQt import QtGui, QtWidgets, uic
from qgis.PyQt.QtCore import pyqtSignal, QSettings
from .pyqt_compat import ColorRole
from .units import SOURCE_LABELS, SETTINGS_SOURCE, SETTINGS_KEEP_HIGHLIGHT, geometry_source, keep_highlight
from .core.uldk import ATTRIBUTION
from .results_view import ResultsView
from .search_panel import SearchPanel

FORM_CLASS, _ = uic.loadUiType(os.path.join(
    os.path.dirname(__file__), 'Power_EZiUDP_dockwidget_base.ui'))


class Power_EZiUDPDockwidget(QtWidgets.QDockWidget, FORM_CLASS):

    closingPlugin = pyqtSignal()

    def __init__(self, parent=None):
        """Constructor."""
        super(Power_EZiUDPDockwidget, self).__init__(parent)
        self.setupUi(self)
        # wykaz usług Geoportalu (GUGiK) - przycisk obok "Krajowa Integracja"
        self.gugikButton = QtWidgets.QPushButton(self.integracjaButton.parentWidget())
        self.gugikButton.setObjectName("gugikButton")

        # UI Refactoring: Create Tabs
        self.setup_tabs()

        # Modern UI settings
        self.apply_modern_style()
        self.setup_table_ui()
        self.setup_column_settings()

    def setup_tabs(self):
        """Refactors the layout to use QTabWidget."""
        self.tabWidget = QtWidgets.QTabWidget()

        # TAB 1: Search & Results
        self.tabSearch = QtWidgets.QWidget()
        self.layoutSearch = QtWidgets.QVBoxLayout(self.tabSearch)

        # TAB 2: Settings
        self.tabSettings = QtWidgets.QWidget()
        self.layoutSettings = QtWidgets.QVBoxLayout(self.tabSettings)

        # Add Clear button to search bar
        self.btnClear = QtWidgets.QPushButton("🧹")
        self.btnClear.setToolTip("Wyczyść wszystkie pola wyszukiwania")
        self.btnClear.setFixedWidth(40)
        self.btnClear.clicked.connect(self.clear_inputs)

        # Move search controls (horizontalLayout) to Tab 1
        # It's often safer to move the container widgets
        # Wyniki: lista kart + szczegóły (tabela z pliku .ui nie jest już używana)
        self.resultsTable.hide()
        self.resultsView = ResultsView(self.tabSearch)
        self.layoutSearch.addWidget(self.resultsView, 1)
        # Panel wyszukiwania dopasowany do szerokości (dok poziomy / pionowy)
        self.searchPanel = SearchPanel(self, self.tabSearch)
        self.layoutSearch.addWidget(self.searchPanel)

        # Move checkboxes from verticalLayout_4 to Tab 2
        # We move the widgets directly to the new layout
        self.layoutSettings.addWidget(self.checkSkipEmptyUrl)

        # Baza offline: wymuszenie trybu offline i aktualizacja backupu
        backup_group = QtWidgets.QGroupBox("Baza offline (backup)")
        backup_layout = QtWidgets.QVBoxLayout(backup_group)
        backup_layout.addWidget(self.checkForceOffline)
        update_row = QtWidgets.QHBoxLayout()
        self.updateButton.setText("⟳ Aktualizuj backup")
        update_row.addWidget(self.updateButton)
        update_row.addStretch()
        backup_layout.addLayout(update_row)
        self.labelBackupInfo = QtWidgets.QLabel(
            "Backup jest używany, gdy serwer EZiUDP nie odpowiada. Aktualizacja pobiera całą ewidencję (w tle).")
        self.labelBackupInfo.setWordWrap(True)
        self.labelBackupInfo.setStyleSheet("font-size: 8pt; color: gray;")
        backup_layout.addWidget(self.labelBackupInfo)
        self.layoutSettings.addWidget(backup_group)
        self.layoutSettings.addWidget(self.label_2)
        self.layoutSettings.addStretch()

        # Add tabs to tabWidget
        self.tabWidget.addTab(self.tabSearch, "Wyszukiwanie")
        self.tabWidget.addTab(self.tabSettings, "Ustawienia")

        # Add tabWidget to the main grid layout
        self.gridLayout.addWidget(self.tabWidget, 0, 0, 1, 1)

    def set_backup_info(self, text):
        self.labelBackupInfo.setText(
            "Backup jest używany, gdy serwer EZiUDP nie odpowiada. Aktualizacja pobiera całą ewidencję (w tle)."
            + (f"<br>{text}" if text else ""))

    def clear_inputs(self):
        """Czyści pola wyszukiwania i wyniki."""
        self.jednInput.clear()
        self.frazInput.clear()
        self.adresInput.clear()
        self.terytInput.clear()
        self.resultsView.clear()

    def setup_column_settings(self):
        """Adds settings for choosing which columns to display in a grid layout."""
        # SSL Verification Checkbox (now in settings tab)
        self.checkVerifySSL = QtWidgets.QCheckBox("weryfikuj certyfikaty SSL")
        self.checkVerifySSL.setToolTip(
            "Weryfikuj certyfikaty SSL podczas pobierania danych. "
            "Wyłącz tę opcję, jeśli serwer ma błędny certyfikat."
        )
        verify_ssl = QSettings().value("Power_EZiUDP/verify_ssl", True, type=bool)
        self.checkVerifySSL.setChecked(verify_ssl)
        self.checkVerifySSL.stateChanged.connect(
            lambda state: QSettings().setValue("Power_EZiUDP/verify_ssl", bool(state))
        )
        self.layoutSettings.insertWidget(0, self.checkVerifySSL)

        # Źródło geometrii jednostek administracyjnych
        geo_group = QtWidgets.QGroupBox("Geometria jednostek (wskazanie na mapie, przybliżanie)")
        geo_layout = QtWidgets.QVBoxLayout(geo_group)
        self.comboGeometrySource = QtWidgets.QComboBox()
        for key, label in SOURCE_LABELS.items():
            self.comboGeometrySource.addItem(label, key)
        current = self.comboGeometrySource.findData(geometry_source())
        self.comboGeometrySource.setCurrentIndex(max(current, 0))
        self.comboGeometrySource.setToolTip(
            "ULDK zwraca dokładne granice jednostek (wymaga internetu).\n"
            "Offline używa uproszczonych zasięgów dołączonych do wtyczki.")
        self.comboGeometrySource.currentIndexChanged.connect(
            lambda _i: QSettings().setValue(SETTINGS_SOURCE, self.comboGeometrySource.currentData()))
        geo_layout.addWidget(self.comboGeometrySource)
        self.checkKeepHighlight = QtWidgets.QCheckBox("Pozostaw podświetlenie wybranej jednostki na mapie")
        self.checkKeepHighlight.setToolTip(
            "Bez zaznaczenia granica jednostki tylko miga po wskazaniu/wyborze.\n"
            "Trwałe podświetlenie usuwa przycisk 🧹.")
        self.checkKeepHighlight.setChecked(keep_highlight())
        self.checkKeepHighlight.toggled.connect(
            lambda checked: QSettings().setValue(SETTINGS_KEEP_HIGHLIGHT, checked))
        geo_layout.addWidget(self.checkKeepHighlight)
        note = QtWidgets.QLabel(f"Geometria z ULDK – {ATTRIBUTION}.")
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 8pt; color: gray;")
        geo_layout.addWidget(note)
        self.layoutSettings.insertWidget(1, geo_group)

    def setup_table_ui(self):
        """Adjust table row height and behavior."""
        self.resultsTable.verticalHeader().setDefaultSectionSize(40)
        self.resultsTable.verticalHeader().setMinimumSectionSize(32)

    def apply_modern_style(self):
        """Applies QSS styling and visual effects with dark mode support."""
        palette = QtWidgets.QApplication.palette()
        window_color = palette.color(ColorRole.Window)
        is_dark = window_color.lightness() < 128

        if is_dark:
            theme = {
                "@bg_color": "#1e1f22", "@text_color": "#e8eaed",
                "@button_bg": "#1e1f22", "@button_hover_bg": "#34363b",
                "@button_pressed_bg": "#3b3e44", "@border_color": "#44474f",
                "@input_bg": "#2b2d31", "@input_disabled_bg": "#3c3f41",
                "@selection_bg": "#0052a5", "@selection_text": "#ffffff",
                "@header_bg": "#2b2d31", "@scrollbar_handle": "#4e5254"
            }
        else:
            theme = {
                "@bg_color": "#f8f9fb", "@text_color": "#1f1f1f",
                "@button_bg": "#ffffff", "@button_hover_bg": "#f1f3f6",
                "@button_pressed_bg": "#e8eaed", "@border_color": "#d0d5dd",
                "@input_bg": "#ffffff", "@input_disabled_bg": "#f0f0f0",
                "@selection_bg": "#e1f0ff", "@selection_text": "#0052a5",
                "@header_bg": "#f8f9fb", "@scrollbar_handle": "#cdcdcd"
            }

        plugin_dir = os.path.dirname(__file__).replace("\\", "/")
        theme["@arrow_icon"] = f"{plugin_dir}/icons/chevron_{'light' if is_dark else 'dark'}.svg"
        theme["@link_color"] = "#7fb3ff" if is_dark else "#1f5fbf"
        style_path = os.path.join(os.path.dirname(__file__), 'style.qss')
        if os.path.exists(style_path):
            with open(style_path, 'r', encoding='utf-8') as f:
                style_content = f.read()
                for key, value in theme.items():
                    style_content = style_content.replace(key, value)
                self.setStyleSheet(style_content)

        self.add_shadow(self.searchButton)
        self.add_shadow(self.pointButton)
        self.add_shadow(self.updateButton)
        self.add_shadow(self.integracjaButton)
        self.add_shadow(self.gugikButton)

        self.add_shadow(self.terytInput)
        self.add_shadow(self.jednInput)
        self.add_shadow(self.frazInput)
        self.add_shadow(self.adresInput)
        self.add_shadow(self.comboBox)

    def add_shadow(self, widget):
        """Adds a subtle drop shadow to a widget."""
        shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(15)
        shadow.setXOffset(0)
        shadow.setYOffset(4)
        shadow.setColor(QtGui.QColor(0, 0, 0, 40))
        widget.setGraphicsEffect(shadow)

    def closeEvent(self, event):
        self.closingPlugin.emit()
        event.accept()
