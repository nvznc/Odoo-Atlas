"""Small authenticated HTTP client for the local/LAN Windows bridge."""

import ipaddress
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from odoo import _
from odoo.exceptions import UserError


def validate_bridge_url(url):
    """Return the normalized URL or raise ValueError.

    Accepts loopback or private LAN/VPN IP addresses with an explicit port,
    and never credentials, query strings, fragments or extra paths.
    """
    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise ValueError("invalid bridge URL")
    try:
        port = parts.port
    except ValueError as error:
        raise ValueError("invalid bridge port") from error
    if port is None or not 1 <= port <= 65535:
        raise ValueError("explicit port required")
    hostname = parts.hostname
    if hostname == "localhost":
        return url
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError as error:
        raise ValueError("bridge host must be localhost or an IP address") from error
    if not (address.is_loopback or address.is_private or address.is_link_local):
        raise ValueError("bridge host must be loopback, LAN or VPN")
    return url


def _base_url(device):
    try:
        return validate_bridge_url(device.sudo().bridge_url)
    except ValueError as error:
        raise UserError(
            _(
                "El puente fiscal debe estar configurado con http(s)://IP:puerto "
                "en loopback, LAN o VPN, sin credenciales ni ruta."
            )
        ) from error


def bridge_request(device, method, path, payload=None, timeout=90):
    token = device.sudo().bridge_token
    if not token:
        raise UserError(_("Falta configurar el token del puente fiscal local."))
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(
        f"{_base_url(device)}{path}",
        data=body,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            data = response.read(262144).decode("utf-8")
            return json.loads(data or "{}")
    except HTTPError as error:
        detail = error.read(8192).decode("utf-8", errors="replace")
        raise UserError(
            _("El puente fiscal rechazó la solicitud (HTTP %(status)s): %(detail)s")
            % {"status": error.code, "detail": detail[:1000]}
        ) from error
    except (TimeoutError, URLError, OSError, json.JSONDecodeError) as error:
        raise UserError(
            _("No se pudo confirmar la comunicación con el puente fiscal local: %s") % error
        ) from error
