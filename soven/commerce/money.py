"""Money is always whole cents (int). Floats are refused: 0.1 + 0.2 != 0.3."""

from decimal import Decimal, InvalidOperation


def to_cents(amount) -> int:
    """"12.34" or Decimal("12.34") -> 1234. Fractions of a cent are refused."""

    if isinstance(amount, (bool, float)) or not isinstance(amount, (str, int, Decimal)):
        raise TypeError("Give money as text or Decimal, not a float.")
    try:
        cents = Decimal(amount) * 100
    except InvalidOperation as exc:
        raise ValueError(f"Not an amount of money: {amount!r}") from exc
    if not cents.is_finite() or cents != cents.to_integral_value():
        raise ValueError(f"Not a whole number of cents: {amount!r}")
    return int(cents)


def check_cents(value, field: str = "amount") -> int:
    """A non-negative whole number of cents."""

    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a whole number of cents, 0 or more.")
    return value


def show(cents: int, currency: str = "USD") -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100:,}.{abs(cents) % 100:02d} {currency}"
