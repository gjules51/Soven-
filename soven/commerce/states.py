"""
The life of an order.

    received -> validated -> awaiting_approval -> submitted -> shipped -> delivered

Any unfinished order can stop at needs_attention; from there it goes back to
where it was (so stopping can't be used to skip a step) or is cancelled.
"""

from soven.commerce.errors import InvalidTransition

RECEIVED = "received"
VALIDATED = "validated"
AWAITING_APPROVAL = "awaiting_approval"
SUBMITTED = "submitted"
SHIPPED = "shipped"
DELIVERED = "delivered"
CANCELLED = "cancelled"
NEEDS_ATTENTION = "needs_attention"

ORDER_FLOW = {
    RECEIVED: {VALIDATED, CANCELLED},
    VALIDATED: {AWAITING_APPROVAL, CANCELLED},
    # Back to validated when the owner says no or the supplier cost changes.
    AWAITING_APPROVAL: {SUBMITTED, VALIDATED, CANCELLED},
    SUBMITTED: {SHIPPED, CANCELLED},
    SHIPPED: {DELIVERED},
    DELIVERED: set(),
    CANCELLED: set(),
}


def allowed_next(status: str, resume_status: str | None = None) -> set[str]:
    if status == NEEDS_ATTENTION:
        return {resume_status} | (ORDER_FLOW[resume_status] & {CANCELLED})
    following = ORDER_FLOW[status]
    return following | {NEEDS_ATTENTION} if following else set()


def check_transition(status: str, target: str, resume_status: str | None = None) -> None:
    if target not in allowed_next(status, resume_status):
        raise InvalidTransition(f"An order can't go from {status} to {target}.")
