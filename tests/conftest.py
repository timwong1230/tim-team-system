import os

# Regular pricing (after 8pm HK). Without this, promo-sensitive tests fail
# whenever the suite runs during Meditation Hour or Happy Hour.
os.environ.setdefault("POLAR_PROMO_NOW", "2026-11-10T22:00:00+08:00")
# The nightly backup loop would start inside every TestClient.
os.environ.setdefault("POLAR_BACKUP_ENABLED", "0")
# Never reach a real Google Sheet from a test run.
os.environ.pop("POLAR_GSPREAD_KEY", None)
