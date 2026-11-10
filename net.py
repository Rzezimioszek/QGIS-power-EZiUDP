# -*- coding: utf-8 -*-
"""
Zapytania HTTP przez sieć QGIS (QgsBlockingNetworkRequest).

Dzięki temu wtyczka korzysta z ustawień proxy i uwierzytelniania QGIS.
Funkcje są blokujące - wywołuj je w zadaniu w tle (tasks.run_task).
"""
import json
from dataclasses import dataclass

from qgis.PyQt.QtCore import QSettings, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest, QNetworkReply, QSslSocket
from qgis.core import QgsBlockingNetworkRequest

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


def http_get(url, timeout=20, feedback=None):
    """GET z limitem czasu (s). Rzuca NetError (także dla HTTP >= 400)."""
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"User-Agent", USER_AGENT)
    if hasattr(request, "setTransferTimeout"):
        request.setTransferTimeout(int(timeout * 1000))
    if not verify_ssl():
        conf = request.sslConfiguration()
        conf.setPeerVerifyMode(_VERIFY_NONE)
        request.setSslConfiguration(conf)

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
