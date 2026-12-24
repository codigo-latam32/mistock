"""Servicio de tasa BCV: consulta, respaldo e historial."""

from __future__ import annotations

from collections.abc import Callable

from app.core.models import BcvRate
from app.db.connection import Database
from app.db.repos.rates import RateRepo
from app.services.bcv import BcvQuote, fetch_bcv_rate


class RateService:
    def __init__(
        self,
        db: Database,
        fetcher: Callable[[], BcvQuote] = fetch_bcv_rate,
    ) -> None:
        self.db = db
        self.fetcher = fetcher

    def refresh(self) -> BcvRate:
        """Consulta el BCV y guarda la tasa como vigente.

        Si la consulta falla, la excepcion sube y la ultima tasa guardada
        queda intacta: la UI la sigue mostrando como respaldo.

        Si el BCV devuelve la misma tasa y la misma fecha valor que la
        vigente, no se inserta una fila nueva para no llenar el historial
        con consultas repetidas.
        """
        quote = self.fetcher()
        repo = RateRepo(self.db)
        current = repo.current()
        if (
            current is not None
            and current.source == "bcv"
            and current.rate_micros == quote.rate_micros
            and (
                quote.value_date is None
                or current.value_date == quote.value_date
            )
        ):
            # La tasa no cambio, pero si se consulto ahora: actualizamos la
            # fecha para que la UI y el refresco automatico no la vean vieja.
            return repo.touch(current.id)

        return repo.set_rate(
            quote.rate_micros,
            source="bcv",
            value_date=quote.value_date,
            raw_payload=quote.raw_payload,
        )
