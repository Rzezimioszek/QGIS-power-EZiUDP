# -*- coding: utf-8 -*-
"""
Okna dla usług, których nie dodaje się jako warstwy WMS/WFS:

- AtomBrowserDialog - kanał ATOM: zbiory -> pliki, pobieranie i dodawanie do mapy,
- SosDialog - SOS: oferty, stacje (GetFeatureOfInterest) jako warstwa punktowa,
- fetch_csw_records / records_html - metadane zbioru z usługi CSW.
"""
import html
import os

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt, QSettings, QUrl, QStandardPaths, QTimer
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem, QPushButton,
    QProgressBar, QFileDialog, QApplication, QAbstractItemView
)
from qgis.core import (
    QgsProject, QgsVectorLayer, QgsFeature, QgsGeometry, QgsPointXY, QgsFields, QgsField,
    QgsCoordinateReferenceSystem, QgsFileDownloader, QgsMessageLog, Qgis
)

from .core import atom, csw, sos
from .core import xmlutil
from .core.ows import normalize_crs
from . import net, tasks

LOG_TAG = "Power_EZiUDP"


def _e(cls, scope, name):
    holder = getattr(cls, scope, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    return getattr(cls, name)


USER_ROLE = _e(Qt, "ItemDataRole", "UserRole")
SHOW_INDICATOR = _e(QTreeWidgetItem, "ChildIndicatorPolicy", "ShowIndicator")
EXTENDED_SELECTION = _e(QAbstractItemView, "SelectionMode", "ExtendedSelection")
DOWNLOAD_LOCATION = _e(QStandardPaths, "StandardLocation", "DownloadLocation")
TEXT_BROWSER = _e(Qt, "TextInteractionFlag", "TextBrowserInteraction")


def _open(url):
    QDesktopServices.openUrl(QUrl(url))


# ======================================================================
# Dodawanie pobranych plików do projektu
# ======================================================================
def add_file_to_project(path, group_name=None):
    """Dodaje wszystkie warstwy z pliku (GML, GPKG, SHP, TIFF, ZIP…). Zwraca liczbę warstw."""
    project = QgsProject.instance()
    layers = []
    try:
        from qgis.core import QgsProviderRegistry, QgsProviderSublayerDetails
        registry = QgsProviderRegistry.instance()
        details = list(registry.querySublayers(path))
        if path.lower().endswith(".zip") and not any(d.providerKey() for d in details):
            details = list(registry.querySublayers("/vsizip/" + path.replace("\\", "/")))
        options = QgsProviderSublayerDetails.LayerOptions(project.transformContext())
        for d in details:
            layer = d.toLayer(options)
            if layer is not None and layer.isValid():
                layers.append(layer)
    except ImportError:  # QGIS < 3.22
        layer = QgsVectorLayer(path, os.path.basename(path), "ogr")
        if layer.isValid():
            layers.append(layer)

    if not layers:
        return 0
    if len(layers) == 1:
        project.addMapLayer(layers[0])
        return 1
    group = project.layerTreeRoot().insertGroup(0, group_name or os.path.basename(path))
    for layer in layers:
        project.addMapLayer(layer, False)
        group.addLayer(layer)
    return len(layers)


# ======================================================================
# ATOM
# ======================================================================
class AtomBrowserDialog(QDialog):
    KIND_ENTRY, KIND_FILE = "entry", "file"

    def __init__(self, iface, ref, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.ref = ref
        self.setWindowTitle("Kanał ATOM – pobieranie zbiorów")
        self.resize(820, 520)
        self._queue = []
        self._downloader = None
        self._add_after = False
        self._done_count = 0

        lay = QVBoxLayout(self)
        self.header = QLabel(f"Wczytywanie kanału…<br><span style='color:gray'>{html.escape(ref.url)}</span>")
        self.header.setWordWrap(True)
        lay.addWidget(self.header)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Zbiór / plik", "Format", "CRS", "Rozmiar"])
        self.tree.setSelectionMode(EXTENDED_SELECTION)
        self.tree.setColumnWidth(0, 430)
        self.tree.itemExpanded.connect(self._on_expanded)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        self.tree.itemDoubleClicked.connect(lambda item, _c: self._download(add=True) if self._links(item) else None)
        lay.addWidget(self.tree, 1)

        self.progress = QProgressBar()
        self.progress.hide()
        self.status = QLabel("")
        self.status.setStyleSheet("color: gray;")
        lay.addWidget(self.progress)
        lay.addWidget(self.status)

        buttons = QHBoxLayout()
        self.btn_add = QPushButton("⬇ Pobierz i dodaj do mapy")
        self.btn_download = QPushButton("Pobierz…")
        self.btn_copy = QPushButton("Kopiuj link")
        self.btn_open = QPushButton("Otwórz w przeglądarce")
        self.btn_cancel = QPushButton("Przerwij")
        self.btn_cancel.hide()
        close = QPushButton("Zamknij")
        self.btn_add.clicked.connect(lambda: self._download(add=True))
        self.btn_download.clicked.connect(lambda: self._download(add=False))
        self.btn_copy.clicked.connect(self._copy)
        self.btn_open.clicked.connect(self._open_selected)
        self.btn_cancel.clicked.connect(self._cancel)
        close.clicked.connect(self.close)
        for b in (self.btn_add, self.btn_download, self.btn_copy, self.btn_open, self.btn_cancel):
            buttons.addWidget(b)
        buttons.addStretch()
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self._update_buttons()
        self._load_feed(ref.url, None)

    # ------------------------------------------------------------ wczytywanie
    def _load_feed(self, url, parent_item):
        def work(_task):
            return atom.parse_feed(net.http_get(url, timeout=60).content, url)

        def done(error, feed):
            if error is not None:
                if parent_item is None:
                    self.header.setText(f"<b>Nie udało się wczytać kanału ATOM</b><br>{html.escape(str(error))}")
                else:
                    self._set_placeholder(parent_item, f"Błąd: {error}")
                return
            if parent_item is None:
                self._show_service_feed(feed)
            else:
                self._show_dataset_feed(parent_item, feed)

        tasks.run_task("EZiUDP: kanał ATOM", work, done)

    def _show_service_feed(self, feed):
        sub = f"<br>{html.escape(feed.subtitle)}" if feed.subtitle else ""
        self.header.setText(f"<b>{html.escape(feed.title or 'Kanał ATOM')}</b>{sub}"
                            f"<br><span style='color:gray'>{html.escape(self.ref.url)}</span>")
        for entry in feed.entries:
            item = QTreeWidgetItem([entry.title, "", ", ".join(c for c in entry.crs if c), ""])
            item.setToolTip(0, "\n".join(x for x in (entry.title, entry.dataset_code, entry.summary) if x))
            item.setData(0, USER_ROLE, (self.KIND_ENTRY, entry))
            self.tree.addTopLevelItem(item)
            self._add_files(item, entry.downloads, entry.crs)
            if entry.feed_links:
                item.setData(1, USER_ROLE, entry.feed_links[0].href)  # do wczytania po rozwinięciu
                item.setChildIndicatorPolicy(SHOW_INDICATOR)
        self.status.setText(f"Zbiorów w kanale: {len(feed.entries)}. Rozwiń zbiór, aby zobaczyć pliki.")
        if len(feed.entries) == 1:
            self.tree.topLevelItem(0).setExpanded(True)

    def _on_expanded(self, item):
        url = item.data(1, USER_ROLE)
        if url:
            item.setData(1, USER_ROLE, None)
            self._set_placeholder(item, "Wczytywanie…")
            self._load_feed(url, item)

    def _set_placeholder(self, item, text):
        item.takeChildren()
        item.addChild(QTreeWidgetItem([text]))

    def _show_dataset_feed(self, item, feed):
        item.takeChildren()
        entries = [e for e in feed.entries if e.downloads]
        if not entries:
            item.addChild(QTreeWidgetItem(["Brak plików do pobrania w kanale zbioru"]))
            return
        if len(entries) == 1:
            self._add_files(item, entries[0].downloads, entries[0].crs)
        else:
            for e in entries:
                sub = QTreeWidgetItem([e.title, "", ", ".join(c for c in e.crs if c), ""])
                sub.setData(0, USER_ROLE, (self.KIND_ENTRY, e))
                item.addChild(sub)
                self._add_files(sub, e.downloads, e.crs)
                sub.setExpanded(len(entries) <= 4)

    def _add_files(self, parent, links, crs):
        for link in links:
            child = QTreeWidgetItem([link.title or link.file_name, link.format_label,
                                     ", ".join(c for c in crs if c), atom.human_size(link.length)])
            child.setToolTip(0, link.href)
            child.setData(0, USER_ROLE, (self.KIND_FILE, link))
            parent.addChild(child)

    # ------------------------------------------------------------ zaznaczenie
    def _links(self, item):
        data = item.data(0, USER_ROLE)
        if not data:
            return []
        if data[0] == self.KIND_FILE:
            return [data[1]]
        links = []
        for i in range(item.childCount()):
            links.extend(self._links(item.child(i)))
        return links

    def _selected_links(self):
        out, seen = [], set()
        for item in self.tree.selectedItems():
            for link in self._links(item):
                if link.href not in seen:
                    seen.add(link.href)
                    out.append(link)
        return out

    def _update_buttons(self):
        has = bool(self._selected_links())
        busy = self._downloader is not None
        for b in (self.btn_add, self.btn_download):
            b.setEnabled(has and not busy)
        self.btn_copy.setEnabled(has)
        self.btn_open.setEnabled(has)

    def _copy(self):
        QApplication.clipboard().setText("\n".join(item.href for item in self._selected_links()))

    def _open_selected(self):
        for link in self._selected_links()[:5]:
            _open(link.href)

    # ------------------------------------------------------------ pobieranie
    def _download(self, add):
        links = self._selected_links()
        if not links:
            return
        settings = QSettings()
        start = settings.value("Power_EZiUDP/atom_dir", "") or QStandardPaths.writableLocation(DOWNLOAD_LOCATION)
        folder = QFileDialog.getExistingDirectory(self, "Folder na pobrane pliki", start)
        if not folder:
            return
        settings.setValue("Power_EZiUDP/atom_dir", folder)
        self._queue = [(item, self._target_path(folder, item.file_name)) for item in links]
        self._add_after = add
        self._done_count = 0
        self.progress.setValue(0)
        self.progress.show()
        self.btn_cancel.show()
        self._next()

    @staticmethod
    def _target_path(folder, name):
        base, ext = os.path.splitext(name)
        path, n = os.path.join(folder, name), 1
        while os.path.exists(path):
            path = os.path.join(folder, f"{base}_{n}{ext}")
            n += 1
        return path

    def _next(self):
        if not self._queue:
            self._finish()
            return
        link, path = self._queue.pop(0)
        self.status.setText(f"Pobieranie: {link.file_name} → {path}")
        self._current = (link, path)
        self._current_ok = False
        self._current_error = ""
        self._cancelled = False
        downloader = QgsFileDownloader(QUrl(link.href), path, "", True)
        # QgsFileDownloader usuwa się sam (deleteLater) po zakończeniu. Własność musi należeć do C++,
        # inaczej Python usunąłby obiekt drugi raz -> awaria QGIS (access violation).
        sip.transferto(downloader, None)
        downloader.downloadCompleted.connect(self._on_completed)
        downloader.downloadError.connect(self._on_error)
        downloader.downloadCanceled.connect(self._on_canceled)
        downloader.downloadProgress.connect(self._on_progress)
        downloader.downloadExited.connect(self._on_exited)
        self._downloader = downloader
        self._update_buttons()
        downloader.startDownload()

    def _on_progress(self, received, total):
        if total > 0:
            self.progress.setMaximum(100)
            self.progress.setValue(int(100 * received / total))
        else:
            self.progress.setMaximum(0)  # nieznany rozmiar - pasek "w ruchu"

    # Sygnały pobierania tylko zapisują stan; dalsza praca (dodawanie warstw, kolejny plik)
    # dzieje się po downloadExited, poza obsługą sygnału obiektu, który właśnie się usuwa.
    def _on_completed(self, *_args):
        self._current_ok = True

    def _on_error(self, errors):
        self._current_error = "; ".join(errors) if isinstance(errors, (list, tuple)) else str(errors)

    def _on_canceled(self):
        self._cancelled = True

    def _on_exited(self):
        self._downloader = None
        QTimer.singleShot(0, self._after_download)

    def _after_download(self):
        link, path = self._current
        if self._cancelled:
            self._queue = []
            self.status.setText("Przerwano pobieranie.")
            self._finish(cancelled=True)
            return
        if self._current_ok and not self._current_error:
            self._done_count += 1
            if self._add_after:
                n = add_file_to_project(path, os.path.splitext(link.file_name)[0])
                if n:
                    self.iface.messageBar().pushSuccess("EZiUDP", f"Dodano warstw z {link.file_name}: {n}")
                else:
                    self.iface.messageBar().pushWarning(
                        "EZiUDP", f"Pobrano {link.file_name}, ale QGIS nie rozpoznał w nim warstw: {path}")
        else:
            message = self._current_error or "nieznany błąd"
            QgsMessageLog.logMessage(f"ATOM {link.href}: {message}", LOG_TAG, Qgis.MessageLevel.Warning)
            self.iface.messageBar().pushWarning("EZiUDP", f"Nie udało się pobrać {link.file_name}: {message}")
        self._next()

    def _cancel(self):
        self._queue = []
        downloader = self._downloader
        if downloader is not None and not sip.isdeleted(downloader):
            downloader.cancelDownload()

    def _finish(self, cancelled=False):
        self.progress.hide()
        self.btn_cancel.hide()
        if not cancelled:
            self.status.setText(f"Pobrano plików: {self._done_count}.")
        self._update_buttons()

    def closeEvent(self, event):
        self._cancel()
        super().closeEvent(event)


# ======================================================================
# SOS
# ======================================================================
class SosDialog(QDialog):
    def __init__(self, iface, ref, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.ref = ref
        self.caps = None
        self.setWindowTitle("Usługa SOS – obserwacje")
        self.resize(760, 480)

        lay = QVBoxLayout(self)
        self.header = QLabel(f"Wczytywanie GetCapabilities…<br><span style='color:gray'>{html.escape(ref.url)}</span>")
        self.header.setWordWrap(True)
        lay.addWidget(self.header)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Oferta / obserwowana wielkość", "Procedura", "Okres"])
        self.tree.setColumnWidth(0, 360)
        lay.addWidget(self.tree, 1)
        self.status = QLabel("")
        self.status.setStyleSheet("color: gray;")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        buttons = QHBoxLayout()
        self.btn_foi = QPushButton("📍 Dodaj stacje jako warstwę")
        self.btn_foi.setToolTip("GetFeatureOfInterest - punkty pomiarowe usługi jako warstwa tymczasowa")
        self.btn_obs = QPushButton("GetObservation (zaznaczona oferta)")
        self.btn_obs.setToolTip("Otwiera zapytanie o obserwacje zaznaczonej oferty w przeglądarce")
        btn_caps = QPushButton("GetCapabilities")
        close = QPushButton("Zamknij")
        self.btn_foi.clicked.connect(self._add_stations)
        self.btn_obs.clicked.connect(self._open_observation)
        btn_caps.clicked.connect(lambda: _open(sos.capabilities_url(ref.url)))
        close.clicked.connect(self.close)
        for b in (self.btn_foi, self.btn_obs, btn_caps):
            buttons.addWidget(b)
        buttons.addStretch()
        buttons.addWidget(close)
        lay.addLayout(buttons)
        self.btn_foi.setEnabled(False)
        self.btn_obs.setEnabled(False)
        self.tree.itemSelectionChanged.connect(
            lambda: self.btn_obs.setEnabled(self.caps is not None and self._offering() is not None))
        self._load()

    def _load(self):
        url = sos.capabilities_url(self.ref.url)

        def work(_task):
            return sos.parse_capabilities(net.http_get(url, timeout=60).content)

        def done(error, caps):
            if error is not None:
                self.header.setText(f"<b>Nie udało się wczytać usługi SOS</b><br>{html.escape(str(error))}")
                return
            self.caps = caps
            provider = f" · {html.escape(caps.provider)}" if caps.provider else ""
            self.header.setText(f"<b>{html.escape(caps.title or 'Usługa SOS')}</b>{provider}"
                                f"<br><span style='color:gray'>SOS {html.escape(caps.version)} · "
                                f"{html.escape(self.ref.url)}</span>")
            for o in caps.offerings:
                period = " – ".join(x for x in (o.time_begin[:10], o.time_end[:10]) if x)
                item = QTreeWidgetItem([o.name or o.identifier, ", ".join(o.procedures[:2]), period])
                item.setToolTip(0, o.identifier)
                item.setData(0, USER_ROLE, o.identifier)
                for p in o.properties:
                    item.addChild(QTreeWidgetItem([p]))
                self.tree.addTopLevelItem(item)
            self.status.setText(f"Ofert: {len(caps.offerings)}")
            self.btn_foi.setEnabled(True)

        tasks.run_task("EZiUDP: SOS GetCapabilities", work, done)

    def _offering(self):
        items = self.tree.selectedItems()
        if not items:
            return None
        item = items[0]
        while item.parent() is not None:
            item = item.parent()
        return item.data(0, USER_ROLE)

    def _open_observation(self):
        offering = self._offering()
        if offering:
            _open(sos.observation_url(self.ref.url, offering, self._version()))

    def _version(self):
        v = self.caps.version if self.caps else ""
        return v if v.startswith("2") else "2.0.0"

    def _add_stations(self):
        url = sos.foi_url(self.ref.url, self._version())
        self.btn_foi.setEnabled(False)
        self.status.setText("Pobieranie stacji (GetFeatureOfInterest)…")

        def work(_task):
            return sos.parse_features(net.http_get(url, timeout=120).content)

        def done(error, features):
            self.btn_foi.setEnabled(True)
            if error is not None:
                self.status.setText(f"Nie udało się pobrać stacji: {error}")
                return
            if not features:
                self.status.setText("Usługa nie zwróciła stacji z geometrią punktową.")
                return
            n = self._make_layer(features)
            self.status.setText(f"Dodano warstwę stacji: {n} punktów.")
            self.iface.messageBar().pushSuccess("EZiUDP", f"Dodano stacje SOS: {n}")

        tasks.run_task("EZiUDP: SOS GetFeatureOfInterest", work, done)

    def _make_layer(self, features):
        srs = features[0].srs
        crs = QgsCoordinateReferenceSystem(normalize_crs(srs) or "EPSG:4326")
        if not crs.isValid():
            crs = QgsCoordinateReferenceSystem("EPSG:4326")
        swap = sos.axis_is_authority_order(srs) and crs.hasAxisInverted()
        title = (self.caps.title if self.caps else "") or "SOS"
        layer = QgsVectorLayer(f"Point?crs={crs.authid()}", f"Stacje SOS – {title}", "memory")
        provider = layer.dataProvider()
        fields = QgsFields()
        for name in ("identyfikator", "nazwa", "usluga"):
            fields.append(QgsField(name, _string_type()))
        provider.addAttributes(fields)
        layer.updateFields()
        feats = []
        for f in features:
            if f.srs and f.srs != srs:
                continue  # inne CRS w jednej odpowiedzi - pomijane (rzadkie)
            a, b = f.coords
            x, y = (b, a) if swap else (a, b)
            feat = QgsFeature(layer.fields())
            feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
            feat.setAttributes([f.identifier, f.name, self.ref.url])
            feats.append(feat)
        provider.addFeatures(feats)
        layer.updateExtents()
        QgsProject.instance().addMapLayer(layer)
        return len(feats)


def _string_type():
    """Typ pola tekstowego: QMetaType (QGIS 3.38+/4) albo QVariant (starsze)."""
    try:
        from qgis.PyQt.QtCore import QMetaType
        return _e(QMetaType, "Type", "QString")
    except Exception:
        from qgis.PyQt.QtCore import QVariant
        return QVariant.String


# ======================================================================
# CSW
# ======================================================================
def fetch_csw_records(csw_url, record_id):
    """W tle: (dopasowane, pozostałe). Najpierw gmd:MD_Metadata, potem csw:Record."""
    last_error = None
    for type_names in ("gmd:MD_Metadata", "csw:Record"):
        url = csw.getrecords_url(csw_url, record_id, 10, type_names)
        try:
            records = csw.parse_records(net.http_get(url, timeout=40).content)
        except (xmlutil.XmlError, net.NetError) as e:
            last_error = e
            continue
        return csw.best_records(records, record_id)
    raise last_error or xmlutil.XmlError("Brak odpowiedzi CSW.")


records_html = csw.records_html  # zgodność - formatowanie przeniesione do core.csw (testowalne)
