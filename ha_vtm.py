"""Optional MJPEG handler for an existing authenticated HA camera entity.

No server, credentials, auto-login, snapshots or background refresh.
"""
import asyncio
from io import BytesIO
from time import monotonic

from playback import Playback
from vtm_source import VtmBridge


def _jpeg(frame):
    out = BytesIO()
    picture = frame.to_image()
    picture.thumbnail((960, 540))
    picture.save(out, format="JPEG", quality=80)
    return out.getvalue()


class ManualPreview:
    """One instance per camera. All methods run on the same event loop."""

    def __init__(self, serial):
        self._serial = serial
        self._pending = self._timer = self._player = None
        self._busy = False

    def arm(self, account, page, *, enable_live=False, allow_plain_tcp=False):
        """Only after an explicit manual action. Caller owns the login lifecycle."""
        if self._busy or self._pending is not None:
            raise RuntimeError("preview busy")
        if enable_live is not True or allow_plain_tcp is not True:
            raise RuntimeError("preview disabled")
        self._timer = asyncio.get_running_loop().call_later(15, self.close)
        self._pending = account, page

    def close(self):
        if self._timer:
            self._timer.cancel()
        self._timer = self._pending = None
        if self._player:
            self._player.close()

    async def stream(self, request):
        """Invoke only from Camera.handle_async_mjpeg_stream after HA authorization."""
        from aiohttp import web

        if self._busy:
            raise web.HTTPConflict()
        if self._pending is None:
            raise web.HTTPForbidden()
        account, page = self._pending
        self.close()
        self._busy = True
        bridge = None
        frames = asyncio.Queue(maxsize=1)

        def latest(frame):
            if frames.full():
                frames.get_nowait()
            frames.put_nowait(frame)

        try:
            bridge = VtmBridge(account, page, self._serial, latest,
                               enable_live=True, allow_plain_tcp=True)
            self._player = Playback(bridge, first_frame=35, stall=4, limit=45)
            if not self._player.manual_play():
                raise web.HTTPServiceUnavailable()
            response = None
            after = 0.0
            while self._player.state in ("starting", "playing"):
                if request.transport is None or request.transport.is_closing():
                    break
                try:
                    frame = await asyncio.wait_for(frames.get(), 0.25)
                except asyncio.TimeoutError:
                    continue
                if monotonic() < after:
                    continue
                after = monotonic() + 0.25
                jpeg = await asyncio.to_thread(_jpeg, frame)
                if self._player.state != "playing":
                    break
                if response is None:
                    response = web.StreamResponse(headers={
                        "Content-Type": "multipart/x-mixed-replace; boundary=cb1",
                        "Cache-Control": "no-store",
                    })
                    await asyncio.wait_for(response.prepare(request), 3)
                part = (b"--cb1\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                await asyncio.wait_for(response.write(part), 3)
            if response is None:
                raise web.HTTPServiceUnavailable()
            return response
        finally:
            self.close()
            if bridge is not None:
                await bridge.wait_closed()
            self._player = None
            self._busy = False
