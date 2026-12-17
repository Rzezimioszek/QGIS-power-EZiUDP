# -*- coding: utf-8 -*-
"""
Zapytania HTTP przez sieć QGIS (QgsBlockingNetworkRequest).

Dzięki temu wtyczka korzysta z ustawień proxy i uwierzytelniania QGIS.
Funkcje są blokujące - wywołuj je w zadaniu w tle (tasks.run_task).
"""
import json
from dataclasses import dataclass

from qgis.PyQt.QtCore import QObject, QSettings, QTimer, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest, QNetworkReply, QSslSocket
from qgis.core import QgsBlockingNetworkRequest, QgsNetworkAccessManager

SETTINGS_VERIFY_SSL = "Power_EZiUDP/verify_ssl"
USER_AGENT = b"QGIS-Power_EZiUDP"


def _enum(cls, scope, name):
    """Wartość enuma zgodna z PyQt5 (bez zakresu) i PyQt6 (z zakresem)."""
    holder = getattr(cls, scope, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    return getattr(cls, name)


_NO_ERROR = _enum(QgsBlockingNetworkRequest, "ErrorCode", "NoError")
_HTTP_STATUS = _enum(QNetworkRequest, "Attribute", "HttpStatusCodeAttribute")
_VERIFY_NONE = _enum(QSslSocket, "PeerVerifyMode", "VerifyNone")
_SSL_FAILED = _enum(QNetworkReply, "NetworkError", "SslHandshakeFailedError")
_REDIRECT_POLICY = _enum(QNetworkRequest, "Attribute", "RedirectPolicyAttribute")
_NO_LESS_SAFE = _enum(QNetworkRequest, "RedirectPolicy", "NoLessSafeRedirectPolicy")
_CACHE_LOAD = _enum(QNetworkRequest, "Attribute", "CacheLoadControlAttribute")
_CACHE_SAVE = _enum(QNetworkRequest, "Attribute", "CacheSaveControlAttribute")
_ALWAYS_NETWORK = _enum(QNetworkRequest, "CacheLoadControl", "AlwaysNetwork")
_REPLY_NO_ERROR = _enum(QNetworkReply, "NetworkError", "NoError")


class NetError(Exception):
    def __init__(self, message, ssl_error=False, status=0, url=""):
        super().__init__(message)
        self.ssl_error = ssl_error
        self.status = status
        self.url = url


@dataclass
class NetResponse:
    status: int
    content: bytes
    url: str

    def text(self):
        return self.content.decode("utf-8-sig", errors="replace")

    def json(self):
        return json.loads(self.text())


def verify_ssl():
    return QSettings().value(SETTINGS_VERIFY_SSL, True, type=bool)


def _request(url, timeout):
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"User-Agent", USER_AGENT)
    if hasattr(request, "setTransferTimeout"):
        request.setTransferTimeout(int(timeout * 1000))
    if not verify_ssl():
        conf = request.sslConfiguration()
        conf.setPeerVerifyMode(_VERIFY_NONE)
        request.setSslConfiguration(conf)
    return request


def http_get(url, timeout=20, feedback=None):
    """GET z limitem czasu (s). Rzuca NetError (także dla HTTP >= 400)."""
    request = _request(url, timeout)

    blocking = QgsBlockingNetworkRequest()
    error = blocking.get(request, True, feedback)
    reply = blocking.reply()
    status = reply.attribute(_HTTP_STATUS)
    try:
        status = int(status or 0)
    except (TypeError, ValueError):
        status = 0

    if error != _NO_ERROR:
        try:
            ssl_error = reply.error() == _SSL_FAILED
        except (AttributeError, TypeError):  # starsze API bez error() w QgsNetworkReplyContent
            ssl_error = "ssl" in (blocking.errorMessage() or "").lower()
        message = blocking.errorMessage() or f"Błąd sieci ({error})"
        if status:
            message = f"HTTP {status}: {message}"
        raise NetError(message, ssl_error=ssl_error, status=status, url=url)

    return NetResponse(status, bytes(reply.content().data()), url)


# ----------------------------------------------------------------------
# Same nagłówki odpowiedzi (asynchronicznie, w wątku GUI) - sprawdzanie CORS
# ----------------------------------------------------------------------
_ACTIVE = set()  # referencje do trwających zapytań, aż wywołają callback


class HeaderFetch(QObject):
    """HeaderFetch(url, callback, method, headers) -> callback(nagłówki, status, błąd) w wątku GUI.

    Zapytanie kończy się, gdy tylko przyjdą nagłówki odpowiedzi (treść nie jest pobierana
    ani zapisywana w pamięci podręcznej). Nazwy nagłówków są małymi literami.
    """

    def __init__(self, url, callback, method="GET", headers=None, timeout=15, parent=None):
        super().__init__(parent)
        self._callback = callback
        self._done = False
        self._timed_out = False
        self._timeout = timeout
        request = _request(url, timeout)
        request.setAttribute(_REDIRECT_POLICY, _NO_LESS_SAFE)
        request.setAttribute(_CACHE_LOAD, _ALWAYS_NETWORK)  # odpowiedź z pamięci miałaby cudze nagłówki
        request.setAttribute(_CACHE_SAVE, False)
        for name, value in (headers or {}).items():
            request.setRawHeader(name.encode(), value.encode())
        nam = QgsNetworkAccessManager.instance()
        self._reply = nam.get(request) if method == "GET" else nam.sendCustomRequest(request, method.encode())
        self._reply.metaDataChanged.connect(self._on_headers)
        self._reply.finished.connect(self._on_finished)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timer.start(int(timeout * 1000))
        _ACTIVE.add(self)

    @staticmethod
    def _header_dict(reply):
        return {bytes(k).decode("latin-1").lower(): bytes(v).decode("latin-1") for k, v in reply.rawHeaderPairs()}

    def abort(self):
        """Przerywa bez wywołania callbacku."""
        self._done = True
        self._timer.stop()
        reply, self._reply = self._reply, None
        _ACTIVE.discard(self)
        if reply is None:
            return
        # abort() działa raz na zapytanie (self._reply = None), więc sygnały są jeszcze podłączone
        reply.finished.disconnect(self._on_finished)
        reply.metaDataChanged.disconnect(self._on_headers)
        if reply.isRunning():
            reply.abort()
        reply.deleteLater()

    def _status(self, reply):
        status = reply.attribute(_HTTP_STATUS)
        try:
            return int(status or 0)
        except (TypeError, ValueError):
            return 0

    def _on_timeout(self):
        if self._reply is not None and self._reply.isRunning():
            self._timed_out = True
            self._reply.abort()

    def _on_headers(self):
        reply = self._reply
        if reply is None or self._done:
            return
        status = self._status(reply)
        if not status or 300 <= status < 400:
            return  # przekierowania są wykonywane - czekamy na ostateczną odpowiedź
        headers = self._header_dict(reply)
        callback = self._callback
        self.abort()
        callback(headers, status, "")

    def _on_finished(self):
        reply = self._reply
        if reply is None or self._done:
            return
        headers, status = self._header_dict(reply), self._status(reply)
        error = ""
        if self._timed_out:
            error = f"przekroczono limit czasu ({self._timeout} s)"
        elif reply.error() != _REPLY_NO_ERROR and not headers:
            error = f"HTTP {status}: {reply.errorString()}" if status else reply.errorString()
        callback = self._callback
        self.abort()
        callback(headers, status, error)


def abort_all():
    for fetch in list(_ACTIVE):
        fetch.abort()
