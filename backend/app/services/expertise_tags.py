"""Concurrency control shared by manual and harvested canonical tags."""
from __future__ import annotations

import hashlib
from collections.abc import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def lock_expertise_labels(session: AsyncSession, labels: Iterable[str]) -> None:
    """Lock the complete label set before lookup, until commit or rollback.

    Labels may not have rows yet, so row locks cannot protect their creation.
    Match the existing strip/lower identity rule without rewriting stored labels.
    Both write paths acquire all keys in the same order to avoid lock inversion.
    These transaction locks also release automatically on connection loss.
    """
    keys = {
        int.from_bytes(hashlib.blake2b(
            ("expertise-tag:" + label.strip().lower()).encode("utf-8"), digest_size=8,
        ).digest(), "big", signed=True)
        for label in labels if label.strip()
    }
    for key in sorted(keys):
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
