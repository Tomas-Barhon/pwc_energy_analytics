from datetime import date
import json
from unittest.mock import patch

import pandas as pd

from src.downloaders.ote_downloader import OteDownloader


def _make_payload(rows: int = 96):
    return {
        "axis": {
            "x": {"decimals": 0, "legend": "Hour", "step": 1, "short": False},
            "y": {"decimals": 0, "legend": "Price (EUR/MWh)", "step": 4, "tooltip": "Price (EUR/MWh)"},
            "y2": {"decimals": 0, "legend": "Volume (MWh)", "step": 4, "tooltip": "Volume (MWh)"},
        },
        "data": {
            "dataLine": [
                {
                    "title": "Volume (MWh)",
                    "point": [{"x": str(i), "y": 1000 + i} for i in range(1, rows + 1)],
                },
                {
                    "title": "15min price (EUR/MWh)",
                    "point": [{"x": str(i), "y": 50 + i / 10} for i in range(1, rows + 1)],
                },
                {
                    "title": "60min price reference (EUR/MWh)",
                    "point": [{"x": str(i), "y": 60 + i / 10} for i in range(1, rows + 1)],
                },
            ]
        },
    }


def test_download_day_ahead_standardizes_dataframe(monkeypatch):
    payload = _make_payload()

    class DummyResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    def fake_urlopen(url, timeout):
        assert url == (
            "https://www.ote-cr.cz/en/short-term-markets/electricity/day-ahead-market/@@chart-data"
            "?report_date=2026-04-29&time_resolution=PT15M"
        )
        assert timeout == 30
        return DummyResponse()

    with patch("src.downloaders.ote_downloader.urlopen", fake_urlopen):
        df = OteDownloader().download_day_ahead(date(2026, 4, 29))

    assert list(df.columns) == [
        "delivery_date",
        "delivery_start",
        "delivery_end",
        "price",
        "market",
        "operator",
        "currency",
        "timezone",
        "source_url",
        "retrieved_at",
    ]
    assert len(df) == 96
    assert df["market"].eq("day_ahead").all()
    assert df["operator"].eq("ote").all()
    assert df["timezone"].eq("Europe/Prague").all()
    assert df["delivery_date"].dt.date.eq(date(2026, 4, 29)).all()
    assert str(df["delivery_start"].dt.tz) == "Europe/Prague"
    assert str(df["retrieved_at"].dt.tz) == "Europe/Prague"
    assert df["price"].iloc[0] == 50.1


def test_download_day_ahead_rejects_wrong_row_count(monkeypatch):
    payload = _make_payload(rows=95)

    class DummyResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    with patch("src.downloaders.ote_downloader.urlopen", lambda url, timeout: DummyResponse()):
        downloader = OteDownloader()
        try:
            downloader.download_day_ahead(date(2026, 4, 29))
        except ValueError as exc:
            assert "Expected 96 rows" in str(exc)
        else:
            raise AssertionError("Expected ValueError")


def test_download_gas_day_ahead_parses_html_table(monkeypatch):
    def fake_read_html(url):
        assert url == "https://www.ote-cr.cz/en/short-term-markets/gas/intra-day-market?date=2026-04-29&set_language=en"
        return [pd.DataFrame(
            {
                "Gas Day": ["29.04.2026"],
                "Volume** (MWh)": ["6 049,5"],
                "Price* (EUR/MWh)": ["46,49"],
                "Min. price (EUR/MWh)": ["45,50"],
                "Max. price (EUR/MWh)": ["47,50"],
                "Last price (EUR/MWh)": ["47,50"],
                "Index OTE (EUR/MWh)": ["-"],
            }
        )]

    with patch("src.downloaders.ote_downloader.pd.read_html", fake_read_html):
        df = OteDownloader().download_gas_day_ahead(date(2026, 4, 29))

    assert list(df.columns) == [
        "delivery_date",
        "delivery_start",
        "delivery_end",
        "price",
        "market",
        "operator",
        "currency",
        "timezone",
        "source_url",
        "retrieved_at",
    ]
    assert len(df) == 1
    assert df["market"].iloc[0] == "gas_day_ahead"
    assert df["price"].iloc[0] == 46.49
    assert df["delivery_date"].dt.date.iloc[0] == date(2026, 4, 29)
