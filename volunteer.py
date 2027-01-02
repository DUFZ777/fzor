"""FZOR 0.8 preview CLI. Use disposable keys and only the built-in public trial plan."""

import argparse
import asyncio
import contextlib
import http.client
import json
import os
import re
import ssl
import time
from collections import Counter
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature

import device_lab as lab
import protocol as wire
from trial import (
    DEVICES,
    MAX_PARTS,
    PLAN,
    PREFIX,
    PROBE_TTL,
    ROUTES,
    SCOPE,
    SESSION_TTL,
    TASKS,
    check_offer,
    probe,
    public_key,
    require,
)


def inventory(include_opencl):
    local = dict(logical_cpus=os.cpu_count(), opencl="not queried")
    if include_opencl:
        import pyopencl as cl

        local["opencl"] = {}
        for kind in lab.CLASSES:
            flag = getattr(cl.device_type, kind.upper())
            devices = [d for p in cl.get_platforms() for d in p.get_devices() if d.type & flag]
            local["opencl"][kind] = [
                dict(
                    index=i,
                    name=device.name.strip(),
                    available=bool(device.available),
                    compiler=bool(device.compiler_available),
                )
                for i, device in enumerate(devices)
            ]
    return local


def endpoint(url):
    require(url.isascii() and all(32 < ord(c) < 127 for c in url))
    addr = urlsplit(url)
    require(
        addr.scheme in ("http", "https")
        and addr.hostname
        and addr.path in ("", "/")
        and not addr.query
        and not addr.fragment
        and addr.username is None
        and re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", addr.netloc)
    )
    if addr.port is not None:
        wire.integer(addr.port, 1, 65535)
    if addr.scheme == "http":
        require(addr.hostname == "127.0.0.1" and addr.port is not None)
    return addr


class GatewayUnavailable(RuntimeError):
    """Retry only a previously computed, idempotent submission."""


class Remote:
    """No redirects, cookies or environment proxies. Require a pinned round key even over TLS."""

    def __init__(self, url, pin):
        self.addr = endpoint(url)
        self.pin = public_key(pin)
        self.context = None
        if self.addr.scheme == "https":
            self.context = ssl.create_default_context()
            self.context.minimum_version = ssl.TLSVersion.TLSv1_3

    def send(self, route, body):
        addr = self.addr
        if self.context:
            conn = http.client.HTTPSConnection(
                addr.hostname, addr.port, timeout=6, context=self.context
            )
        else:
            conn = http.client.HTTPConnection("127.0.0.1", addr.port, timeout=6)
        with contextlib.closing(conn):
            if route == "stats":
                conn.request("GET", PREFIX + route)
            else:
                conn.request(
                    "POST",
                    PREFIX + route,
                    wire.canonical(body),
                    {"Content-Type": "application/json"},
                )
            response = conn.getresponse()
            if response.status == 429:
                return None
            if response.status in (502, 503, 504):
                raise GatewayUnavailable(f"trial HTTP {response.status}")
            if response.status != 200:
                raise RuntimeError(f"trial HTTP {response.status}")
            require(response.headers.get_content_type() == "application/json")
            size = response.length
            raw = response.read(16385)
            if size is not None and len(raw) < min(size, 16385):
                raise http.client.IncompleteRead(raw, size - len(raw))
            require(len(raw) <= 16384)
            return wire.loads(raw)

    def call(self, route, body):
        require(route in ROUTES or route == "stats")
        for attempt in range(3):
            reply = self.send(route, body)
            if reply is not None:
                break
            if attempt == 2:
                raise RuntimeError("trial busy")
            time.sleep(1)
        message = wire.verify(self.pin, reply)
        wire.fields(message, "domain at request result")
        require(
            message["domain"] == SCOPE + "/" + route + "/reply"
            and message["request"] == wire.sha(body)
        )
        require(type(message["at"]) is int and abs(time.time() - message["at"]) < 30)
        return message["result"]


