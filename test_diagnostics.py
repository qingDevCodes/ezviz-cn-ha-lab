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

    async def test_registration_shape(self):
        events = (b"cb1/auth_registration_ok\ncb1/shape/branch/native_meta\n"
                  b"cb1/shape/meta/timestamp/number\n" * 2 +
                  b"cb1/shape/root/other/string\ncb1/shape/root/private/string\n"
                  b"cb1/shape/root/meta/private\ncb1/shape/private/code/number\n"
                  b"cb1/shape/secret/data/string=private\ncb1/auth_registration_extra\n")
        report = await self.attempt(events=events)
        self.assertEqual(report["result"], "auth_registration_extra")
        self.assertEqual(report["registration_branch"], "native_meta")
        self.assertEqual(report["registration_fields"], [
            dict(scope="meta", name="timestamp", type="number"),
            dict(scope="root", name="other", type="string")])
        self.assertNotIn("private", str(report))
        for invalid in (events + b"cb1/auth_denied\n",
                        events + b"cb1/shape/branch/inner\n",
                        b"cb1/auth_registration_extra\n"):
            self.assertNotIn("registration_fields", await self.attempt(events=invalid))

    async def test_root_detail(self):
        events = (b"cb1/shape/branch/native_root\ncb1/shape/count/root/3\n"
                  b"cb1/shape/count/secret/1\ncb1/shape/reject/extra_count\n"
                  b"cb1/auth_registration_extra\n")
        report = await self.attempt(events=events)
        self.assertEqual(report["result"], "auth_registration_extra")
        self.assertEqual(report["registration_rejection"], "extra_count")
        self.assertEqual(report["registration_extra_counts"], dict(root=3, secret=1))
        two = events.replace(b"root/3", b"root/2")
        for reason in ("name_format", "name_reserved", "not_null"):
            detail = await self.attempt(events=two.replace(b"extra_count", reason.encode()))
            self.assertEqual(detail["registration_extra_counts"], dict(root=2, secret=1))
            self.assertEqual(detail["registration_rejection"], reason)
        accepted = await self.attempt(events=b"cb1/auth_native_extension_2_1\ncb1/auth_native_config\n")
        self.assertIn("auth_native_extension_2_1", accepted["stages"])
        self.assertNotIn("registration_rejection", accepted)
        for invalid in (events + b"cb1/shape/count/root/1\n",
                        events.replace(b"extra_count", b"private"),
                        events.replace(b"extra_count", b"name_format"),
                        events.replace(b"secret/1", b"secret/999999"),
                        events.replace(b"native_root", b"native_meta"),
                        events + b"cb1/auth_denied\n"):
            report = await self.attempt(events=invalid)
            self.assertNotIn("registration_rejection", report)
            self.assertNotIn("registration_extra_counts", report)
            self.assertNotIn("private", str(report))

    async def test_wake_and_dynamic_vocabulary(self):
        from pathlib import Path
        import re
        from diagnostics import MARKERS
        bridge = Path(__file__).parent / "bridge"
        for name in ("dynamic.go.in", "dynamic.py", "wake.go.in", "setup.go.in", "followup.go.in"):
            text = (bridge / name).read_text(encoding="utf-8")
            for stage in re.findall(r'"((?:wake_|dynamic_)[a-z_]+)"', text):
                self.assertIn(("cb1/" + stage).encode(), MARKERS)

    async def test_setup_shape_privacy(self):
        events = (b"cb1/dynamic_setup_reply\ncb1/dynamic_setup_end_only\n"
                  b"cb1/dynamic_setup_offline_hint\ncb1/dynamic_setup_private\n"
                  b"cb1/dynamic_setup_endpoint_invalid=private\n"
                  b"cb1/dynamic_no_candidate\ncb1/dynamic_timeout\n")
        report = await self.attempt(events=events)
        self.assertEqual(report["result"], "dynamic_timeout")
        self.assertIn("dynamic_setup_end_only", report["stages"])
        self.assertIn("dynamic_setup_offline_hint", report["stages"])
        self.assertNotIn("private", str(report))

    async def test_session_evidence(self):
        events = (b"cb1/dynamic_session_only\ncb1/dynamic_session_info\n"
                  b"cb1/dynamic_session_key=private\ncb1/dynamic_session_private\n"
                  b"cb1/dynamic_session_no_same_server_followup\ncb1/dynamic_timeout\n")
        result = await self.attempt(events=events)
        self.assertEqual(result["result"], "dynamic_timeout")
        self.assertIn("dynamic_session_info", result["stages"])
        self.assertNotIn("private", str(result))

    async def test_body_tag_privacy(self):
        events = (b"cb1/dynamic_setup_body_tag\ncb1/dynamic_body_standalone\n"
                  b"cb1/dynamic_body_matches_request=private\ncb1/dynamic_body_private\n"
                  b"cb1/dynamic_body_no_followup\ncb1/dynamic_timeout\n")
        result = await self.attempt(events=events)
        self.assertEqual(result["stages"], ["dynamic_setup_body_tag", "dynamic_body_standalone",
                                            "dynamic_body_no_followup", "dynamic_timeout"])
        self.assertNotIn("private", str(result))
        self.assertEqual(result["result"], "dynamic_timeout")

    async def test_dynamic_wait(self):
        stages = ["wake_query", "wake_query_ok", "dynamic_sent", "dynamic_wait",
                  "dynamic_server_rx", "dynamic_setup_reply", "dynamic_no_candidate",
                  "dynamic_timeout"]
        events = b"private\n" + b"".join(f"cb1/{s}\n".encode() for s in stages)
        report = await self.attempt(events=events)
        self.assertEqual(report["stages"], stages)
        self.assertEqual(report["result"], "dynamic_timeout")
        self.assertNotIn("private", str(report))
        for stop in ("wake_denied", "dynamic_send_failed", "dynamic_media_timeout"):
            report = await self.attempt(events=f"cb1/{stop}\n".encode())
            self.assertEqual(report["result"], stop)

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
