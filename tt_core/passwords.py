"""Password hashing for the users sheet (stdlib PBKDF2, no extra deps).

Stored format: ``pbkdf2_sha256$<iterations>$<salt b64>$<hash b64>``.
Anything else in the password cell is treated as legacy plaintext, accepted
once and upgraded to a hash on the next successful login.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

PREFIX = "pbkdf2_sha256"
ITERATIONS = 120_000
# Shared starter passwords (also visible in SEED_USERS) — must be changed.
DEFAULT_PASSWORDS = frozenset({"1234", "admin123"})
MIN_LENGTH = 6


def normalize_cell(value) -> str:
    """Sheets sometimes stores 1234 as float → '1234.0'."""
    text = str(value if value is not None else "").strip()
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def is_hashed(stored) -> bool:
    return normalize_cell(stored).startswith(PREFIX + "$")


def hash_password(password: str, *, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt, iterations)
    return "$".join(
        [
            PREFIX,
            str(iterations),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(dk).decode("ascii"),
        ]
    )


def verify_password(stored, given: str) -> bool:
    stored_s = normalize_cell(stored)
    given_s = str(given or "")
    if not stored_s:
        return False
    if not is_hashed(stored_s):
        return hmac.compare_digest(stored_s.encode("utf-8"), given_s.encode("utf-8"))
    try:
        _, iters, salt_b64, hash_b64 = stored_s.split("$", 3)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        dk = hashlib.pbkdf2_hmac("sha256", given_s.encode("utf-8"), salt, int(iters))
    except Exception:
        return False
    return hmac.compare_digest(dk, expected)


def is_default_plaintext(stored) -> bool:
    s = normalize_cell(stored)
    return (not is_hashed(s)) and s in DEFAULT_PASSWORDS


def validate_new_password(username: str, new: str, confirm: str | None = None) -> str | None:
    """Return a Cantonese error message, or None when the password is acceptable."""
    pw = str(new or "")
    if confirm is not None and pw != str(confirm or ""):
        return "兩次輸入嘅新密碼唔一樣"
    if len(pw) < MIN_LENGTH:
        return f"新密碼最少要 {MIN_LENGTH} 個字"
    if pw in DEFAULT_PASSWORDS:
        return "唔可以用預設密碼，請揀過一個"
    if pw.strip().lower() == str(username or "").strip().lower():
        return "密碼唔可以同登入名一樣"
    return None


def temp_password() -> str:
    """Readable one-time password for Leader resets (no 0/O/1/l confusion)."""
    alphabet = "23456789abcdefghjkmnpqrstuvwxyz"
    return "".join(secrets.choice(alphabet) for _ in range(8))
