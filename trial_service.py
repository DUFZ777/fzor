"""Loopback HTTP boundary for the FZOR preview. No proxy to a production service."""

import asyncio
import json
import tempfile
import time
from collections import deque
from contextlib import asynccontextmanager

from aiohttp import web
from cryptography.exceptions import InvalidSignature

import protocol as wire
from coordinator import Busy, Conflict
from trial import PREFIX, ROUND_TTL, ROUTES, Trial

REQUEST_LIMIT = 8192
MAX_IN_FLIGHT = 10
RESPONSE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class Window:
    def __init__(self, maximum, seconds):
        self.events = deque()
        self.maximum, self.seconds = maximum, seconds

    def accept(self, now):
        while self.events and self.events[0] <= now - self.seconds:
            self.events.popleft()
        if len(self.events) >= self.maximum:
            return False
        self.events.append(now)
        return True


def application(trial):
    # No per-IP unbounded tables and no trust in forwarded headers. One small trial per process.
    traffic = Window(60, 1)
    registration = Window(20, 10)
    public = Window(10, 1)
    active = 0

    async def handle(req):
        nonlocal active
        route = req.path.removeprefix(PREFIX)
        if req.raw_path != PREFIX + route or req.remote != "127.0.0.1":
            raise web.HTTPForbidden()
        now = time.monotonic()
        if active >= MAX_IN_FLIGHT or not traffic.accept(now):
            raise web.HTTPTooManyRequests(headers={"Retry-After": "1"})
        if (route in ("challenge", "join") and not registration.accept(now)) or (
            route == "stats" and not public.accept(now)
        ):
            raise web.HTTPTooManyRequests(headers={"Retry-After": "1"})
        if "Content-Encoding" in req.headers or "Transfer-Encoding" in req.headers:
            raise web.HTTPUnsupportedMediaType()
        active += 1
        try:
            if route == "stats":
                if req.content_length not in (0, None):
                    raise web.HTTPBadRequest()
                body = {}
            else:
                if (
                    req.content_type != "application/json"
                    or req.content_length is None
                    or len(req.headers.getall("Content-Type", [])) != 1
                    or len(req.headers.getall("Content-Length", [])) != 1
                ):
                    raise web.HTTPUnsupportedMediaType()
                if not 0 < req.content_length <= REQUEST_LIMIT:
                    raise web.HTTPBadRequest()
                async with asyncio.timeout(4):
                    raw = await req.read()
                body = wire.loads(raw.decode("utf-8"))
                if type(body) is not dict:
                    raise ValueError("object required")
            # No await during dispatch. All clients share one bounded, serialized state machine.
            result = trial.dispatch(route, body)
            return web.Response(
                body=wire.canonical(result),
                headers=RESPONSE_HEADERS,
                content_type="application/json",
            )
        except Busy:
            raise web.HTTPServiceUnavailable() from None
        except Conflict:
            raise web.HTTPConflict() from None
        except (InvalidSignature, PermissionError):
            raise web.HTTPForbidden() from None
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            raise web.HTTPBadRequest() from None
        except TimeoutError:
            raise web.HTTPRequestTimeout() from None
        finally:
            active -= 1

    app = web.Application(
        client_max_size=REQUEST_LIMIT + 1,
        handler_args={
            "auto_decompress": False,
            "max_line_size": 1024,
            "max_field_size": 2048,
            "max_headers": 24,
            "keepalive_timeout": 4,
        },
    )
    app.router.add_get(PREFIX + "stats", handle, allow_head=False)
    for route in ROUTES:
        app.router.add_post(PREFIX + route, handle)
    return app


@asynccontextmanager
async def running(port=0):
    """Used by the CLI and socket tests. No option to bind a public address."""
    with tempfile.TemporaryDirectory(prefix="fzor-preview-") as d:
        trial = Trial(d)
        runner = web.AppRunner(
            application(trial), access_log=None, shutdown_timeout=4, handler_cancellation=True
        )
        await runner.setup()
        try:
            await web.TCPSite(runner, host="127.0.0.1", port=port, backlog=16).start()
            yield trial, "http://127.0.0.1:" + str(runner.addresses[0][1])
        finally:
            await runner.cleanup()


async def serve(port):
    wire.integer(port, 1024, 65535)
    if port in (18790, 18793):
        raise ValueError("keep the existing pilot ports separate")
    async with running(port) as (trial, url):
        print(
            json.dumps(
                dict(
                    preview="0.8",
                    url=url,
                    pin=trial.pin,
                    expires=trial.end,
                    public_stats=PREFIX + "stats",
                )
            ),
            flush=True,
        )
        until = time.monotonic() + ROUND_TTL
        while time.monotonic() < until and trial.net.now() < trial.end:
            await asyncio.sleep(1)
            if trial.net.now() >= trial.end:
                break
            trial.expire()
            trial.net.reap()