class Volunteer:
    def __init__(self, remote, backend, index, ops, parts):
        self.remote = remote
        self.key = wire.key_from(wire.new_key())
        self.offer = dict(
            key=wire.pub(self.key), backend=backend, ops=list(ops), parts=parts, consent=True
        )
        check_offer(self.offer)
        if backend == "python":
            require(index is None)
            self.compute = wire.compute
        else:
            self.compute = lab.OpenCL(backend, index).compute
        self.identity = None
        self.done = Counter()
        self.addresses = set()

    def join(self):
        require(self.identity is None)
        ticket = self.remote.call("challenge", self.offer)
        data = wire.verify(self.remote.pin, ticket)
        require(data["domain"] == SCOPE + "/challenge" and data["server"] == self.remote.pin)
        require(wire.canonical(data["offer"]) == wire.canonical(self.offer))
        require(time.time() < data["until"] <= time.time() + PROBE_TTL + 30)
        answers = probe(data["nonce"], self.offer["ops"], self.compute)
        require(answers == probe(data["nonce"], self.offer["ops"], wire.compute))
        proof = wire.sign(
            self.key, dict(domain=SCOPE + "/join", ticket=wire.sha(ticket), answers=answers)
        )
        response = self.remote.call("join", dict(ticket=ticket, proof=proof))
        require(re.fullmatch(r"v-[a-f0-9]{32}", response["id"]))
        require(time.time() < response["expires"] <= time.time() + SESSION_TTL + 30)
        self.identity = response["id"]
        self.deadline = min(time.time() + SESSION_TTL, response["expires"])

    def signed(self, route, body):
        require(self.identity is not None)
        env = wire.request(self.key, self.identity, PREFIX + route, body)
        return self.remote.call(route, env)

    def step(self):
        if len(self.addresses) >= self.offer["parts"] or time.time() >= self.deadline - 2:
            return False
        envelope = self.signed("claim", {"contract": wire.CONTRACT})
        if envelope is None:
            return False
        grant = wire.verify(self.remote.pin, envelope)
        wire.fields(
            grant,
            "domain worker job lease generation address op payload issued_at expires_at lease_seconds",
        )
        require(grant["worker"] == self.identity and grant["domain"] == wire.CONTRACT)
        wire.integer(grant["lease_seconds"], 1, wire.LEASE)
        wire.integer(grant["generation"], 1, 2**63 - 1)
        require(
            grant["issued_at"] + grant["lease_seconds"] == grant["expires_at"]
            and grant["issued_at"] <= time.time() + 30
            and grant["expires_at"] > time.time()
        )
        op, part, address = grant["op"], grant["payload"], grant["address"]
        require(
            op in self.offer["ops"]
            and address == wire.address(op, part)
            and address in PLAN[op]
            and address not in self.addresses
        )
        lo, hi = wire.validate_part(op, part)
        result = self.compute(op, part.copy())
        wire.validate_result(op, part, result)
        require(time.time() < min(grant["expires_at"], self.deadline))
        lease = {k: grant[k] for k in ("job", "generation", "lease")}
        # A dropped ACK may follow a durable commit. Keep the lease, generation and
        # result identical, but sign a fresh transport nonce. Never replay a claim.
        submission = {**lease, "result": result}
        expires = min(grant["expires_at"], self.deadline)
        for attempt in range(3):
            try:
                ack = self.signed("submit", submission)
                break
            except (
                ConnectionError,
                TimeoutError,
                http.client.IncompleteRead,
                ssl.SSLEOFError,
                GatewayUnavailable,
            ):
                delay = 0.3 * (attempt + 1)
                if attempt == 2 or time.time() + delay + 1 >= expires:
                    raise
                time.sleep(delay)
                require(time.time() < expires)
        if ack["status"] != "committed":
            self.identity = None  # The coordinator has quarantined the session.
            raise RuntimeError("computation rejected")
        receipt = wire.verify(self.remote.pin, ack["receipt"])
        require(
            receipt["domain"] == "fzor-contribution-v1"
            and receipt["worker"] == self.identity
            and receipt["op"] == op
            and receipt["units"] == hi - lo
            and receipt["verification"] == "exact"
            and receipt["address"] == address
            and receipt["result_hash"] == wire.sha(result)
        )
        self.done[op] += 1
        self.addresses.add(address)
        return True

    def leave(self):
        if self.identity is not None:
            try:
                self.signed("leave", {})
            finally:
                self.identity = None

    def report(self):
        return dict(
            backend=self.offer["backend"],
            verified_receipts=len(self.addresses),
            fragments_by_op=dict(self.done),
        )


