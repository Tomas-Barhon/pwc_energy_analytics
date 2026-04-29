from __future__ import annotations

import json
from datetime import date, datetime
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import pandas as pd

from src.downloaders.base_downloader import BaseDownloader
from src.downloaders.metadata import OteDayAheadMetadata


PRAGUE_TZ = ZoneInfo("Europe/Prague")

class OteDownloader(BaseDownloader):
    def __init__(self, output_path: str = "./data"):
        super().__init__(
            url="https://www.ote-cr.cz/en/short-term-markets/electricity/day-ahead-market",
            output_path=output_path,
        )
        self.metadata = OteDayAheadMetadata()

    def download_day_ahead(self, for_date: date | str) -> pd.DataFrame:
        report_date = pd.Timestamp(for_date).date()
        chart_url = self._chart_url(report_date)
        with urlopen(chart_url, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))

        df = self._parse_chart_payload(payload, report_date, chart_url)
        self._validate_day_ahead_dataframe(df, report_date)
        return df

    def download_gas_day_ahead(self, for_date: date | str) -> pd.DataFrame:
        report_date = pd.Timestamp(for_date).date()
        page_url = self._gas_url(report_date)
        tables = pd.read_html(page_url)
        df = self._parse_gas_table(tables, report_date, page_url)
        self._validate_gas_dataframe(df, report_date)
        return df

    def _chart_url(self, report_date: date) -> str:
        return (
            f"{self.url}/@@chart-data"
            f"?report_date={report_date.isoformat()}&time_resolution=PT15M"
        )

    def _gas_url(self, report_date: date) -> str:
        return f"https://www.ote-cr.cz/en/short-term-markets/gas/intra-day-market?date={report_date.isoformat()}&set_language=en"

    def _parse_chart_payload(self, payload: dict, report_date: date, source_url: str) -> pd.DataFrame:
        price_series = self._extract_series(
            payload,
            "15min price (EUR/MWh)",
            aliases=("15m price", "15 min price", "price"),
        )
        volume_series = self._extract_series(payload, "Volume (MWh)", aliases=("volume",))
        reference_series = self._extract_series(
            payload,
            "60min price reference (EUR/MWh)",
            aliases=("60m price", "60 min price", "reference"),
            required=False,
        )

        if len(price_series) != len(volume_series):
            raise ValueError("Price and volume series length mismatch")
        if len(price_series) not in {24, 96}:
            raise ValueError(f"Unsupported day-ahead interval count: {len(price_series)}")

        step_minutes = 15 if len(price_series) == 96 else 60

        interval_no = pd.Index(range(1, len(price_series) + 1), name="interval_no")
        interval_start = [
            datetime.combine(report_date, datetime.min.time(), tzinfo=PRAGUE_TZ)
            + pd.Timedelta(minutes=step_minutes * (n - 1))
            for n in interval_no
        ]
        interval_end = [start + pd.Timedelta(minutes=step_minutes) for start in interval_start]

        df = pd.DataFrame(
            {
                "delivery_date": [pd.Timestamp(report_date)] * len(price_series),
                "delivery_start": interval_start,
                "delivery_end": interval_end,
                "price": pd.to_numeric(price_series, errors="raise"),
                "market": [self.metadata.market] * len(price_series),
                "operator": [self.metadata.operator] * len(price_series),
                "currency": [self.metadata.currency] * len(price_series),
                "timezone": [self.metadata.timezone] * len(price_series),
                "source_url": [source_url] * len(price_series),
                "retrieved_at": [pd.Timestamp.now(tz=PRAGUE_TZ)] * len(price_series),
                "volume": pd.to_numeric(volume_series, errors="raise"),
                "reference_price": pd.to_numeric(reference_series, errors="coerce") if reference_series else [None] * len(price_series),
            },
            index=interval_no,
        ).reset_index(drop=True)

        df["delivery_date"] = pd.to_datetime(df["delivery_date"])
        df["delivery_start"] = pd.to_datetime(df["delivery_start"])
        df["delivery_end"] = pd.to_datetime(df["delivery_end"])
        df["retrieved_at"] = pd.to_datetime(df["retrieved_at"])

        return df[
            [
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
        ]

    def _extract_series(self, payload: dict, title: str, aliases: tuple[str, ...] = (), required: bool = True) -> list[float]:
        wanted = (title.lower(),) + tuple(alias.lower() for alias in aliases)
        for series in payload["data"]["dataLine"]:
            series_title = str(series.get("title", "")).lower()
            if series_title in wanted or any(alias in series_title for alias in wanted):
                points = sorted(series["point"], key=lambda item: int(item["x"]))
                return [float(point["y"]) for point in points]
        if not required:
            return []
        raise ValueError(f"Missing series: {title}")

    def _parse_gas_table(self, tables: list[pd.DataFrame], report_date: date, source_url: str) -> pd.DataFrame:
        if not tables:
            raise ValueError("No tables found on gas page")

        table = tables[0].copy()
        table.columns = [str(column).strip() for column in table.columns]

        expected_columns = [
            "Gas Day",
            "Volume** (MWh)",
            "Price* (EUR/MWh)",
            "Min. price (EUR/MWh)",
            "Max. price (EUR/MWh)",
            "Last price (EUR/MWh)",
            "Index OTE (EUR/MWh)",
        ]
        missing = [column for column in expected_columns if column not in table.columns]
        if missing:
            raise ValueError(f"Missing gas columns: {missing}")

        table = table.loc[table["Gas Day"].astype(str) == report_date.strftime("%d.%m.%Y")].copy()
        if table.empty:
            raise ValueError("Requested gas day not found in table")

        price = pd.to_numeric(table["Price* (EUR/MWh)"].astype(str).str.replace(",", ".", regex=False), errors="raise")
        delivery_start = pd.Timestamp(report_date, tz=PRAGUE_TZ)

        df = pd.DataFrame(
            {
                "delivery_date": [pd.Timestamp(report_date)],
                "delivery_start": [delivery_start],
                "delivery_end": [delivery_start + pd.Timedelta(days=1)],
                "price": price.to_numpy(),
                "market": ["gas_day_ahead"],
                "operator": [self.metadata.operator],
                "currency": [self.metadata.currency],
                "timezone": [self.metadata.timezone],
                "source_url": [source_url],
                "retrieved_at": [pd.Timestamp.now(tz=PRAGUE_TZ)],
            }
        )
        df["delivery_date"] = pd.to_datetime(df["delivery_date"])
        df["delivery_start"] = pd.to_datetime(df["delivery_start"])
        df["delivery_end"] = pd.to_datetime(df["delivery_end"])
        df["retrieved_at"] = pd.to_datetime(df["retrieved_at"])
        return df

    def _validate_day_ahead_dataframe(self, df: pd.DataFrame, report_date: date) -> None:
        required_columns = [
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
        missing = [column for column in required_columns if column not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")
        if len(df) not in {24, 96}:
            raise ValueError(f"Expected 24 or 96 rows for day-ahead data, got {len(df)}")
        if pd.Timestamp(df["delivery_date"].iloc[0]).date() != report_date:
            raise ValueError("delivery_date does not match requested date")
        if not isinstance(df["retrieved_at"].dtype, pd.DatetimeTZDtype):
            raise ValueError("retrieved_at must be timezone-aware")

    def _validate_gas_dataframe(self, df: pd.DataFrame, report_date: date) -> None:
        required_columns = [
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
        missing = [column for column in required_columns if column not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")
        if len(df) != 1:
            raise ValueError(f"Expected 1 row for gas day-ahead data, got {len(df)}")
        if pd.Timestamp(df["delivery_date"].iloc[0]).date() != report_date:
            raise ValueError("delivery_date does not match requested date")
        if not isinstance(df["retrieved_at"].dtype, pd.DatetimeTZDtype):
            raise ValueError("retrieved_at must be timezone-aware")
