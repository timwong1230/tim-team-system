"""Public facts used in the bio, posts, and DM replies.

Prices and hours match the lounge menu and the published OpenRice listing.
Do not add the staff-only Meditation Hour item or Free Flow here.
"""

from __future__ import annotations

NAME = "Polar Lounge"
# Claim this in the Instagram app. The old @polar.lounge / @polarlounge_ names
# are the banned or retired handles, so do not reuse them.
HANDLE = "polarlounge.cwb"
CATEGORY = "Bar"

ADDRESS_LINE = "16/F, The L Square, 459-461 Lockhart Road, Causeway Bay"
ADDRESS_SHORT = "16/F, L Square, 459 Lockhart Road"
MTR = "Causeway Bay MTR Exit C, about a 2-minute walk"
HOURS = "Daily 2pm-2am"
MEDITATION = "2pm-5pm Meditation Hour: shisha HK$250, drinks 30% off"
HAPPY_HOUR = "5pm-8pm Happy Hour: drinks 20% off"
WHATSAPP_DISPLAY = "+852 6388 0878"
WHATSAPP_URL = "https://wa.me/85263880878"
MAPS_URL = "https://maps.google.com/?q=16/F+The+L+Square+459+Lockhart+Road+Causeway+Bay"

SHISHA_REGULAR = 398
SHISHA_MEDITATION = 250
SNACK_WITH_SHISHA = 40
SNACK_CHARGE_PER_HEAD = 10
SERVICE_PERCENT = 10

# Celestial signatures copied from the live menu. Rotate; do not invent recipes.
COCKTAILS: tuple[tuple[str, str, int], ...] = (
    ("Aquarius — The Unconventional Kiss", "Moscato, blue curaçao, caviar", 139),
    ("Aries — The Passionate Strike", "Vodka, lychee, strawberry, passionfruit", 129),
    ("Cancer — The Soothing Oasis", "Rose gin, cucumber, Cointreau, soda", 139),
    ("Capricorn — The Earthy Sophistication", "Dark rum, perilla, bitters, ginger ale", 129),
    ("Gemini — The Dual Reflection", "Tequila, pineapple, yogurt, lime", 129),
    ("Leo — The Radiant Majesty", "B&B D.O.M, Martini Blanco, Patron", 139),
    ("Libra — The Elegant Balance", "Rum, lychee, violet, egg white", 129),
    ("Pisces — The Midnight Daydream", "Disaronno, Malibu, Martini Extra Dry", 129),
)

# Instagram bio limit is 150 characters.
BIO = (
    "Causeway Bay shisha lounge\n"
    "16/F L Square, 459 Lockhart Rd\n"
    "Daily 2pm-2am\n"
    "Meditation 2-5 · Happy Hour 5-8\n"
    "MTR Exit C · WhatsApp 6388 0878"
)

HASHTAGS = (
    "#PolarLounge",
    "#CausewayBay",
    "#HongKong",
    "#Shisha",
    "#CWB",
)


def bio_ok() -> bool:
    return len(BIO) <= 150
