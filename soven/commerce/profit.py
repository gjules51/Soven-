"""
What one order really earns, after everything it costs.

    price
    - product, shipping                      = gross profit
    - payment fee, expected returns          = contribution before advertising
    - advertising                            = contribution

Gross profit is not profit: advertising usually costs more than the product.
Monthly fixed costs (the Shopify plan) are kept apart and turned into "orders
needed to cover them". Sales tax is left out: it is collected and passed on.

Money is whole cents; rates are basis points (290 = 2.9%).
"""

from dataclasses import dataclass

from soven.commerce.money import check_cents

FULL = 10_000


@dataclass(frozen=True)
class Assumptions:
    """Costs we have to guess until there are real orders. All estimates."""

    payment_rate_bp: int = 290        # Shopify Payments, Basic plan, US online cards
    payment_fixed_cents: int = 30
    ad_cost_cents: int = 800          # advertising spent per order won
    return_rate_bp: int = 500         # used when a product has no figure of its own
    return_handling_cents: int = 700  # return postage and handling we pay
    monthly_fixed_cents: int = 3_900  # Shopify Basic, paid monthly

    def __post_init__(self):
        for name, value in vars(self).items():
            check_cents(value, name)
        if self.payment_rate_bp >= FULL or self.return_rate_bp > FULL:
            raise ValueError("A rate can't be 100% or more.")


def share(amount: int, rate_bp: int) -> int:
    """rate of amount, to the nearest cent."""

    return (amount * rate_bp + FULL // 2) // FULL


def order_profit(price_cents: int, unit_cost_cents: int, shipping_cents: int,
                 a: Assumptions = Assumptions()) -> dict:
    """One average order. A returned order is refunded in full, and the goods
    and the payment fee are treated as lost, which is the usual dropshipping case."""

    if check_cents(price_cents, "price") == 0:
        raise ValueError("The price must be above zero.")
    check_cents(unit_cost_cents, "unit cost")
    check_cents(shipping_cents, "shipping")
    fee = share(price_cents, a.payment_rate_bp) + a.payment_fixed_cents
    returns = share(price_cents, a.return_rate_bp) + share(a.return_handling_cents, a.return_rate_bp)
    gross = price_cents - unit_cost_cents - shipping_cents
    before_ads = gross - fee - returns
    contribution = before_ads - a.ad_cost_cents
    return {
        "price_cents": price_cents,
        "product_cents": unit_cost_cents,
        "shipping_cents": shipping_cents,
        "gross_profit_cents": gross,
        "gross_margin_bp": gross * FULL // price_cents,
        "payment_fee_cents": fee,
        "returns_cents": returns,
        # Also the most that can be spent on advertising per order without a loss.
        "before_ads_cents": before_ads,
        "ad_cost_cents": a.ad_cost_cents,
        "contribution_cents": contribution,
        "contribution_margin_bp": contribution * FULL // price_cents,
        "orders_to_cover_fixed": (-(-a.monthly_fixed_cents // contribution)
                                  if contribution > 0 else None),
    }


def price_for_margin(unit_cost_cents: int, shipping_cents: int, target_bp: int,
                     a: Assumptions = Assumptions()) -> int | None:
    """The lowest price that keeps target_bp after everything, or None if no
    price can."""

    keep = FULL - a.payment_rate_bp - a.return_rate_bp - target_bp
    if keep <= 0:
        return None
    costs = (unit_cost_cents + shipping_cents + a.payment_fixed_cents + a.ad_cost_cents
             + share(a.return_handling_cents, a.return_rate_bp))
    # Cent rounding can move the exact answer slightly either way.
    price = max(1, costs * FULL // keep - 3)
    while order_profit(price, unit_cost_cents, shipping_cents, a)["contribution_margin_bp"] < target_bp:
        price += 1
    return price


def ending_99(cents: int) -> int:
    """The highest price ending in .99 that isn't above cents."""

    return cents if cents < 99 else cents - (cents - 99) % 100


def percent(bp: int | None) -> str:
    return "unknown" if bp is None else f"{bp / 100:.1f}%"
