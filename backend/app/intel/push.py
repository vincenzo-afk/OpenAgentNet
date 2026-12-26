"""Web Push notifications (browser notifications) for people who sign in.

A browser that opts in on /account registers its push endpoint against the
account. When a digest is sent, each registered browser also gets a short
notification ("N updates in what you follow") that opens /account. Endpoints
the push service reports as gone (404/410) are deleted.

Needs VAPID keys: run ``python -m app.catalogue vapid-keys`` once and put the
output in the environment (VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT).
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.intel import PushSubscription as PS
from app.models.intel import Subscriber


def public_key() -> str | None:
    return os.environ.get("VAPID_PUBLIC_KEY") or None


def configured() -> bool:
    return bool(public_key() and os.environ.get("VAPID_PRIVATE_KEY") and os.environ.get("VAPID_SUBJECT"))


def generate_keys() -> dict[str, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw_pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    raw_priv = key.private_numbers().private_value.to_bytes(32, "big")
    b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")  # noqa: E731
    return {"VAPID_PUBLIC_KEY": b64(raw_pub), "VAPID_PRIVATE_KEY": b64(raw_priv),
            "VAPID_SUBJECT": "mailto:you@example.org  (replace with a real contact address)"}


# The push services browsers use. This server posts to the address a browser hands over, so any other host
# would let an account holder aim those requests wherever they like.
PUSH_HOSTS = ("fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com", "push.apple.com")


def _push_service(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and parts.netloc.lower() == host
            and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS))


def valid_subscription(sub: Any) -> dict[str, str] | None:
    if not isinstance(sub, dict):
        return None
    endpoint, keys = sub.get("endpoint"), sub.get("keys") if isinstance(sub.get("keys"), dict) else {}
    if not (isinstance(endpoint, str) and len(endpoint) < 2000 and _push_service(endpoint)):
        return None
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    if not (isinstance(p256dh, str) and isinstance(auth, str) and 0 < len(p256dh) < 200 and 0 < len(auth) < 100):
        return None
    return {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}


async def register(db: AsyncSession, subscriber: Subscriber, sub: dict[str, str]) -> None:
    stmt = insert(PS).values(subscriber_id=subscriber.id, **sub)
    stmt = stmt.on_conflict_do_update(index_elements=["endpoint"],
                                      set_={"subscriber_id": subscriber.id, "p256dh": sub["p256dh"], "auth": sub["auth"]})
    await db.execute(stmt)
    await db.commit()


async def unregister(db: AsyncSession, subscriber: Subscriber, endpoint: str) -> None:
    await db.execute(delete(PS).where(PS.subscriber_id == subscriber.id, PS.endpoint == endpoint))
    await db.commit()


async def count(db: AsyncSession, subscriber: Subscriber) -> int:
    return len((await db.execute(select(PS.id).where(PS.subscriber_id == subscriber.id))).all())


def _send_one(sub: PS, payload: dict[str, Any]) -> int:
    from pywebpush import WebPushException, webpush

    try:
        webpush({"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                json.dumps(payload), vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                vapid_claims={"sub": os.environ["VAPID_SUBJECT"]}, ttl=86400)
        return 201
    except WebPushException as exc:
        return getattr(exc.response, "status_code", 0) or 0


async def notify(db: AsyncSession, subscriber: Subscriber, title: str, body: str, url: str) -> dict[str, int]:
    """Send one notification to every browser registered for this account."""
    if not configured():
        return {"sent": 0, "removed": 0}
    subs = (await db.execute(select(PS).where(PS.subscriber_id == subscriber.id))).scalars().all()
    sent = removed = 0
    for s in subs:
        status = await asyncio.to_thread(_send_one, s, {"title": title, "body": body, "url": url})
        if status in (404, 410):
            await db.delete(s)
            removed += 1
        elif 200 <= status < 300:
            sent += 1
    await db.commit()
    return {"sent": sent, "removed": removed}
