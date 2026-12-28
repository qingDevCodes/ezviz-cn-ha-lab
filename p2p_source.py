"""One local child per manual attempt. No account or child on import."""
import asyncio
import json
import struct
import re
from time import monotonic
from diagnostics import Diagnostics

from cn_account import MainlandAccount, Status
from pathlib import Path


async def read_video(reader, decoder_factory, emit, diagnostics=None):
    d = diagnostics or Diagnostics()
    decoder = selected = None
    while True:
        d.phase = "read_header"
        try:
            header = await reader.readexactly(5)
        except asyncio.IncompleteReadError as exc:
            if exc.partial:
                d.error = "partial_header"
            raise
        d.phase = "invalid_header"
        codec, size = struct.unpack(">BI", header)
        if codec not in (4, 5) or not 4 <= size <= 4 * 1024 * 1024:
            raise ValueError("invalid frame header")
        if selected is None:
            selected = codec
            d.codec = "h264" if codec == 4 else "hevc"
            d.phase = "decoder_init"
            decoder = decoder_factory(d.codec)
        if selected != codec:
            d.phase = "codec_changed"
            raise ValueError("codec changed")
        d.phase = "partial_unit"
        try:
            data = await reader.readexactly(size)
        except asyncio.IncompleteReadError:
            d.error = "partial_unit"
            raise
        d.units += 1
        d.phase = "parse_error"
        for packet in decoder.parse(data):
            d.packets += 1
            d.phase = "decode_error"
            for frame in decoder.decode(packet):
                d.frames += 1
                d.phase = "display_error"
                emit(frame)
                d.displayed += 1
                d.phase = "decode_error"
            d.phase = "parse_error"
        await asyncio.sleep(0)


class Bridge:
    """Share this factory across all attempts for one camera."""

    def __init__(self, binary, account: MainlandAccount, serial, display, *, enable_live=False):
        self.binary = Path(binary).resolve()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", serial):
            raise ValueError("invalid device identifier")
        self.account = account
        self.serial = serial
        self.display = display          # Receives decoded PyAV VideoFrame objects
        self.enabled = enable_live
        self.task = None
        self.blocked = False
        self.diagnostics = Diagnostics()

    def __call__(self):
        if not self.enabled or self.blocked or (self.task and not self.task.done()):
            raise RuntimeError("live disabled or previous attempt still closing")
        if self.account.status != Status.READY:
            raise RuntimeError("sign in before manual playback")
        self.diagnostics = Diagnostics()
        return _Attempt(self)

    async def wait_closed(self):
        if self.task:
            await asyncio.shield(self.task)


class _Attempt:
    def __init__(self, owner):
        self.owner = owner
        self.stopped = False
        self.finished = asyncio.Event()
        self.child = None

    def start(self, on_frame, on_error):
        self.owner.task = asyncio.create_task(self._run(on_frame, on_error))

    def stop(self):
        self.stopped = True
        self.finished.set()
        if self.child:
            self.child.stdin.close()

    async def _run(self, on_frame, on_error):
        d = self.owner.diagnostics
        started = monotonic()

        def emit(frame):
            if not self.stopped:
                self.owner.display(frame)
                on_frame()

        async def receive():
            try:
                await read_video(self.child.stdout, decoder, emit, d)
            except Exception as exc:
                if not self.stopped:
                    if not isinstance(exc, asyncio.IncompleteReadError):
                        d.error = d.phase
                    on_error()

        try:
            if self.stopped:
                return
            d.phase = "import"
            import av

            def decoder(name):
                ctx = av.CodecContext.create(name, "r")
                ctx.thread_count = 1
                return ctx

            d.phase = "spawn"
            self.child = await asyncio.create_subprocess_exec(
                str(self.owner.binary), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            if self.stopped:
                return
            d.phase = "handoff"
            session = self.owner.account._take_for_playback()
            request = json.dumps(dict(session=session, serial=self.owner.serial))
            del session
            if len(request) >= 8192:
                raise ValueError("request too long")
            self.child.stdin.write(request.encode() + b"\n")
            del request
            await self.child.stdin.drain()
            d.phase = "read_header"
            reader = asyncio.create_task(receive())
            waiter = asyncio.create_task(self.finished.wait())
            try:
                await asyncio.wait((reader, waiter), return_when=asyncio.FIRST_COMPLETED)
            finally:
                reader.cancel()
                waiter.cancel()
                await asyncio.gather(reader, waiter, return_exceptions=True)
        except Exception:
            if not self.stopped:
                d.error = d.phase
                on_error()
        finally:
            d.finish(started)
            if self.child:
                try:
                    self.child.stdin.close()
                    # Allow the Go client to send its normal close first.
                    drain = asyncio.create_task(self.child.communicate())
                    try:
                        await asyncio.wait_for(asyncio.shield(drain), timeout=1)
                    except asyncio.TimeoutError:
                        if self.child.returncode is None:
                            d.forced_stop = True
                            try:
                                self.child.kill()
                            except ProcessLookupError:
                                pass
                    output = await drain
                    if isinstance(output, tuple):
                        d.child_output(output[1])
                except ProcessLookupError:
                    await self.child.wait()
                except Exception:
                    d.cleanup_failed = True
                    self.owner.blocked = True
