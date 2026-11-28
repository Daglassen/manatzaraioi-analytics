"""Server-only Yahoo OAuth helpers. Never log requests, responses, or these objects."""

from dataclasses import dataclass
import hashlib
import hmac
import math
import re
import secrets
import threading
import time
from urllib.parse import urlencode

import requests


REDIRECT_URI = "https://manatzaraioi-analytics.streamlit.app/"
AUTHORIZE_URL = "https://api.login.yahoo.com/oauth2/request_auth"
TOKEN_URL = "https://api.login.yahoo.com/oauth2/get_token"
API_BASE = "https://fantasysports.yahooapis.com/fantasy/v2"
USER_URL = API_BASE + "/users;use_login=1"
CALLBACK_KEYS = ("code", "state", "error", "error_description", "error_uri")


class SafeError(Exception):
    """Only fixed, public-safe messages may be used with this exception."""


@dataclass(frozen=True, repr=False)
class Settings:
    client_id: str
    client_secret: str
    app_password: str
    allowed_guid: str | None
    discovery_enabled: bool = False
    owner_setup_password: str | None = None

    @classmethod
    def from_secrets(cls, values):
        names = (
            "YAHOO_CLIENT_ID", "YAHOO_CLIENT_SECRET", "APP_ACCESS_PASSWORD",
        )
        fields = [values.get(name) for name in names]
        if any(not isinstance(value, str) or not value.strip() for value in fields):
            raise SafeError("Required Cloud Secrets are missing. See the README setup instructions.")
        if len(fields[2]) < 32:
            raise SafeError("APP_ACCESS_PASSWORD must contain at least 32 characters.")
        allowed_guid = values.get("YAHOO_ALLOWED_USER_GUID")
        if allowed_guid is not None and not valid_guid(allowed_guid):
            raise SafeError("YAHOO_ALLOWED_USER_GUID must be a nonempty account identifier.")
        enabled = values.get("YAHOO_GUID_DISCOVERY_ENABLED", False)
        if not isinstance(enabled, bool):
            raise SafeError("YAHOO_GUID_DISCOVERY_ENABLED must be a TOML boolean.")
        # A configured allowlist always disables discovery, even if the flag is stale.
        enabled = enabled and allowed_guid is None
        owner_password = values.get("OWNER_SETUP_PASSWORD") if enabled else None
        if enabled and (not isinstance(owner_password, str) or len(owner_password) < 32
                        or password_matches(owner_password, fields[2])):
            raise SafeError("Discovery requires a separate OWNER_SETUP_PASSWORD of at least 32 characters.")
        return cls(*fields, allowed_guid, enabled, owner_password)


def valid_guid(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) is not None


@dataclass(frozen=True, repr=False)
class Discovery:
    guid: str
    expires_at: float


def owner_setup_active(session, settings):
    return (settings.discovery_enabled and settings.allowed_guid is None
            and time.monotonic() < session.get("yahoo_setup_until", 0))


def password_matches(candidate, expected):
    # Digest first so Unicode input is safe and comparisons use equal-length bytes.
    return hmac.compare_digest(_digest(candidate), _digest(expected))


@dataclass(frozen=True, repr=False)
class Pending:
    state: str
    claim_secret: str


@dataclass(repr=False)
class _Transaction:
    claim_hash: bytes
    expires_at: float
    received: bool = False
    code: str | None = None
    denied: bool = False


def _digest(value):
    return hashlib.sha256(value.encode()).digest()


class TransactionStore:
    """Bounded process-local rendezvous; codes only, never access/refresh tokens.

    The callback can submit a code using state, but only the original session's
    independent claim secret can retrieve it. All transitions are atomic.
    """

    def __init__(self, ttl=300, capacity=128, clock=time.monotonic):
        self._ttl = ttl
        self._capacity = capacity
        self._clock = clock
        self._lock = threading.Lock()
        self._transactions = {}

    def _prune(self):
        now = self._clock()
        for key in list(self._transactions):
            if self._transactions[key].expires_at <= now:
                del self._transactions[key]

    def begin(self):
        with self._lock:
            self._prune()
            if len(self._transactions) >= self._capacity:
                raise SafeError("Too many pending connections. Please try again later.")
            pending = Pending(secrets.token_urlsafe(32), secrets.token_urlsafe(32))
            self._transactions[_digest(pending.state)] = _Transaction(
                _digest(pending.claim_secret), self._clock() + self._ttl,
            )
            return pending

    def receive(self, params):
        """params maps query names to lists; reject ambiguous callback URLs."""
        if any(key in params and len(params[key]) != 1 for key in CALLBACK_KEYS):
            raise SafeError("Invalid Yahoo callback. Start a new connection.")
        state = params.get("state", [""])[0]
        code = params.get("code", [""])[0]
        error = params.get("error", [""])[0]
        if (not state or len(state) > 128 or len(code) > 4096
                or bool(code) == bool(error)):
            raise SafeError("Invalid Yahoo callback. Start a new connection.")
        with self._lock:
            self._prune()
            item = self._transactions.get(_digest(state))
            if item is None or item.received:
                raise SafeError("Unknown, expired, or already used OAuth state. Start again.")
            item.received = True
            item.code = code if code else None
            item.denied = bool(error)

    def claim(self, pending):
        with self._lock:
            self._prune()
            key = _digest(pending.state)
            item = self._transactions.get(key)
            if item is None or not hmac.compare_digest(
                item.claim_hash, _digest(pending.claim_secret),
            ):
                raise SafeError("Connection expired or unavailable. Start again.")
            if not item.received:
                return None
            # Consume before network I/O: reruns and concurrent claims cannot exchange twice.
            del self._transactions[key]
            if item.denied:
                raise SafeError("Yahoo authorization was declined or unavailable. Start again.")
            return item.code

    def cancel(self, pending):
        with self._lock:
            self._prune()
            key = _digest(pending.state)
            item = self._transactions.get(key)
            if item is not None and hmac.compare_digest(
                item.claim_hash, _digest(pending.claim_secret),
            ):
                del self._transactions[key]


