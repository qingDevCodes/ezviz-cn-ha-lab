"""Optional in-memory smoke tests. No camera, process, file, or socket."""
import asyncio
import struct
import unittest
from fractions import Fraction

from p2p_source import read_video

try:
    import av
except ImportError:
    av = None


@unittest.skipUnless(av, "optional PyAV needed for synthetic video")
class CodecTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, codec, number):
        encoder = av.CodecContext.create(codec, "w")
        encoder.width = encoder.height = 64
        encoder.pix_fmt = "yuv420p"
        encoder.time_base = Fraction(1, 10)
        encoder.thread_count = 1
        encoder.options = {"preset": "ultrafast", "tune": "zerolatency"}
        if number == 5:
            encoder.options["x265-params"] = "pools=none:frame-threads=1:log-level=error"
        reader = asyncio.StreamReader()
        for i in range(12):
            frame = av.VideoFrame(64, 64, "yuv420p")
            frame.pts = i
            for index, plane in enumerate(frame.planes):
                plane.update(bytes([30 + i * 12 if index == 0 else 128]) * plane.buffer_size)
            for packet in encoder.encode(frame):
                data = bytes(packet)
                reader.feed_data(struct.pack(">BI", number, len(data)) + data)
        reader.feed_eof()

        def decoder(name):
            ctx = av.CodecContext.create(name, "r")
            ctx.thread_count = 1
            return ctx

        frames = []
        with self.assertRaises(asyncio.IncompleteReadError):
            await read_video(reader, decoder, frames.append)
        self.assertGreaterEqual(len(frames), 5)
        self.assertEqual((frames[0].width, frames[0].height), (64, 64))
        self.assertGreater(bytes(frames[-1].planes[0])[0], bytes(frames[0].planes[0])[0])

    async def test_h264(self):
        await self.exercise("libx264", 4)

    async def test_hevc(self):
        await self.exercise("libx265", 5)
