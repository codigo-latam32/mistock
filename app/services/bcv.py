"""Consulta de la tasa oficial del dólar en bcv.org.ve.

La pagina del BCV suele tener problemas de cadena de certificados, por lo
que se intenta primero con verificacion TLS y, solo si falla por SSL, se
reintenta sin verificar. Es una pagina publica de solo lectura.

El parser esta separado de la red para poder probarlo con HTML fijo.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass

import requests
import urllib3
from bs4 import BeautifulSoup

from app.core.errors import InventoryError, ValidationError
from app.core.money import parse_rate

LOGGER = logging.getLogger(__name__)

BCV_URL = "https://www.bcv.org.ve/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 MiStock/0.6.1"
    ),
    "Accept-Language": "es-VE,es;q=0.9",
}

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)+")
_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}
_SPANISH_DATE_RE = re.compile(
    r"(\d{1,2})\s+(?:de\s+)?"
    r"(enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|"
    r"octubre|noviembre|diciembre)"
    r"\s*(?:de\s+)?,?\s*(\d{4})",
    re.IGNORECASE,
)
_ISO_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

# Rango de cordura: 0,01 Bs/USD a 1.000.000 Bs/USD.
_MIN_RATE_MICROS = 10_000
_MAX_RATE_MICROS = 1_000_000_000_000


class BcvError(InventoryError):
    """No se pudo obtener o interpretar la tasa del BCV."""


@dataclass(frozen=True, slots=True)
class BcvQuote:
    rate_micros: int
    value_date: str | None = None
    raw_payload: str | None = None


def parse_bcv_html(html: str) -> BcvQuote:
    """Extrae la tasa del dolar del HTML del BCV."""
    if not html or not html.strip():
        raise BcvError("El BCV devolvio una pagina vacia.")

    soup = BeautifulSoup(html, "html.parser")
    block = soup.find(id="dolar")
    context = ""
    rate: int | None = None

    if block is not None:
        context = " ".join(block.get_text(" ", strip=True).split())
        strong = block.find("strong")
        if strong is not None:
            rate = _extract_rate(strong.get_text(" ", strip=True))
        if rate is None:
            rate = _extract_rate(context)

    if rate is None:
        rate = _extract_rate_from_cells(soup)

    if rate is None:
        # Ultimo recurso: buscar un numero decimal cerca de la palabra Dolar.
        text = " ".join(soup.get_text(" ", strip=True).split())
        lowered = text.lower()
        for marker in ("dólar", "dolar"):
            position = lowered.find(marker)
            if position >= 0:
                rate = _extract_rate(text[position : position + 200])
                if rate is not None:
                    break

    if rate is None:
        raise BcvError("No se encontro la tasa del dolar en la pagina del BCV.")

    return BcvQuote(
        rate_micros=rate,
        value_date=_extract_value_date(soup),
        raw_payload=context[:1000] or None,
    )


def fetch_bcv_rate(
    *,
    session: requests.Session | None = None,
    retries: int = 1,
    timeout: tuple[float, float] = (4.0, 8.0),
) -> BcvQuote:
    """Descarga y parsea la tasa. Lanza BcvError si no lo logra."""
    http = session or requests.Session()
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        for verify in (True, False):
            try:
                response = http.get(
                    BCV_URL,
                    timeout=timeout,
                    headers=HEADERS,
                    verify=verify,
                )
                response.raise_for_status()
                quote = parse_bcv_html(response.text)
                LOGGER.info(
                    "Tasa BCV obtenida: %s micros (fecha valor %s)",
                    quote.rate_micros,
                    quote.value_date,
                )
                return quote
            except requests.exceptions.SSLError as exc:
                last_error = exc
                if verify:
                    LOGGER.warning(
                        "Fallo TLS con bcv.org.ve; reintentando sin verificar certificado."
                    )
                    continue
                break
            except (requests.RequestException, BcvError) as exc:
                last_error = exc
                break

        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))

    raise BcvError(
        f"No se pudo consultar la tasa en bcv.org.ve: {last_error}"
    ) from last_error


def _extract_rate(text: str) -> int | None:
    for match in _NUMBER_RE.findall(text):
        try:
            micros = parse_rate(match)
        except ValidationError:
            continue
        if _MIN_RATE_MICROS <= micros <= _MAX_RATE_MICROS:
            return micros
    return None


def _extract_rate_from_cells(soup: BeautifulSoup) -> int | None:
    cells = soup.find_all(["td", "th"])
    for index, cell in enumerate(cells):
        text = " ".join(cell.get_text(" ", strip=True).split()).lower()
        if "dólar" not in text and "dolar" not in text:
            continue
        for following in cells[index + 1 : index + 8]:
            rate = _extract_rate(following.get_text(" ", strip=True))
            if rate is not None:
                return rate
    return None


def _extract_value_date(soup: BeautifulSoup) -> str | None:
    candidates = []
    label = soup.find(string=re.compile(r"Fecha\s+Valor", re.IGNORECASE))
    if label is not None and label.parent is not None:
        tag = label.parent.find_next("span", attrs={"property": "dc:date"})
        if tag is not None:
            candidates.append(tag)

    if not candidates:
        tag = soup.find("span", attrs={"property": "dc:date"})
        if tag is not None:
            candidates.append(tag)

    for tag in candidates:
        content = tag.get("content")
        if content:
            match = _ISO_DATE_RE.search(str(content))
            if match:
                return match.group(1)
        parsed = _parse_spanish_date(tag.get_text(" ", strip=True))
        if parsed:
            return parsed

    text = " ".join(soup.get_text(" ", strip=True).split())
    return _parse_spanish_date(text[:5000])


def _parse_spanish_date(text: str) -> str | None:
    match = _SPANISH_DATE_RE.search(text)
    if match is None:
        return None
    day = int(match.group(1))
    month = _MONTHS[match.group(2).lower()]
    year = int(match.group(3))
    try:
        return f"{year:04d}-{month:02d}-{day:02d}"
    except ValueError:
        return None
