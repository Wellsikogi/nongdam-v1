"""Load and deterministically distribute auction API keys without exposing them."""

import os
import re
from datetime import date


def _split_keys(value):
    return [key.strip() for key in re.split(r"[,;\n]+", value or "") if key.strip()]


def load_auction_service_keys(environ=None):
    environ = os.environ if environ is None else environ
    keys = _split_keys(environ.get("AUCTION_PUBLIC_DATA_KEYS", ""))

    numbered = []
    for index in range(1, 21):
        value = str(environ.get(f"AUCTION_PUBLIC_DATA_KEY_{index}", "")).strip()
        if value:
            numbered.append(value)
    keys.extend(numbered)

    fallback = str(environ.get("PUBLIC_DATA_KEY", "")).strip()
    if not keys and fallback:
        keys.append(fallback)

    return list(dict.fromkeys(keys))


def auction_key_slot(settlement_date, key_count):
    """Assign consecutive Monday-Saturday trading days to consecutive key slots."""
    if key_count <= 0:
        raise ValueError("key_count must be positive")
    if isinstance(settlement_date, str):
        settlement_date = date.fromisoformat(settlement_date)
    trading_day_number = settlement_date.toordinal() - settlement_date.toordinal() // 7
    return trading_day_number % key_count


def select_auction_service_key(settlement_date, keys):
    if not keys:
        raise RuntimeError(
            "경매 API 키가 없습니다. AUCTION_PUBLIC_DATA_KEYS 또는 "
            "PUBLIC_DATA_KEY를 설정하세요."
        )
    slot = auction_key_slot(settlement_date, len(keys))
    return keys[slot], slot