def participate(args):
    remote = Remote(args.url, args.pin)
    worker = Volunteer(remote, args.backend, args.index, args.op or wire.OPS, args.parts)
    worker.join()
    try:
        while worker.step():
            pass
    except BaseException:
        # Cleanup failure must not mask a bad signature or the original link error.
        with contextlib.suppress(Exception):
            worker.leave()
        raise
    else:
        worker.leave()
    return worker.report()


def exercise(remote, other, index):
    first = Volunteer(remote, "python", None, wire.OPS, MAX_PARTS)
    second = Volunteer(remote, other, index, wire.OPS, MAX_PARTS)
    with contextlib.ExitStack() as stack:
        for worker in (first, second):
            worker.join()
            stack.callback(worker.leave)
        # Alternate calls to make both contributions reproducible. This is not a speed test.
        while True:
            left, right = first.step(), second.step()
            if not (left or right):
                break
        stats = remote.call("stats", {})
        require(
            first.addresses.isdisjoint(second.addresses) and first.addresses and second.addresses
        )
        require(len(first.addresses | second.addresses) == MAX_PARTS)
        require(stats["workers_online"] == 2 and stats["verified_worker_fragments"] == MAX_PARTS)
        require(all(s == "done" for s in stats["campaigns"].values()))
        return dict(workers=[first.report(), second.report()], before_leave=stats)


async def demo(other, index):
    from trial_service import running

    async with running() as (trial, url):
        remote = Remote(url, trial.pin)
        report = await asyncio.to_thread(exercise, remote, other, index)
        report["sessions_after_leave"] = trial.public_stats()["sessions"]
        require(report["sessions_after_leave"] == 0)
        report["results"] = {}
        for op, cid in trial.campaigns.items():
            status = trial.net.status(trial.owner, {"id": cid})["campaigns"][0]
            m = wire.verify(trial.pin, status["manifest"])
            require(m["op"] == op and m["params"] == TASKS[op] and status["cached"] == 0)
            report["results"][op] = m["result"]
        results = report["results"]
        require(results[wire.OPS[0]] == {"prime_count": 78498})
        for i, k, n, d in (
            (1, "population_variance", "13460581959", "64000000"),
            (2, "pi_estimate", "101", "32"),
        ):
            value = results[wire.OPS[i]][k]
            require((value["numerator"], value["denominator"]) == (n, d))
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    devices = sub.add_parser("devices")
    devices.add_argument(
        "--opencl", action="store_true", help="Load the installed OpenCL drivers locally"
    )
    serve = sub.add_parser("serve")
    serve.add_argument("--start-trial", action="store_true", required=True)
    serve.add_argument("--port", type=int, default=18808)
    test = sub.add_parser("demo")
    test.add_argument("--second-backend", choices=DEVICES, default="python")
    test.add_argument("--index", type=int)
    test.add_argument("--run", action="store_true", required=True)
    join = sub.add_parser("join")
    join.add_argument("--backend", required=True, choices=DEVICES)
    join.add_argument("--index", type=int)
    join.add_argument("--op", action="append", choices=wire.OPS)
    join.add_argument("--parts", type=int, default=8)
    join.add_argument(
        "--share",
        action="store_true",
        required=True,
        help="Consent to a short device check and at most --parts trial fragments",
    )
    for cmd in (join, sub.add_parser("stats")):
        cmd.add_argument("--url", required=True)
        cmd.add_argument("--pin", required=True, help="Trusted public round key. Use --pin=VALUE")
    args = parser.parse_args()
    if args.command in ("serve", "join", "demo") and hasattr(os, "geteuid") and os.geteuid() == 0:
        parser.error("Use a regular unprivileged user for the preview")
    if args.command == "devices":
        result = inventory(args.opencl)
    elif args.command == "serve":
        from trial_service import serve as start

        return asyncio.run(start(args.port))
    elif args.command == "demo":
        result = asyncio.run(demo(args.second_backend, args.index))
    elif args.command == "join":
        result = participate(args)
    else:
        result = Remote(args.url, args.pin).call("stats", {})
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except InvalidSignature:
        raise SystemExit("Invalid signature. Check the trusted public round key.") from None
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        RuntimeError,
        ImportError,
        http.client.HTTPException,
    ) as exc:
        raise SystemExit("Preview stopped: " + (str(exc) or type(exc).__name__)) from None
