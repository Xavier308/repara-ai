"""Descargas de páginas de internet que eligió otro: un buscador o la propia página.

Nunca usar `urlopen` con una dirección ajena. Aquí solo se sale por HTTPS a servidores públicos:
se resuelve el nombre, se comprueba y se conecta a esa misma IP, también en cada redirección. Así
nadie usa la app para llegar a la red interna de Railway.
"""

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

AGENT = "ReparaAI/1.0 (+https://repara.xavierjcruz.dev)"
TIMEOUT = 8  # segundos, para toda la descarga
REDIRECTS = 4
_tls = ssl.create_default_context()


class WebError(Exception):
    pass


@dataclass
class Page:
    url: str  # después de las redirecciones
    body: bytes


def public_address(host: str) -> str:
    """Solo IPv4: la red interna de Railway es IPv6."""
    try:
        found = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise WebError(f"No se encontró {host}") from exc
    addresses = [ipaddress.ip_address(item[4][0]) for item in found]
    if not addresses or any(not ip.is_global or ip.is_multicast for ip in addresses):
        raise WebError(f"{host} no es un servidor público")
    return str(addresses[0])


class _Connection(http.client.HTTPSConnection):
    def connect(self) -> None:
        address = public_address(self.host)
        sock = socket.create_connection((address, 443), self.timeout)
        self.sock = _tls.wrap_socket(sock, server_hostname=self.host)


def _open(
    url: str, accept: str, limit: int, cut: bool, deadline: float
) -> tuple[str | None, bytes]:
    """Devuelve a dónde redirige, o el contenido."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443):
        raise WebError("Solo se admite HTTPS")
    connection = _Connection(parts.hostname, timeout=TIMEOUT)
    try:
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        headers = {"User-Agent": AGENT, "Accept": accept, "Accept-Encoding": "identity"}
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            return urljoin(url, response.headers.get("Location", "")), b""
        if response.status != 200:
            raise WebError(f"{parts.hostname} respondió {response.status}")
        body = bytearray()
        while chunk := response.read1(64 * 1024):
            body += chunk
            if len(body) > limit:
                if cut:
                    break
                raise WebError("Pesa demasiado")
            if time.monotonic() > deadline:
                raise WebError(f"{parts.hostname} tardó demasiado")
        return None, bytes(body[:limit])
    finally:
        connection.close()


def fetch(url: str, accept: str, limit: int, *, cut: bool = False) -> Page:
    """Con `cut`, de algo más grande que `limit` se queda con el principio."""
    deadline = time.monotonic() + TIMEOUT
    try:
        for _ in range(REDIRECTS + 1):
            target, body = _open(url, accept, limit, cut, deadline)
            if target is None:
                return Page(url, body)
            url = target
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise WebError(f"No se pudo descargar: {exc}") from exc
    raise WebError("Demasiadas redirecciones")
