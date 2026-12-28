"""No credentials, network, camera, HA instance, fixtures or media files."""
import asyncio
import base64
from fractions import Fraction
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from cn_account import MainlandAccount, Status
from playback import Playback
from vtm_source import VtmBridge, _auth_host, _relay, _resource, _Stop, _get

try:
    import av
    from pyezvizapi import stream
except ImportError:
    stream = None


def sample():
    return dict(deviceInfos=[dict(deviceSerial="demo", deviceModel="CS-CB1")],
                resources=[dict(deviceSerial="demo", localIndex=1, resourceId="test")])


def signed_in():
    session = "test." + base64.urlsafe_b64encode(b'{"s":"synthetic"}').decode() + ".test"
    token = dict(session_id=session, api_url="api.ys7.com",
                 service_urls={"authAddr": "auth.ys7.com"})
    client = SimpleNamespace(_token=token, _session=SimpleNamespace(headers={}),
                             login=Mock(return_value=token), close_session=Mock())
    value = MainlandAccount("fake", "fake", sdk=(Mock(return_value=client), ValueError))
    assert value.begin() == Status.READY
    return value


class GuardTests(unittest.TestCase):
    def test_opt_in(self):
        for flags in ({}, {"enable_live": True}, {"allow_plain_tcp": True}):
            account = signed_in()
            with self.assertRaises(RuntimeError):
                VtmBridge(account, sample(), "demo", Mock(), **flags)()
            self.assertEqual(account.status, Status.READY)

    def test_target(self):
        for field in ("resources", "deviceInfos"):
            page = sample()
            page[field] *= 2
            with self.assertRaises(_Stop):
                _resource(page, "demo")
        for change in (dict(deviceName="客厅监控"), dict(deviceModel="CB10")):
            page = sample()
            page["deviceInfos"][0].update(change)
            with self.assertRaises(_Stop):
                _resource(page, "demo")
        page = sample()
        page["resources"][0]["localIndex"] = 2
        with self.assertRaises(_Stop):
            _resource(page, "demo")

    def test_origins(self):
        for addr in ("http://auth.ys7.com", "auth.ys7.com.invalid", "https://user@auth.ys7.com",
                     "https://auth.ys7.com/path", None):
            with self.assertRaises(_Stop):
                _auth_host(addr)
        for addr in ("127.0.0.1", "192.0.2.1", "224.0.0.1", "localhost"):
            with self.assertRaises((_Stop, ValueError)):
                _relay({"externalIp": addr, "port": 1})

    def test_http_closed_on_error(self):
        with patch("vtm_source.http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value.__enter__.return_value
            response.status = 302
            with self.assertRaises(_Stop):
                _get("example.invalid", "/", {})
            response.status = 200
            response.read.return_value = b'{"meta":{"code":403},"retcode":0}'
            with self.assertRaises(_Stop):
                _get("example.invalid", "/", {})
            self.assertEqual(factory.return_value.request.call_count, 2)
            self.assertEqual(factory.return_value.close.call_count, 2)


class Wire:
    def __init__(self, raw):
        self.raw = io.BytesIO(raw)
        self.closed = False
        self.sent = 0

    def sendall(self, data):
        self.sent += 1

    def recv(self, size):
        return self.raw.read(min(size, 197))

    def close(self):
        self.closed = True

    def settimeout(self, *_):
        pass

    def shutdown(self, *_):
        self.close()

    def connect(self, *_):
        pass


def movie():
    out = io.BytesIO()
    with av.open(out, "w", format="mpeg") as mux:
        video = mux.add_stream("libx264", rate=25)
        video.codec_context.width = video.codec_context.height = 96
        video.codec_context.pix_fmt = "yuv420p"
        video.codec_context.thread_count = 1
        video.codec_context.options = {"preset": "ultrafast", "tune": "zerolatency"}
        for i in range(80):
            frame = av.VideoFrame(96, 96, "yuv420p")
            frame.pts, frame.time_base = i, Fraction(1, 25)
            for index, plane in enumerate(frame.planes):
                plane.update(bytes([i + 32 if index == 0 else 128]) * plane.buffer_size)
            for packet in video.encode(frame):
                mux.mux(packet)
        for packet in video.encode(None):
            mux.mux(packet)
    return b"IMKH" + bytes(36) + out.getvalue()


@unittest.skipUnless(stream, "optional mainland SDK and PyAV required")
class OfflineFlow(unittest.IsolatedAsyncioTestCase):
    async def play(self, payload, *, encrypted=False, response=b"\x08\x00", failure=False):
        def packet(data):
            return stream.encode_vtm_packet(data, channel=11 if encrypted else 1, message_code=0)
        raw = stream.encode_vtm_packet(response, message_code=stream.VtmMessageCode.STREAMINFO_RSP)
        raw += b"".join(packet(payload[i:i+19]) for i in range(0, len(payload), 19))
        wire = Wire(raw)
        account = signed_in()
        delivered = []

        def display(frame):
            delivered.append(frame.width)
            if len(delivered) == 3:
                player.close()

        bridge = VtmBridge(account, sample(), "demo", display,
                           enable_live=True, allow_plain_tcp=True)
        player = Playback(bridge)
        replies = [dict(retcode=0, tokens=["private"]),
                   dict(meta=dict(code=200), streamServerConfig=dict(externalIp="1.1.1.1", port=1234))]
        with patch("vtm_source._get", side_effect=ValueError("private") if failure else replies) as get, \
                patch("vtm_source._socket", return_value=wire) as tcp:
            self.assertTrue(player.manual_play())
            await asyncio.wait_for(bridge.wait_closed(), 8)
            self.assertEqual(get.call_count, 1 if failure else 2)
            self.assertEqual(tcp.call_count, 0 if failure else 1)
            if not failure:
                self.assertEqual(get.call_args_list[1].args[1], "/v3/streaming/query/relay/demo/1")
                self.assertTrue(wire.closed)
                self.assertEqual(wire.sent, 1)
        account._client.login.assert_called_once()
        self.assertEqual(account.status, Status.USED)
        report = bridge.diagnostics.report(player.state)
        self.assertNotIn("private", str(report))
        self.assertNotIn("synthetic", str(report))
        self.assertNotIn("demo", str(report))
        return report, delivered

    async def test_decoded(self):
        report, delivered = await self.play(movie())
        self.assertEqual(delivered, [96] * 3, report)
        self.assertEqual(report["result"], "frames_delivered")

    async def test_stops(self):
        for args, want in [({"encrypted": True}, "vtm_encrypted"),
                           ({"failure": True}, "vtm_ticket"),
                           ({"response": b"\x08\x01"}, "vtm_start"),
                           ({"response": b"\x08\x01\x3a\x01x\x2a\x01y"}, "vtm_redirect"),
                           ({}, "vtm_rtp_unsupported")]:
            report, frames = await self.play(b"\x80abc", **args)
            self.assertEqual(report["result"], want)
            self.assertFalse(frames)


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_armed_once(self):
        from ha_vtm import ManualPreview
        from unittest.mock import AsyncMock
        preview = ManualPreview("demo")
        req = SimpleNamespace(transport=Mock())
        req.transport.is_closing.return_value = False
        response = SimpleNamespace(prepare=AsyncMock(), write=AsyncMock())
        response.write.side_effect = lambda _: preview.close()
        web = SimpleNamespace(HTTPForbidden=PermissionError, HTTPConflict=RuntimeError,
                              StreamResponse=Mock(return_value=response))
        with patch.dict("sys.modules", {"aiohttp": SimpleNamespace(web=web)}), \
                patch("ha_vtm.VtmBridge") as factory, patch("ha_vtm._jpeg", return_value=b"frame"):
            factory.return_value.wait_closed = AsyncMock()

            def start(on_frame, on_error):
                factory.call_args.args[3](object())
                on_frame()

            factory.return_value.return_value.start.side_effect = start
            with self.assertRaises(PermissionError):
                await preview.stream(req)
            factory.assert_not_called()
            preview.arm(signed_in(), sample(), enable_live=True, allow_plain_tcp=True)
            self.assertIs(await preview.stream(req), response)
            self.assertIn(b"Content-Length: 5\r\n\r\nframe", response.write.call_args.args[0])
            factory.return_value.wait_closed.assert_awaited_once()
            factory.return_value.return_value.stop.assert_called_once()
            with self.assertRaises(PermissionError):
                await preview.stream(req)

    async def test_close_disarms(self):
        from ha_vtm import ManualPreview
        preview = ManualPreview("demo")
        with self.assertRaises(RuntimeError):
            preview.arm(signed_in(), sample())
        preview.arm(signed_in(), sample(), enable_live=True, allow_plain_tcp=True)
        with self.assertRaises(RuntimeError):
            preview.arm(signed_in(), sample(), enable_live=True, allow_plain_tcp=True)
        preview.close()
        self.assertIsNone(preview._pending)
