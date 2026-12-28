"""One local child per manual attempt. No account or child on import."""
import asyncio
import json
import struct
import re

from cn_account import MainlandAccount, Status
from pathlib import Path


async def read_video(reader, decoder_factory, emit):
    decoder = selected = None
    while True:
        header = await reader.readexactly(5)
        codec, size = struct.unpack(">BI", header)
        if codec not in (4, 5) or not 4 <= size <= 4 * 1024 * 1024:
            raise ValueError("invalid frame header")
        if selected is None:
            selected = codec
            decoder = decoder_factory("h264" if codec == 4 else "hevc")
        if selected != codec:
            raise ValueError("codec changed")
        data = await reader.readexactly(size)
        for packet in decoder.parse(data):
            for frame in decoder.decode(packet):
                emit(frame)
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

    def __call__(self):
        if not self.enabled or self.blocked or (self.task and not self.task.done()):
            raise RuntimeError("live disabled or previous attempt still closing")
        if self.account.status != Status.READY:
            raise RuntimeError("sign in before manual playback")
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
        def emit(frame):
            if not self.stopped:
                self.owner.display(frame)
                on_frame()

        async def receive():
            try:
                await read_video(self.child.stdout, decoder, emit)
            except Exception:
                if not self.stopped:
                    on_error()

        try:
            if self.stopped:
                return
            import av

            def decoder(name):
                ctx = av.CodecContext.create(name, "r")
                ctx.thread_count = 1
                return ctx

            self.child = await asyncio.create_subprocess_exec(
                str(self.owner.binary), stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            if self.stopped:
                return
            session = self.owner.account._take_for_playback()
            request = json.dumps(dict(session=session, serial=self.owner.serial))
            del session
            if len(request) >= 8192:
                raise ValueError("request too long")
            self.child.stdin.write(request.encode() + b"\n")
            del request
            await self.child.stdin.drain()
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
                on_error()
        finally:
            if self.child:
                try:
                    self.child.stdin.close()
                    # Allow the Go client to send its normal close first.
                    try:
                        await asyncio.wait_for(self.child.communicate(), timeout=1)
                    except asyncio.TimeoutError:
                        if self.child.returncode is None:
                            self.child.kill()
                        await self.child.communicate()
                except ProcessLookupError:
                    await self.child.wait()
                except Exception:
                    self.owner.blocked = True
