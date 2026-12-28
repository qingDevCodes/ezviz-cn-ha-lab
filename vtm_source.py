"""Experimental mainland personal-account VTM source. No network at import."""
import asyncio
import contextlib
import http.client
import ipaddress
import json
import re
import socket
from socket import socket as _socket
import threading
from time import monotonic
from urllib.parse import urlencode, urlsplit

from cn_account import Status
from diagnostics import Diagnostics


class _Stop(Exception):
    """Never pass an upstream exception, URL or response to the caller."""


def _require(condition):
    if not condition:
        raise _Stop()


def _resource(page, serial):
    """Use the current login's already fetched, normalized page. No second lookup."""
    _require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", serial))
    devices = [d for d in page["deviceInfos"] if d.get("deviceSerial") == serial]
    _require(len(devices) == 1)
    device = devices[0]
    model = " ".join(str(device.get(k, "")) for k in
                     ("deviceType", "deviceModel", "deviceSubCategory", "model",
                      "modelName", "deviceVersion"))
    _require(re.search(r"(?<![A-Z0-9])CB1(?![A-Z0-9])", model.upper()))
    _require("客厅" not in str(device.get("deviceName", "")))
    resources = page.get("resourceInfos", page.get("resources", []))
    matches = [r for r in resources if r.get("deviceSerial") == serial
               and str(r.get("localIndex")) == "1"]
    _require(len(matches) == 1 and "客厅" not in str(matches[0].get("resourceName", "")))
    biz = matches[0].get("streamBizUrl") or ""
    _require(isinstance(biz, str) and len(biz) <= 8192)
    return biz


def _auth_host(value):
    _require(isinstance(value, str) and value.isascii() and value.isprintable())
    parsed = urlsplit(value if "://" in value else "https://" + value)
    _require(parsed.scheme == "https" and parsed.port in (None, 443)
             and parsed.username is None and not parsed.query and not parsed.fragment
             and parsed.path in ("", "/") and parsed.hostname
             and re.fullmatch(r"(?:[a-z0-9-]+\.)+ys7\.com", parsed.hostname))
    return parsed.hostname


def _get(host, path, headers):
    """One verified HTTPS GET. No proxy environment, redirects or HTTP debug."""
    conn = http.client.HTTPSConnection(host, timeout=6)
    conn.set_debuglevel(0)
    try:
        conn.request("GET", path, headers=headers)
        with conn.getresponse() as reply:
            _require(reply.status == 200)
            raw = reply.read(1024 * 1024 + 1)
            _require(len(raw) <= 1024 * 1024)
            data = json.loads(raw)
            _require(isinstance(data, dict))
            if "meta" in data:
                _require(str(data["meta"]["code"]) == "200")
            for key in ("resultCode", "retcode"):
                if key in data:
                    _require(str(data[key]) == "0")
            return data
    finally:
        conn.close()


def _relay(config):
    # Only use the freshly returned public IPv4 endpoint, never a LAN fallback.
    ip = ipaddress.IPv4Address(str(config.get("externalIp") or ""))
    _require(ip.is_global and not ip.is_multicast and not ip.is_reserved)
    port = str(config.get("port", ""))
    _require(re.fullmatch("[0-9]{1,5}", port) and 0 < int(port) <= 65535)
    return str(ip), int(port)


class VtmBridge:
    """Playback factory for one selected camera and a single login handoff."""

    def __init__(self, account, page, serial, display, *, enable_live=False,
                 allow_plain_tcp=False):
        self.account = account
        self._page = page
        self._serial = serial
        self.display = display
        self.enabled = enable_live is True and allow_plain_tcp is True
        self.diagnostics = Diagnostics()
        self.task = None

    def __call__(self):
        if not self.enabled or self.task is not None or self.account.status != Status.READY:
            raise RuntimeError("VTM disabled or unavailable")
        self.diagnostics.phase = "vtm_target"
        try:
            biz = _resource(self._page, self._serial)
        except Exception:
            self.diagnostics.error = "vtm_target"
            raise RuntimeError("VTM target unavailable") from None
        finally:
            self._page = None
        return _Attempt(self, biz)

    async def wait_closed(self):
        if self.task is not None:
            await asyncio.shield(self.task)


