# -*- coding: utf-8 -*-
"""Okno „Informacje o usłudze”: co obsługuje usługa (z GetCapabilities) i dostęp z przeglądarki (CORS).

Odpowiednik zakładki „Usługa” z wtyczki Power OGC dla jednej usługi z EZiUDP.
"""
import html

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout
)

from .core import cors, ows
from .core import service_info as SI
from . import net, tasks

STATE_MARKS = {
    SI.YES: ("✔", "#2e7d32", "tak"),
    SI.NO: ("✖", "#c62828", "nie"),
    SI.WARN: ("⚠", "#e65100", "uwaga"),
    SI.UNKNOWN: ("?", "#808080", "nie zadeklarowano"),
}


def _row_html(p):
    mark = ""
    if p.state in STATE_MARKS:
        sign, color, _word = STATE_MARKS[p.state]
        mark = f"<span style='color:{color}; font-weight:bold'>{sign}</span>"
    value = html.escape(p.value)
    if p.value.startswith(("http://", "https://")) and " " not in p.value:
        value = f"<a href='{html.escape(p.value, quote=True)}'>{value}</a>"
    tip = f"<br><span style='color:gray; font-size:small'>{html.escape(p.tip)}</span>" if p.tip else ""
    return (f"<tr><td width='18' valign='top'>{mark}</td>"
            f"<td valign='top' style='padding-right:10px'>{html.escape(p.label)}</td>"
            f"<td valign='top'>{value}{tip}</td></tr>")


def sections_html(sections):
    out = []
    for sec in sections:
        out.append(f"<h4 style='margin-bottom:2px'>{html.escape(sec.title)}</h4>")
        out.append("<table cellspacing='0' cellpadding='2' width='100%'>")
        out.extend(_row_html(p) for p in sec.items)
        out.append("</table>")
    return "".join(out)


def sections_text(sections):
    lines = []
    for sec in sections:
        lines.append(f"\n{sec.title}")
        for p in sec.items:
            state = STATE_MARKS.get(p.state, ("", "", ""))[2]
            value = "; ".join(x for x in (state, p.value) if x)
            lines.append(f"  {p.label}: {value}" if value else f"  {p.label}")
    return "\n".join(lines).strip()


class ServiceInfoDialog(QDialog):
    def __init__(self, iface, ref, controller=None, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.ref = ref
        self.controller = controller
        self.caps_url = ows.capabilities_url(ref)
        self.info = None
        self._cors = {"GET": None, "OPTIONS": None}
        self._fetches = []
        self.setWindowTitle(f"Informacje o usłudze {ref.kind}")
        self.resize(720, 640)

        lay = QVBoxLayout(self)
        self.header = QLabel(f"<b>{ref.kind}</b> · wczytywanie GetCapabilities…"
                             f"<br><span style='color:gray'>{html.escape(ref.url)}</span>")
        self.header.setWordWrap(True)
        lay.addWidget(self.header)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        lay.addWidget(self.view, 1)

        buttons = QHBoxLayout()
        self.btn_copy = QPushButton("Kopiuj jako tekst")
        self.btn_copy.clicked.connect(self._copy)
        btn_caps = QPushButton("GetCapabilities")
        btn_caps.setToolTip(self.caps_url)
        btn_caps.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.caps_url)))
        buttons.addWidget(self.btn_copy)
        buttons.addWidget(btn_caps)
        if controller is not None:
            btn_save = QPushButton("Zapisz połączenie w QGIS…")
            btn_save.clicked.connect(lambda: controller.save_connection(ref, parent=self))
            buttons.addWidget(btn_save)
        buttons.addStretch()
        close = QPushButton("Zamknij")
        close.clicked.connect(self.close)
        buttons.addWidget(close)
        lay.addLayout(buttons)

        self._render()
        self._load()
        self._check_cors()

    # ------------------------------------------------------------ GetCapabilities
    def _load(self):
        url, kind = self.caps_url, self.ref.kind

        def work(_task):
            return SI.from_capabilities(net.http_get(url, timeout=30).content, kind)

        def done(error, info):
            if not self._alive():
                return
            if error is not None:
                info = SI.ServiceInfo(kind, error=str(error))
            self.info = info
            title = html.escape(info.title or f"Usługa {kind}")
            version = f" {html.escape(info.version)}" if info.version else ""
            self.header.setText(f"<b>{title}</b><br><span style='color:gray'>{kind}{version} · "
                                f"{html.escape(self.ref.url)}</span>")
            self._render()

        tasks.run_task(f"EZiUDP: opis usługi {kind}", work, done)

    # ------------------------------------------------------------ CORS
    def _check_cors(self):
        headers = {"Origin": cors.ORIGIN}
        preflight = dict(headers, **{"Access-Control-Request-Method": cors.PREFLIGHT_METHOD,
                                     "Access-Control-Request-Headers": cors.PREFLIGHT_HEADERS})
        for method, extra in (("GET", headers), ("OPTIONS", preflight)):
            self._fetches.append(net.HeaderFetch(
                self.caps_url, lambda h, s, e, m=method: self._on_cors(m, h, s, e), method=method, headers=extra))

    def _on_cors(self, method, headers, status, error):
        if not self._alive():
            return
        self._cors[method] = (headers, status, error)
        self._render()

    # ------------------------------------------------------------ widok
    def _sections(self):
        sections = list(self.info.sections) if self.info is not None else []
        sections.append(cors.section(self.caps_url, self._cors["GET"], self._cors["OPTIONS"]))
        return sections

    def _render(self):
        if self.info is None:
            top = "<p style='color:gray'>Wczytywanie GetCapabilities…</p>"
        elif self.info.error:
            top = (f"<p><b style='color:#c62828'>Nie udało się odczytać możliwości usługi</b><br>"
                   f"{html.escape(self.info.error)}</p>")
        else:
            top = ""
        scroll = self.view.verticalScrollBar().value()
        self.view.setHtml(top + sections_html(self._sections()))
        self.view.verticalScrollBar().setValue(scroll)

    def _copy(self):
        head = f"{self.ref.kind}: {self.ref.url}"
        if self.info is not None and self.info.title:
            head = f"{self.info.title}\n{head}"
        QApplication.clipboard().setText(head + "\n\n" + sections_text(self._sections()))
        self.iface.messageBar().pushMessage("EZiUDP", "Skopiowano opis usługi do schowka.", duration=3)

    def _alive(self):
        return self.isVisible()

    def closeEvent(self, event):
        for fetch in self._fetches:
            fetch.abort()
        self._fetches = []
        super().closeEvent(event)
