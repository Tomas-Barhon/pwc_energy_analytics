from dataclasses import dataclass


@dataclass(frozen=True)
class OteDayAheadMetadata:
    market: str = "day_ahead"
    operator: str = "ote"
    timezone: str = "Europe/Prague"
    currency: str = "EUR"
