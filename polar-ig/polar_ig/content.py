"""English feed posts and stories for locals and visitors.

Feed: Tuesday, Thursday, Saturday at 7:00pm Hong Kong time.
Stories: every day at 2:05pm (doors open) and 8:05pm (the night is on).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import brand

HK = ZoneInfo("Asia/Hong_Kong")
FEED_WEEKDAYS = {1, 3, 5}  # Tue, Thu, Sat
FEED_AT = time(19, 0)
STORY_AT = (time(14, 5), time(20, 5))

PILLARS = (
    "meditation",
    "find_us",
    "celestial",
    "happy_hour",
    "shisha",
    "late_night",
    "before_you_come",
)


@dataclass(frozen=True)
class Piece:
    id: str
    kind: str
    scheduled_at: datetime
    pillar: str
    caption: str
    card_lines: tuple[str, ...]
    alt: str

    def as_dict(self) -> dict:
        row = asdict(self)
        row["scheduled_at"] = self.scheduled_at.isoformat()
        row["card_lines"] = list(self.card_lines)
        return row


def _at(day: date, clock: time) -> datetime:
    return datetime(day.year, day.month, day.day, clock.hour, clock.minute, tzinfo=HK)


def _tags() -> str:
    return " ".join(brand.HASHTAGS)


def _cocktail(day: date) -> tuple[str, str, int]:
    return brand.COCKTAILS[day.toordinal() % len(brand.COCKTAILS)]


def _pillar(day: date) -> str:
    return PILLARS[day.toordinal() % len(PILLARS)]


def feed_caption(day: date) -> tuple[str, tuple[str, ...], str, str]:
    """Return caption, story-card lines, alt text, pillar."""
    pillar = _pillar(day)
    tags = _tags()
    where = f"{brand.ADDRESS_SHORT}. {brand.MTR}."

    if pillar == "meditation":
        lines = (
            "Meditation Hour",
            "2pm to 5pm, every day",
            "Shisha HK$250",
            "Drinks 30% off",
        )
        caption = (
            "Slow afternoon in Causeway Bay.\n\n"
            "Meditation Hour runs 2pm to 5pm every day. "
            f"Shisha is HK${brand.SHISHA_MEDITATION}. Drinks are 30% off.\n\n"
            f"{where}\n"
            f"Open {brand.HOURS.lower()}.\n\n"
            f"{tags}"
        )
        alt = "Polar Lounge Meditation Hour: shisha HK$250 and drinks 30% off from 2pm to 5pm."
    elif pillar == "find_us":
        lines = (
            "Find us",
            "16/F, The L Square",
            "459-461 Lockhart Road",
            "Causeway Bay MTR Exit C",
        )
        caption = (
            "New in Hong Kong, or meeting friends after Causeway Bay?\n\n"
            f"Polar Lounge is on {brand.ADDRESS_LINE}. "
            f"{brand.MTR}. Take the lift to 16/F.\n\n"
            "Shisha, celestial cocktails, and a seat that is easy to explain "
            "to someone who has never been.\n\n"
            f"{tags}"
        )
        alt = "Directions to Polar Lounge, 16/F The L Square, Lockhart Road, Causeway Bay."
    elif pillar == "celestial":
        name, note, price = _cocktail(day)
        short = name.split("—")[0].strip()
        lines = (
            short,
            name.split("—")[-1].strip() if "—" in name else name,
            note,
            f"HK${price}",
        )
        caption = (
            f"Tonight's sign: {name}.\n\n"
            f"{note}. HK${price} before any Happy Hour or Meditation Hour discount.\n\n"
            "Twelve celestial cocktails, one for each sign. "
            "Tell us yours when you sit down.\n\n"
            f"{where}\n\n"
            f"{tags}"
        )
        alt = f"Polar Lounge cocktail {name}, {note}, HK${price}."
    elif pillar == "happy_hour":
        lines = (
            "Happy Hour",
            "5pm to 8pm",
            "Drinks 20% off",
            "Then we stay open until 2am",
        )
        caption = (
            "Come up before dinner.\n\n"
            "Happy Hour is 5pm to 8pm every day. Drinks are 20% off. "
            "Shisha is on the regular list at "
            f"HK${brand.SHISHA_REGULAR} outside Meditation Hour.\n\n"
            f"{where}\n\n"
            f"{tags}"
        )
        alt = "Polar Lounge Happy Hour, drinks 20% off from 5pm to 8pm."
    elif pillar == "shisha":
        lines = (
            "Omakase shisha",
            f"HK${brand.SHISHA_REGULAR}",
            "Tell us the flavour",
            f"Bar snack HK${brand.SNACK_WITH_SHISHA} with shisha",
        )
        caption = (
            "You do not need to know the flavour list.\n\n"
            "Regular shisha is omakase: tell us what you like and the packer "
            f"brings it. HK${brand.SHISHA_REGULAR}. "
            f"A bar snack with shisha is HK${brand.SNACK_WITH_SHISHA}.\n\n"
            f"From 2pm to 5pm the same shisha is HK${brand.SHISHA_MEDITATION}.\n\n"
            f"{where}\n\n"
            f"{tags}"
        )
        alt = "Polar Lounge omakase shisha at HK$398, or HK$250 during Meditation Hour."
    elif pillar == "late_night":
        lines = (
            "Open until 2am",
            "After dinner in Causeway Bay",
            "Shisha and a last drink",
            "16/F, Lockhart Road",
        )
        caption = (
            "Causeway Bay does not have to end when the shops close.\n\n"
            f"We are open {brand.HOURS.lower()}. "
            "Come up for a shisha and one drink after dinner, whether you live here "
            "or you are only in the city for a few nights.\n\n"
            f"{where}\n\n"
            f"{tags}"
        )
        alt = "Polar Lounge stays open until 2am in Causeway Bay."
    else:
        lines = (
            "Before you order",
            "One drink per person",
            f"{brand.SERVICE_PERCENT}% service",
            f"HK${brand.SNACK_CHARGE_PER_HEAD} snacks per guest",
        )
        caption = (
            "A clear bill is part of the welcome.\n\n"
            "One drink per person. "
            f"{brand.SERVICE_PERCENT}% service. "
            f"HK${brand.SNACK_CHARGE_PER_HEAD} snack charge per guest. "
            f"With a shisha, a bar snack from the list is HK${brand.SNACK_WITH_SHISHA}.\n\n"
            "Friday and the weekend can have a two-hour seat when other bookings "
            "are waiting. Message us before you bring a big group.\n\n"
            f"{where}\n\n"
            f"{tags}"
        )
        alt = "Polar Lounge bill notes: one drink each, 10% service, HK$10 snacks per guest."

    return caption, lines, alt, pillar


def story_for(day: date, clock: time) -> tuple[str, tuple[str, ...], str]:
    if clock == STORY_AT[0]:
        lines = (
            "We're open",
            "Meditation Hour until 5pm",
            f"Shisha HK${brand.SHISHA_MEDITATION}",
            "Drinks 30% off",
            brand.ADDRESS_SHORT,
        )
        caption = " ".join(lines)
        alt = "Polar Lounge is open. Meditation Hour until 5pm."
    else:
        lines = (
            "Still open",
            "Until 2am",
            "Happy Hour has ended",
            "Shisha, cocktails, a late seat",
            "Causeway Bay MTR Exit C",
        )
        caption = " ".join(lines)
        alt = "Polar Lounge is open until 2am."
    return caption, lines, alt


def contains_cjk(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if (
            0x3400 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0x3040 <= code <= 0x30FF
        ):
            return True
    return False


def pieces_on(day: date) -> list[Piece]:
    out: list[Piece] = []
    for index, clock in enumerate(STORY_AT):
        caption, lines, alt = story_for(day, clock)
        slot = "open" if index == 0 else "night"
        out.append(
            Piece(
                id=f"{day.isoformat()}-story-{slot}",
                kind="story",
                scheduled_at=_at(day, clock),
                pillar="hours",
                caption=caption,
                card_lines=lines,
                alt=alt,
            )
        )
    if day.weekday() in FEED_WEEKDAYS:
        caption, lines, alt, pillar = feed_caption(day)
        out.append(
            Piece(
                id=f"{day.isoformat()}-post",
                kind="post",
                scheduled_at=_at(day, FEED_AT),
                pillar=pillar,
                caption=caption,
                card_lines=lines,
                alt=alt,
            )
        )
    return out


def pieces_between(start: datetime, end: datetime) -> list[Piece]:
    """Pieces scheduled in (start, end], both timezone-aware."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("start and end must be timezone-aware")
    start = start.astimezone(HK)
    end = end.astimezone(HK)
    day = start.date()
    last = end.date()
    found: list[Piece] = []
    while day <= last:
        for piece in pieces_on(day):
            if start < piece.scheduled_at <= end:
                found.append(piece)
        day += timedelta(days=1)
    return found


def preview(start: date, days: int) -> list[dict]:
    rows = []
    for offset in range(days):
        for piece in pieces_on(start + timedelta(days=offset)):
            rows.append(piece.as_dict())
    return rows
