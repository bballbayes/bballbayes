"""Bounded, authenticated HTTPS transport for a separately activated broker."""

from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
import os
import re
import signal
import ssl
import stat
import time

from scripts.prospective.contracts import GAME_ROUTES, MAX_BYTES, ROUTES, Rejected, decode_json
from scripts.prospective.dispatcher import CONCURRENT, MONTHLY, FixtureResponse
from scripts.check_cbbd_coverage import API_HOST

ERROR_LIMIT = 1024
QUOTA_ERRORS = {
    "monthly call quota exceeded.": MONTHLY,
    "too many concurrent requests for this endpoint.": CONCURRENT,
}
TARGET = re.compile(r"/[A-Za-z0-9/]+(?:\?[A-Za-z0-9_.%&=+~-]+)?", re.ASCII)


class TransportRejected(Rejected):
    """Transport rejected before raw promotion. Details stay credential free."""


class ResponseTooLarge(TransportRejected):
    pass


def credential(directory):
    """Read only the systemd credential, after the broker has checked its permit."""
    root = Path(directory)
    if not root.is_absolute() or root.resolve() != root:
        raise TransportRejected("Credential directory must be canonical.")
    fd = os.open(root / "cbbd-api-key", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.getuid())
                or info.st_mode & 0o077 or info.st_size > 4096):
            raise TransportRejected("Unsafe systemd credential file.")
        token = stream.read(4097).rstrip(b"\r\n")
    if not re.fullmatch(rb"[!-~]{1,4096}", token):
        raise TransportRejected("Invalid systemd credential format.")
    return token.decode("ascii")


def retry_after(value):
    if value and value.isascii() and value.isdecimal() and len(value) <= 9:
        return int(value)
    try:
        date = parsedate_to_datetime(value)
        return max(0, int((date - datetime.now(timezone.utc)).total_seconds()) + 1)
    except (TypeError, ValueError, OverflowError):
        return 0


def classify_429(body):
    try:
        decoded = decode_json(body)
        if isinstance(decoded, dict):
            decoded = decoded.get("message", decoded.get("error"))
    except Rejected:
        try:
            decoded = body.decode("ascii")
        except UnicodeDecodeError:
            return None
    return QUOTA_ERRORS.get(decoded.strip().lower()) if isinstance(decoded, str) else None


def check_target(target, extra_routes=()):
    if not isinstance(target, str) or not TARGET.fullmatch(target):
        raise TransportRejected("Invalid provider request target.")
    path, _, query = target.partition("?")
    if (path in ROUTES or path in extra_routes) and path not in GAME_ROUTES:
        if path != "/info" or not query:
            return
    prefix, _, identifier = path.rpartition("/")
    if prefix not in GAME_ROUTES or not identifier.isdecimal() or not 0 < int(identifier) <= 2147483647 or query:
        raise TransportRejected("Provider route is outside the approved contract.")


@contextmanager
def alarm_deadline(seconds):
    """Bound resolver and socket operations in the single-threaded broker."""
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise TransportRejected("Unexpected timer already active in the dispatcher.")

    def elapsed(_number, _frame):
        raise TimeoutError("Provider transport deadline elapsed.")

    previous = signal.signal(signal.SIGALRM, elapsed)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


class HttpsTransport:
    def __init__(self, load_credential, *, factory=HTTPSConnection, monotonic=time.monotonic, extra_routes=()):
        self.load_credential = load_credential
        self.factory = factory
        self.monotonic = monotonic
        self.extra_routes = extra_routes
        self.tls = ssl.create_default_context(cafile="/etc/ssl/certs/ca-certificates.crt")

    def remaining(self, deadline):
        remaining = deadline - self.monotonic()
        if remaining <= 0:
            raise TimeoutError("Transport deadline elapsed.")
        return remaining

    def __call__(self, target, deadline):
        check_target(target, self.extra_routes)
        self.remaining(deadline)
        key = self.load_credential()
        connection = self.factory(API_HOST, port=443, context=self.tls, timeout=self.remaining(deadline))
        try:
            with alarm_deadline(self.remaining(deadline)):
                connection.connect()
                stream_socket = connection.sock
                stream_socket.settimeout(self.remaining(deadline))
                connection.request("GET", target, headers={
                    "Authorization": f"Bearer {key}", "Accept": "application/json", "Accept-Encoding": "identity",
                    "Connection": "close",
                })
                stream_socket.settimeout(self.remaining(deadline))
                with connection.getresponse() as response:
                    return self.read(response, stream_socket, deadline, key)
        except (ssl.SSLCertVerificationError, ssl.SSLError):
            raise TransportRejected("Provider TLS verification failed.") from None
        except (OSError, HTTPException):
            raise ConnectionError("Provider transport failed before full response.") from None
        finally:
            connection.close()

    def read(self, response, stream_socket, deadline, key):
        remaining = response.getheader("X-CallLimit-Remaining")
        retry = retry_after(response.getheader("Retry-After"))
        if response.status == 429:
            stream_socket.settimeout(self.remaining(deadline))
            message = response.read(ERROR_LIMIT + 1)
            rate_limit = classify_429(message) if len(message) <= ERROR_LIMIT else None
            return FixtureResponse(response.status, remaining=remaining, rate_limit=rate_limit,
                                   retry_after_seconds=retry)
        if response.status != 200:
            return FixtureResponse(response.status, remaining=remaining, retry_after_seconds=retry)
        encoding = response.getheader("Content-Encoding", "identity").lower()
        content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
        length = response.getheader("Content-Length")
        if encoding != "identity" or content_type != "application/json":
            raise TransportRejected("Unexpected provider response representation.")
        if length is not None and (not length.isascii() or not length.isdecimal() or len(length) > 8):
            raise TransportRejected("Invalid provider response length.")
        expected = int(length) if length is not None else None
        if expected is not None and expected > MAX_BYTES:
            raise ResponseTooLarge("Provider response is too large.")
        chunks = []
        size = 0
        while True:
            stream_socket.settimeout(self.remaining(deadline))
            chunk = response.read1(min(65536, MAX_BYTES - size + 1))
            self.remaining(deadline)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise ResponseTooLarge("Provider response is too large.")
            chunks.append(chunk)
        if key.encode("ascii") in b"".join(chunks):
            raise TransportRejected("Provider response includes credential material.")
        return FixtureResponse(response.status, tuple(chunks), remaining=remaining,
                               retry_after_seconds=retry, expected_bytes=expected)
