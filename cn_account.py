"""Optional mainland account check. Never invoked by the streaming path."""
from enum import Enum
import time


class Status(Enum):
    READY = "authenticated"
    CODE = "verification_required"
    FAILED = "failed"
    CLOSED = "closed"
    USED = "handed_off"


class MainlandAccount:
    """One explicit login and at most one explicit answer. Run off the UI loop."""

    def __init__(self, account, password, *, sdk=None):
        if not account or not password:
            raise ValueError("missing credentials")
        if sdk is None:
            from pyezvizapi.client import EzvizClient
            from pyezvizapi.exceptions import EzvizAuthVerificationCode

            class Client(EzvizClient):
                def send_mfa_code(self, *args, **kwargs):
                    # The SDK requests SMS on a challenge. Never auto-resend.
                    if getattr(self, "_requested_once", False):
                        raise EzvizAuthVerificationCode("challenge repeated")
                    self._requested_once = True
                    return super().send_mfa_code(*args, **kwargs)

            sdk = Client, EzvizAuthVerificationCode
        factory, self._challenge = sdk
        self._client = factory(account=account, password=password,
                               url="api.ys7.com", timeout=10)
        self.status = None
        self._pending = None
        self._deadline = 0.0

    def begin(self):
        if self.status is not None:
            raise RuntimeError("login already attempted")
        return self._login(None)

    def verify(self, code):
        if self.status != Status.CODE:
            raise RuntimeError("no pending challenge")
        if not isinstance(code, str) or not code.isascii() or not code.isdigit():
            raise ValueError("enter the SMS code as digits")
        return self._login(code)

    def _login(self, code):
        self.status = Status.FAILED
        try:
            result = self._client.login(sms_code=code)
            session = result.get("session_id")
            if (isinstance(session, str) and session.isascii() and session.isprintable()
                    and 0 < len(session) <= 4096 and not any(c.isspace() for c in session)
                    and result.get("api_url") == "api.ys7.com"):
                self._pending = session
                self._deadline = time.monotonic() + 120
                self.status = Status.READY
        except self._challenge:
            if code is None:
                self.status = Status.CODE
        except Exception:
            # SDK exceptions may include raw cloud responses.
            pass
        return self.status

    def _take_for_playback(self):
        """One local transfer from a successful login, on the caller's event loop."""
        if self.status != Status.READY or not self._pending:
            raise RuntimeError("mainland sign-in required")
        session, self._pending = self._pending, None
        if time.monotonic() >= self._deadline:
            self.status = Status.FAILED
            raise RuntimeError("sign-in window expired")
        self.status = Status.USED
        return session

    def close(self):
        self._pending = None
        client, self._client = self._client, None
        self.status = Status.CLOSED
        if client is not None:
            client.close_session()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
