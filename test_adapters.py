import asyncio
import json
import struct
import unittest
from unittest.mock import Mock, patch, AsyncMock

from cn_account import MainlandAccount, Status
from p2p_source import Bridge, read_video
from playback import Playback


class Challenge(Exception):
    pass


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.account = MainlandAccount("demo", "dummy",
                                       sdk=(Mock(return_value=self.client), Challenge))
        self.addCleanup(self.account.close)

    def test_sms_is_explicit(self):
        self.client.login.side_effect = [Challenge, dict(session_id="synthetic", api_url="api.ys7.com")]
        self.assertEqual(self.account.begin(), Status.CODE)
        self.client.login.assert_called_once_with(sms_code=None)
        with self.assertRaises(ValueError):
            self.account.verify("")
        self.assertEqual(self.account.verify("000000"), Status.READY)
        self.client.login.assert_called_with(sms_code="000000")
        with self.assertRaises(RuntimeError):
            self.account.verify("000000")
        self.assertEqual(self.client.login.call_count, 2)

    def test_repeat_challenge(self):
        self.client.login.side_effect = Challenge
        self.account.begin()
        self.assertEqual(self.account.verify("000000"), Status.FAILED)
        with self.assertRaises(RuntimeError):
            self.account.begin()

    def test_failure_is_terminal(self):
        self.client.login.side_effect = RuntimeError("sensitive response")
        self.assertEqual(self.account.begin(), Status.FAILED)
        self.account.close()
        self.account.close()
        self.client.close_session.assert_called_once()
        self.client.login.assert_called_once()

    def test_unexpected_region(self):
        self.client.login.return_value = dict(session_id="synthetic", api_url="example.invalid")
        self.assertEqual(self.account.begin(), Status.FAILED)


    def test_expiry(self):
        self.client.login.return_value = dict(session_id="synthetic", api_url="api.ys7.com")
        with patch("cn_account.time.monotonic", side_effect=[5, 125]):
            self.account.begin()
            with self.assertRaises(RuntimeError):
                self.account._take_for_playback()
        self.assertEqual(self.account.status, Status.FAILED)

    def test_bad_session(self):
        self.client.login.return_value = dict(session_id="invalid\nheader", api_url="api.ys7.com")
        self.assertEqual(self.account.begin(), Status.FAILED)


class MediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled(self):
        credentials = Mock()
        p = Playback(Bridge("unused", credentials, "DEMO", Mock()))
        p.manual_play()
        self.assertEqual(p.state, "failed")
        credentials.assert_not_called()

    async def test_bad_header(self):
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack(">BI", 5, 2**32 - 1))
        with self.assertRaises(ValueError):
            await read_video(reader, None, None)

    async def test_end_to_end_fake(self):
        reader = asyncio.StreamReader()
        child = Mock(stdout=reader, returncode=0, communicate=AsyncMock())
        child.stdin.drain = AsyncMock()
        av = Mock()
        decoder = av.CodecContext.create.return_value
        decoder.parse.side_effect = [[], ["packet"]]
        decoder.decode.return_value = ["decoded"]
        displayed = asyncio.Event()
        client = Mock()
        client.login.side_effect = [
            Challenge, dict(session_id="synthetic", api_url="api.ys7.com", rf_session_id="unused")
        ]
        account = MainlandAccount("demo", "dummy", sdk=(Mock(return_value=client), Challenge))
        self.addCleanup(account.close)
        self.assertEqual(account.begin(), Status.CODE)
        factory = Bridge("unused", account, "DEMO",
                         lambda frame: displayed.set(), enable_live=True)
        p = Playback(factory)
        with patch.dict("sys.modules", {"av": av}), patch(
                "asyncio.create_subprocess_exec", return_value=child) as launch:
            p.manual_play()
            self.assertEqual(p.state, "failed")
            launch.assert_not_called()
            self.assertEqual(account.verify("000000"), Status.READY)
            p.manual_play()
            unit = struct.pack(">BI", 5, 4) + bytes(4)
            reader.feed_data(unit * 2)
            await asyncio.wait_for(displayed.wait(), 2)
            self.assertEqual(p.state, "playing")
            av.CodecContext.create.assert_called_once_with("hevc", "r")
            p.close()
            with self.assertRaises(RuntimeError):
                factory()
            await asyncio.wait_for(factory.wait_closed(), 2)
            self.assertEqual(p.state, "idle")
            child.communicate.assert_awaited_once()
            child.stdin.write.assert_called_once()
            launch.assert_awaited_once()
            self.assertNotIn("dummy", str(launch.call_args))
            payload = json.loads(child.stdin.write.call_args.args[0])
            self.assertEqual(payload, {"serial": "DEMO", "session": "synthetic"})
            self.assertEqual(account.status, Status.USED)
            p.manual_play()
            self.assertEqual(p.state, "failed")
            launch.assert_awaited_once()
            self.assertEqual(client.login.call_count, 2)

    async def test_cancel_before_spawn(self):
        factory = Bridge("unused", Mock(status=Status.READY), "DEMO", Mock(), enable_live=True)
        p = Playback(factory)
        with patch("asyncio.create_subprocess_exec") as launch:
            p.manual_play()
            p.close()
            await factory.wait_closed()
            launch.assert_not_called()
