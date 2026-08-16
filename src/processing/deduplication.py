from __future__ import annotations

from decimal import Decimal


def price_observation_changed(
    latest: tuple[Decimal, Decimal | None, str] | None,
    price: Decimal,
    original_price: Decimal | None,
    currency_code: str,
) -> bool:
    if latest is None:
        return True
    return latest != (price, original_price, currency_code)


def rating_observation_changed(
    latest: tuple[Decimal | None, Decimal, int | None] | None,
    rating: Decimal | None,
    rating_scale: Decimal,
    review_count: int | None,
) -> bool:
    if rating is None and review_count is None:
        return False
    if latest is None:
        return True
    return latest != (rating, rating_scale, review_count)
