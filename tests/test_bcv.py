from __future__ import annotations

import pytest

from app.services.bcv import BcvError, BcvQuote, parse_bcv_html
from app.services.rates import RateService

CURRENT_HTML = """
<html><body>
  <div id="euro" class="col-sm-12">
    <strong class="strong-tb"> 1.012,34560000</strong>
  </div>
  <div id="dolar" class="col-sm-12 col-xs-12">
    <div class="field-content">
      <div class="row recuadrotsmc">
        <div class="col-sm-6"><span> USD</span></div>
        <div class="col-sm-6 centrado textp">
          <strong class="strong-tb">926,35920000</strong>
        </div>
      </div>
    </div>
  </div>
  <div class="pull-right dinpro center">
    Fecha Valor:
    <span property="dc:date" datatype="xsd:dateTime"
          content="2026-11-27T00:00:00-04:00"
          class="date-display-single">Viernes, 27 Noviembre 2026</span>
  </div>
</body></html>
"""

TABLE_HTML = """
<html><body>
  <table>
    <tr><th>Tipo de cambio</th><th>Valor</th></tr>
    <tr><td>Dólar</td><td>36,5872</td></tr>
  </table>
</body></html>
"""


def test_parse_current_page_structure():
    quote = parse_bcv_html(CURRENT_HTML)

    assert quote.rate_micros == 926_359_200
    assert quote.value_date == "2026-11-27"
    assert "926,35920000" in (quote.raw_payload or "")


def test_parse_table_fallback():
    quote = parse_bcv_html(TABLE_HTML)

    assert quote.rate_micros == 36_587_200
    assert quote.value_date is None


@pytest.mark.parametrize(
    "html",
    ["", "   ", "<html><body>Sin tasa disponible</body></html>"],
)
def test_parse_rejects_pages_without_rate(html):
    with pytest.raises(BcvError):
        parse_bcv_html(html)


def test_service_stores_bcv_rate(db):
    service = RateService(
        db,
        fetcher=lambda: BcvQuote(rate_micros=926_359_200, value_date="2026-11-27"),
    )

    rate = service.refresh()

    assert rate.rate_micros == 926_359_200
    assert rate.source == "bcv"
    assert rate.value_date == "2026-11-27"


def test_service_does_not_duplicate_unchanged_rate(db):
    quote = BcvQuote(rate_micros=926_359_200, value_date="2026-11-27")
    service = RateService(db, fetcher=lambda: quote)

    first = service.refresh()
    second = service.refresh()

    assert second.id == first.id
    assert len(service.db.connection().execute("SELECT id FROM bcv_rates").fetchall()) == 1


def test_service_refreshes_fetched_at_when_rate_is_unchanged(db):
    quote = BcvQuote(rate_micros=926_359_200, value_date="2026-11-27")
    service = RateService(db, fetcher=lambda: quote)
    first = service.refresh()
    db.connection().execute(
        "UPDATE bcv_rates SET fetched_at = '2020-01-01 00:00:00' WHERE id = ?",
        (first.id,),
    )

    second = service.refresh()

    assert second.id == first.id
    assert second.fetched_at != "2020-01-01 00:00:00"
    assert (
        db.connection().execute("SELECT COUNT(*) FROM bcv_rates").fetchone()[0]
        == 1
    )
    assert service.refresh().id == first.id


def test_service_records_new_rate_when_value_changes(db):
    quotes = iter(
        [
            BcvQuote(rate_micros=926_359_200, value_date="2026-11-27"),
            BcvQuote(rate_micros=927_000_000, value_date="2026-11-28"),
        ]
    )
    service = RateService(db, fetcher=lambda: next(quotes))

    service.refresh()
    latest = service.refresh()

    assert latest.rate_micros == 927_000_000
    history = service.db.connection().execute(
        "SELECT rate_micros FROM bcv_rates ORDER BY id"
    ).fetchall()
    assert [row["rate_micros"] for row in history] == [926_359_200, 927_000_000]


def test_failed_fetch_keeps_last_rate(db):
    from app.db.repos.rates import RateRepo

    RateRepo(db).set_rate(900_000_000, source="manual")

    def broken() -> BcvQuote:
        raise BcvError("sin conexión")

    service = RateService(db, fetcher=broken)

    with pytest.raises(BcvError):
        service.refresh()

    current = RateRepo(db).current()
    assert current is not None
    assert current.rate_micros == 900_000_000
    assert current.source == "manual"
