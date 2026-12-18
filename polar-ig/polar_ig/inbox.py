"""First reply for an Instagram DM.

Instagram only delivers a conversation after the guest messages the account.
This replies with lounge facts. Complaints and anything unclear wait for staff.
"""

from __future__ import annotations

from . import brand

_COMPLAINT = (
    "refund",
    "complaint",
    "manager",
    "sick",
    "rude",
    "overcharge",
    "scam",
    "police",
    "worst",
    "disgusting",
    "allergic",
    "allergy",
    "food poisoning",
    "never again",
)


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())


def reply_to(text: str) -> dict:
    """Return action reply or escalate. Reply text is English."""
    raw = (text or "").strip()
    folded = _norm(raw)
    if not folded:
        return {"action": "escalate", "text": None, "reason": "empty"}

    if any(word in folded for word in _COMPLAINT):
        return {
            "action": "escalate",
            "text": None,
            "reason": "Needs a person. Do not send a scripted reply to a complaint.",
        }

    location = (
        f"Polar Lounge is on {brand.ADDRESS_LINE}. "
        f"{brand.MTR}. Take the lift to 16/F.\n"
        f"{brand.MAPS_URL}"
    )
    hours = (
        f"We are open {brand.HOURS.lower()}.\n"
        f"{brand.MEDITATION}.\n"
        f"{brand.HAPPY_HOUR}."
    )
    booking = (
        "For a table, WhatsApp "
        f"{brand.WHATSAPP_DISPLAY} with your name, party size, and time.\n"
        f"{brand.WHATSAPP_URL}\n"
        "Friday and the weekend can have a two-hour seat when other bookings are waiting."
    )
    menu = (
        f"Regular shisha is HK${brand.SHISHA_REGULAR}. "
        f"From 2pm to 5pm it is HK${brand.SHISHA_MEDITATION}, and drinks are 30% off. "
        f"From 5pm to 8pm drinks are 20% off.\n"
        f"One drink per person. {brand.SERVICE_PERCENT}% service. "
        f"HK${brand.SNACK_CHARGE_PER_HEAD} snack charge per guest. "
        f"A bar snack with shisha is HK${brand.SNACK_WITH_SHISHA}."
    )

    if any(k in folded for k in ("book", "reserv", "table for", "party of", "private room")):
        body = booking
    elif any(k in folded for k in ("where", "address", "location", "mtr", "how to get", "find you", "map")):
        body = location
    elif any(k in folded for k in ("hour", "open", "close", "until", "meditation", "happy hour")):
        body = hours
    elif any(k in folded for k in ("price", "menu", "shisha", "cocktail", "how much", "cost")):
        body = menu
    elif any(k in folded for k in ("hi", "hello", "hey", "good evening", "good afternoon")):
        body = (
            "Hello, this is Polar Lounge in Causeway Bay. "
            "Ask us for hours, how to find us, the menu, or a table."
        )
    else:
        return {
            "action": "escalate",
            "text": None,
            "reason": "No matching fact. Leave it for staff.",
        }

    return {"action": "reply", "text": body, "reason": "fact"}
