"""Login for the hosted copy. Cloudflare Access signs people in; every request's signed token is checked again here.

PUBLIC_HOST empty = running on your own computer (127.0.0.1 only, no login). PUBLIC_HOST set = every request needs a valid token.
"""
import re, sys
import jwt
from core import env

_keys = {}


def public_host(): return env("PUBLIC_HOST").lower()


def team(): return env("CF_ACCESS_TEAM").lower().removeprefix("https://").rstrip("/")


def check_config():
    """Refuse to start half-configured: a public trading page without login must never run."""
    if not public_host(): return
    bad = [k for k in ("CF_ACCESS_TEAM", "CF_ACCESS_AUD", "CF_ACCESS_EMAIL") if not env(k)]
    if bad: sys.exit(f"PUBLIC_HOST set hai par .env me yeh khaali hai: {', '.join(bad)}. Bina login ke app domain par nahi chalega.")
    if not re.fullmatch(r"[a-z0-9-]+\.cloudflareaccess\.com", team()): sys.exit("CF_ACCESS_TEAM aisa hona chahiye: myteam.cloudflareaccess.com")
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", public_host()): sys.exit("PUBLIC_HOST sirf domain hona chahiye, jaise trade.example.com")


def signing_key(token):
    t = team()
    if t not in _keys: _keys[t] = jwt.PyJWKClient(f"https://{t}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600, timeout=10)
    return _keys[t].get_signing_key_from_jwt(token).key


def allowed(token):
    if not token or not (env("CF_ACCESS_AUD") and env("CF_ACCESS_EMAIL") and team()): return False
    try:
        c = jwt.decode(token, signing_key(token), algorithms=["RS256"], audience=env("CF_ACCESS_AUD"), issuer=f"https://{team()}", options={"require": ["exp", "iat", "aud", "iss"]})
    except Exception as e:
        print("access:", type(e).__name__); return False
    return str(c.get("email", "")).lower() in {x.strip().lower() for x in env("CF_ACCESS_EMAIL").split(",") if x.strip()}