def authorization_url(settings, pending):
    return AUTHORIZE_URL + "?" + urlencode({
        "client_id": settings.client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": pending.state,
    })


@dataclass(frozen=True, repr=False)
class Tokens:
    access_token: str
    expires_at: float

    def expired(self):
        return time.monotonic() >= self.expires_at


def _http_json(method, url, *, token_exchange=False, **kwargs):
    """Fixed endpoints only. No redirects, retries, HTTP debugging, or raw errors."""
    stage = "Yahoo token exchange" if token_exchange else "Yahoo Fantasy API GET /users;use_login=1"
    try:
        with requests.Session() as session:
            # Do not let local .netrc credentials override the Bearer header.
            session.trust_env = False
            with session.request(
                method, url, timeout=(5, 20), allow_redirects=False, **kwargs,
            ) as response:
                status = response.status_code
                if status != 200:
                    if "additional_authorization_required" in response.text[:8192]:
                        message = "Yahoo Fantasy API approval or permissions are required. Check the app's Yahoo access approval."
                    elif status == 401:
                        message = "Yahoo rejected authentication. Reconnect; if this persists, check Fantasy API approval and permissions."
                    elif status == 403:
                        message = "Yahoo denied access. Check account permissions and Fantasy API approval."
                    elif status == 429:
                        message = "Yahoo rate limit reached. Wait before trying again; no automatic retry was made."
                    elif status >= 500:
                        message = "Yahoo is temporarily unavailable. Try again later."
                    elif token_exchange:
                        message = "Yahoo could not complete authorization. Start a new connection and check app configuration."
                    else:
                        message = "Yahoo could not complete the read-only request."
                    raise SafeError(f"{stage}: {message} (HTTP {status})")
                data = response.json()
                if not isinstance(data, dict):
                    raise SafeError("Yahoo returned an unexpected response.")
                return data
    except requests.Timeout:
        raise SafeError("Yahoo request timed out. No automatic retry was made.") from None
    except requests.RequestException:
        raise SafeError("Could not securely reach Yahoo. Try again later.") from None
    except ValueError:
        raise SafeError("Yahoo returned an unreadable response.") from None


def exchange_code(settings, code):
    data = _http_json(
        "POST", TOKEN_URL, token_exchange=True,
        auth=(settings.client_id, settings.client_secret),
        headers={"Accept": "application/json"},
        data={"grant_type": "authorization_code", "code": code,
              "redirect_uri": REDIRECT_URI},
    )
    access = data.get("access_token")
    lifetime = data.get("expires_in")
    if (not isinstance(access, str) or not access or "\r" in access or "\n" in access
            or str(data.get("token_type", "")).lower() != "bearer"
            or isinstance(lifetime, bool)
            or not isinstance(lifetime, (int, float))
            or not math.isfinite(lifetime) or lifetime <= 30):
        raise SafeError("Yahoo returned an invalid token response. Reconnect.")
    # Deliberately discard any refresh token. This test requires reconnection on expiry.
    return Tokens(access, time.monotonic() + lifetime - 30)


def fetch_user_guid(tokens):
    """One fixed read-only GET. Only return the strictly validated GUID."""
    if tokens.expired():
        raise SafeError("Yahoo connection expired. Disconnect and reconnect.")
    data = _http_json(
        "GET", USER_URL,
        params={"format": "json"},
        headers={"Authorization": "Bearer " + tokens.access_token,
                 "Accept": "application/json"},
    )
    try:
        users = data["fantasy_content"]["users"]
        user = users["0"]["user"]
        if type(users["count"]) is not int or users["count"] != 1:
            raise ValueError
        if any(key.isdigit() and key != "0" for key in users):
            raise ValueError
        # Yahoo's bare user resource may be an object; with subresources it is
        # a list of metadata and subresource objects. Never recursively search
        # for a GUID: nested league managers may describe a different account.
        parts = [user] if isinstance(user, dict) else user
        if not isinstance(parts, list) or any(not isinstance(part, dict) for part in parts):
            raise ValueError
        guids = [part["guid"] for part in parts if "guid" in part]
        if len(guids) != 1 or not valid_guid(guids[0]):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SafeError("Yahoo returned an unexpected user response. Access remains blocked.") from None
    return guids[0]


def test_authorized_user(tokens, allowed_guid):
    """Fail closed without a manually configured allowlist; never auto-enroll."""
    if not valid_guid(allowed_guid):
        raise SafeError("Account setup is incomplete. Access remains blocked.")
    guid = fetch_user_guid(tokens)
    if not hmac.compare_digest(guid.encode(), allowed_guid.encode()):
        raise SafeError("This Yahoo account is not authorized for this application.")


def disconnect(session, store):
    pending = session.pop("yahoo_pending", None)
    if pending is not None:
        store.cancel(pending)
    # Also lock the operator gate and discard any password widget state.
    for key in ("yahoo_tokens", "yahoo_verified", "operator_authenticated", "operator_password",
                "yahoo_pending_mode", "yahoo_setup_until", "yahoo_discovery", "owner_setup_password"):
        session.pop(key, None)