class _Attempt:
    def __init__(self, owner, biz):
        self.owner = owner
        self.biz = biz
        self.d = owner.diagnostics
        self.cancel = threading.Event()
        self.sock = None
        self.stream = None

    def start(self, on_frame, on_error):
        self.loop = asyncio.get_running_loop()
        self.on_frame = on_frame
        self.on_error = on_error
        self.d.phase = "vtm_session"
        try:
            self.session = self.owner.account._take_for_playback()
        except Exception:
            self.d.error = "vtm_session"
            raise _Stop() from None
        self.owner.task = self.loop.create_task(self.run())

    def stop(self):
        self.cancel.set()
        sock = self.sock
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

    def step(self, name):
        _require(not self.cancel.is_set())
        self.d.phase = name
        self.d.stages += (name,)

    def connect(self, endpoint, timeout):
        self.step("vtm_connect")
        _require(endpoint == self.endpoint and self.sock is None)
        sock = _socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock = sock
        sock.settimeout(timeout)
        _require(not self.cancel.is_set())
        sock.connect(endpoint)
        return sock

    def bootstrap(self):
        self.step("vtm_sdk")
        from pyezvizapi import cloud_stream, stream
        client = self.owner.account._client
        token = client._token
        self.step("vtm_session")
        _require(token.get("api_url") == "api.ys7.com" and
                 token.get("session_id") == self.session)
        sign = cloud_stream._session_sign(self.session)
        self.step("vtm_auth_host")
        auth = _auth_host(token["service_urls"]["authAddr"])
        self.step("vtm_ticket")
        query = urlencode({"ssid": self.session, "sign": sign})
        result = _get(auth, "/vtdutoken2?" + query, {})
        _require(str(result.get("retcode")) == "0" and isinstance(result.get("tokens"), list))
        ticket = result["tokens"][0]
        _require(isinstance(ticket, str) and 0 < len(ticket) <= 8192)
        self.step("vtm_relay")
        headers = {k: v for k, v in client._session.headers.items()
                   if k.lower() in {"appid", "clienttype", "featurecode", "user-agent",
                                    "clientno", "clientversion", "accept"}}
        headers["sessionId"] = self.session
        serial = self.owner._serial
        path = f"/v3/streaming/query/relay/{serial}/1"
        reply = _get("api.ys7.com", path, headers)
        _require(str(reply["meta"]["code"]) == "200")
        self.step("vtm_endpoint")
        self.endpoint = _relay(reply["streamServerConfig"])
        url = stream.build_vtm_url(*self.endpoint, serial, self.biz, ticket, channel=1)
        self.stream = stream.VtmStreamClient(url, timeout=6, socket_factory=self.connect)
        self.stream.connect()
        self.step("vtm_start")
        info = self.stream.start(max_redirects=0)
        if info.result and info.streamurl:
            self.step("vtm_redirect")
            raise _Stop()
        _require(info.result == 0)
        self.step("vtm_wait_media")

    def deliver(self, frame, done):
        try:
            if not self.cancel.is_set():
                self.owner.display(frame)
                self.d.displayed += 1
                self.on_frame()
        except Exception:
            self.d.error = "vtm_display"
            self.on_error()
        finally:
            done.set()

    def worker(self):
        try:
            self.bootstrap()
            import av
            source = _Packs(self)
            source.prepare()
            self.step("vtm_media")
            self.step("vtm_demux")
            with av.open(source, mode="r", format="mpeg", buffer_size=16384,
                         options={"probesize": "262144", "analyzeduration": "1000000"}) as media:
                video = media.streams.video[0]
                self.d.codec = video.codec_context.name if video.codec_context.name in (
                    "h264", "hevc") else ""
                _require(self.d.codec)
                video.codec_context.thread_count = 1
                self.step("vtm_decode")
                for packet in media.demux(video):
                    _require(not self.cancel.is_set())
                    self.d.packets += 1
                    for frame in packet.decode():
                        self.d.frames += 1
                        done = threading.Event()
                        self.loop.call_soon_threadsafe(self.deliver, frame, done)
                        _require(done.wait(2) and not self.cancel.is_set())
        except Exception:
            if not self.cancel.is_set():
                self.d.error = self.d.phase
        finally:
            for item in (self.stream, self.sock):
                try:
                    if item is not None:
                        item.close()
                except Exception:
                    self.d.cleanup_failed = True
            self.sock = self.stream = self.session = self.biz = None

    async def run(self):
        start = monotonic()
        try:
            await asyncio.to_thread(self.worker)
            if not self.cancel.is_set():
                self.on_error()
        finally:
            self.stop()
            self.d.finish(start)


class _Packs:
    """Read only clear MPEG-PS. Never save media or follow external URLs."""

    def __init__(self, attempt):
        self.attempt = attempt
        self.packets = iter(attempt.stream.iter_packets())
        self.buf = bytearray()

    def pull(self):
        _require(not self.attempt.cancel.is_set())
        packet = next(self.packets, None)
        if packet is None:
            return False
        if packet.encrypted:
            self.attempt.step("vtm_encrypted")
            raise _Stop()
        _require(0 < len(packet.body) <= 4 * 1024 * 1024)
        self.attempt.d.units += 1
        self.buf.extend(packet.body)
        return True

    def prepare(self):
        while len(self.buf) < 4:
            _require(self.pull())
        if self.buf.startswith(b"IMKH"):
            while len(self.buf) < 44:
                _require(self.pull())
            del self.buf[:40]
        if self.buf[0] >> 6 == 2:
            self.attempt.step("vtm_rtp_unsupported")
            raise _Stop()
        if not self.buf.startswith(b"\x00\x00\x01\xba"):
            self.attempt.step("vtm_format")
            raise _Stop()

    def read(self, size):
        if self.attempt.cancel.is_set() or (not self.buf and not self.pull()):
            return b""
        chunk = bytes(self.buf[:size])
        del self.buf[:size]
        return chunk
