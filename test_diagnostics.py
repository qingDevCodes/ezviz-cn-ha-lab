"""Synthetic events only. Never create a real process or network connection."""
import asyncio
import struct
import unittest
from unittest.mock import AsyncMock, Mock, patch

from cn_account import Status
from p2p_source import Bridge
from playback import Playback

UNIT = struct.pack(">BI", 5, 4) + bytes(4)


class DiagnosisTests(unittest.IsolatedAsyncioTestCase):
    async def attempt(self, data=b"", events=b"", decode=None, emit=None, parse=None):
        reader = asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        child = Mock(stdout=reader, returncode=1,
                     communicate=AsyncMock(return_value=(b"", events)))
        child.stdin.drain = AsyncMock()
        av = Mock()
        decoder = av.CodecContext.create.return_value
        decoder.parse = parse or Mock(return_value=["packet"])
        decoder.decode = decode or Mock(return_value=["frame"])
        account = Mock(status=Status.READY)
        account._take_for_playback.return_value = "synthetic"
        factory = Bridge("unused", account, "DEMO", emit or Mock(), enable_live=True)
        player = Playback(factory)
        with patch.dict("sys.modules", {"av": av}), patch(
                "asyncio.create_subprocess_exec", return_value=child) as spawn:
            player.manual_play()
            await factory.wait_closed()
            spawn.assert_awaited_once()
        return factory.diagnostics.report(player.state)

    async def test_stages_allowlist(self):
        result = await self.attempt(events=b"cb1/request\ncb1/device_lookup\ncb1/private\nprivate\n")
        self.assertEqual(result["result"], "device_lookup")
        self.assertNotIn("private", str(result))
        self.assertEqual(result["frames"], 0)

    async def test_resource_stage(self):
        result = await self.attempt(events=b"cb1/device_lookup\ncb1/lookup_connection\n")
        self.assertEqual(result["result"], "lookup_connection")
        self.assertEqual(result["units"], 0)

    async def test_no_evidence(self):
        self.assertEqual((await self.attempt())["result"], "no_bridge_evidence")

    async def test_truncated(self):
        for data, expected in [(UNIT[:1], "partial_header"), (UNIT[:-1], "partial_unit")]:
            self.assertEqual((await self.attempt(data))["result"], expected)

    async def test_parser_wait(self):
        result = await self.attempt(UNIT, parse=Mock(return_value=[]))
        self.assertEqual(result["units"], 1)
        self.assertEqual(result["result"], "units_no_packet")

    async def test_decoder_wait(self):
        result = await self.attempt(UNIT, decode=Mock(return_value=[]))
        self.assertEqual(result["packets"], 1)
        self.assertEqual(result["result"], "packets_no_frame")

    async def test_errors(self):
        for name, expected in [("parse", "parse_error"), ("decode", "decode_error"),
                               ("emit", "display_error")]:
            bad = Mock(side_effect=ValueError("private"))
            result = await self.attempt(UNIT, **{name: bad})
            self.assertEqual(result["result"], expected)
            self.assertEqual(result["frames"], int(name == "emit"))
            self.assertNotIn("private", str(result))

    async def test_output(self):
        result = await self.attempt(UNIT + UNIT)
        self.assertEqual(result["result"], "frames_delivered")
        self.assertEqual(result["displayed"], 2)
        self.assertEqual(result["stop"], "failed")  # subsequent EOF
