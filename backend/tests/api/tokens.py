"""Makes login tokens like Clerk's, signed with a key that only exists during the tests.

Not in conftest.py on purpose: pytest and an import can each load that file, which would
make two different keys.
"""
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from core.config import settings

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make_token(user_id, key=KEY, **claims):
    defaults = {"sub": user_id, "iss": settings.CLERK_ISSUER, "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    return jwt.encode(defaults | claims, key, algorithm="RS256")
