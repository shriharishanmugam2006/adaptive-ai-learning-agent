"""Password hashing and input validation utilities."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Tuple

_PBKDF2_ALGORITHM = "sha256"
_PBKDF2_ITERATIONS = 260_000
_SALT_BYTES = 16

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random salt.

    Stored format: ``pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>``
    """
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        _PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_{_PBKDF2_ALGORITHM}${_PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash in constant time."""
    if not password or not stored_hash:
        return False
    try:
        scheme, iter_str, salt_hex, expected_hex = stored_hash.split("$")
        if scheme != f"pbkdf2_{_PBKDF2_ALGORITHM}":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except (ValueError, TypeError):
        return False

    actual = hashlib.pbkdf2_hmac(
        _PBKDF2_ALGORITHM,
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(actual, expected)


def validate_registration(
    full_name: str,
    username: str,
    email: str,
    password: str,
    confirm_password: str,
) -> Tuple[bool, str]:
    """Validate user registration fields. Returns ``(is_valid, error_message)``."""
    full_name = (full_name or "").strip()
    username = (username or "").strip()
    email = (email or "").strip().lower()

    if len(full_name) < 2:
        return False, "Full name must be at least 2 characters long."
    if len(full_name) > 80:
        return False, "Full name must be 80 characters or fewer."
    if not _USERNAME_RE.match(username):
        return (
            False,
            "Username must be 3–32 characters and use only letters, numbers, '.', '_', or '-'.",
        )
    if not _EMAIL_RE.match(email):
        return False, "Please enter a valid email address."
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return False, "Password must contain at least one letter and one number."
    if password != confirm_password:
        return False, "Passwords do not match."
    return True, ""


def sanitize_username_base(email: str, full_name: str = "") -> str:
    """Generate a valid base username (3–26 chars) from Google email or display name."""
    raw = (email.split("@", 1)[0] if email and "@" in email else full_name) or "student"
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._-")
    if len(cleaned) < 3:
        cleaned = f"student_{cleaned}".strip("_")
    return cleaned[:26]


def validate_login(identifier: str, password: str) -> Tuple[bool, str]:
    """Validate login inputs. Identifier may be username or email."""
    if not (identifier or "").strip():
        return False, "Please enter your username or email."
    if not password:
        return False, "Please enter your password."
    return True, ""
