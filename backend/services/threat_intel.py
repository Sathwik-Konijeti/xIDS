import os
from datetime import datetime, timedelta, timezone

import requests
from sqlalchemy.orm import Session

ABUSEIPDB_KEY = os.getenv("ABUSEIPDB_API_KEY")
CACHE_TTL_HOURS = 24


def utc_now() -> datetime:
    # the DateTime columns carry no timezone, so store and compare naive UTC
    return datetime.now(timezone.utc).replace(tzinfo=None)


def check_ip(ip: str, db: Session) -> dict:
    try:
        # lazy import to avoid circular
        from models import IPReputation

        # check cache first
        cached = db.query(IPReputation).filter(IPReputation.ip_address == ip).first()
        if cached and cached.expires_at > utc_now():
            return {"abuse_score": cached.abuse_score, "cached": True}

        # call abuseipdb
        response = requests.get(
            "https://api.abuseipdb.com/api/v2/check",
            headers={"Key": ABUSEIPDB_KEY, "Accept": "application/json"},
            params={"ipAddress": ip, "maxAgeInDays": 90},
            timeout=5,
        )
        # a failed lookup is unknown, never "clean", and is not cached
        response.raise_for_status()
        score = response.json()["data"]["abuseConfidenceScore"]

        # upsert cache
        if not cached:
            cached = IPReputation(ip_address=ip)
            db.add(cached)
        cached.abuse_score = score
        cached.checked_at = utc_now()
        cached.expires_at = utc_now() + timedelta(hours=CACHE_TTL_HOURS)
        db.commit()

        return {"abuse_score": score, "cached": False}

    except Exception as e:
        print(f"AbuseIPDB lookup failed: {type(e).__name__}: {e}")
        return {"abuse_score": None, "cached": False, "error": str(e)}
