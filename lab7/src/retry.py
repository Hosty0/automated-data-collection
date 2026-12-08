"""Классификация HTTP-ошибок и политика повторов."""
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


def classify(status):
    if status is None:
        return 'network', True
    if status == 429:
        return 'rate', True
    if 500 <= status <= 599:
        return 'server', True
    if status == 401:
        return 'auth', False
    if status == 403:
        return 'blocked', False
    if status >= 400:
        return 'client', False
    if status not in (200, 304):
        return 'unexpected', False
    return 'ok', False


def delay(attempt, header=None):
    # Retry-After имеет приоритет, даже если превышает cap backoff.
    if header:
        try:
            return max(0, float(header)), 'Retry-After'
        except ValueError:
            try:
                date = parsedate_to_datetime(header)
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                return max(0, (date - datetime.now(timezone.utc)).total_seconds()), 'Retry-After'
            except (ValueError, TypeError, OverflowError):
                pass
    return random.uniform(0, min(8, 2 ** (attempt - 1))), 'backoff'
