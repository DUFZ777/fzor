"""FZOR 0.8 preview. One disposable round of public integer tasks, no production credentials."""

import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import protocol as wire
from coordinator import Busy, Conflict, Coordinator

SCOPE = "fzor-volunteer-preview-v1"
PREFIX = "/trial/v1/"
DEVICES = ("python", "cpu", "gpu", "accelerator")
PROBE_TTL = 45
SESSION_TTL = 300
ROUND_TTL = 1800
MAX_KEYS = 64
MAX_ACTIVE = 5
TASKS = {
    "prime-count-v1": dict(limit=1_000_000, chunk=10_000),
    "variance-int-v1": dict(count=16_000, chunk=2000, seed=88, offset=10**15, spread=50),
    "monte-carlo-pi-v1": dict(count=16_000, chunk=2000, seed=123),
}
PLAN = {op: {wire.address(op, p) for p in wire.split(op, spec)} for op, spec in TASKS.items()}
MAX_PARTS = sum(map(len, PLAN.values()))
ROUTES = ("challenge", "join", "claim", "submit", "leave")


def require(condition):
    if not condition:
        raise ValueError("invalid trial request or response")


def public_key(value):
    require(type(value) is str and len(value) == 44)
    raw = wire.unb(value)
    require(len(raw) == 32 and wire.b64(raw) == value)
    return value


def check_offer(offer):
    wire.fields(offer, "key backend ops parts consent")
    public_key(offer["key"])
    require(offer["consent"] is True and offer["backend"] in DEVICES)
    ops = offer["ops"]
    require(type(ops) is list and 1 <= len(ops) <= len(TASKS))
    require(all(op in wire.OPS for op in ops) and len(ops) == len(set(ops)))
    wire.integer(offer["parts"], 1, MAX_PARTS)


def probe(nonce, ops, compute):
    """Both ends derive the bounded test vectors locally. No supplied code or data."""
    require(isinstance(nonce, str) and re.fullmatch("[a-f0-9]{32}", nonce))
    seed = int(nonce[:16], 16)
    start = int(nonce[16:], 16) % 5000 + 2
    checks = {
        wire.OPS[0]: dict(lo=start, hi=start + 127),
        wire.OPS[1]: dict(lo=0, hi=127, seed=seed, offset=-(10**15), spread=100003),
        wire.OPS[2]: dict(lo=0, hi=127, seed=seed),
    }
    out = {}
    for op in ops:
        part = checks[op]
        out[op] = compute(op, part.copy())
        wire.validate_result(op, part, out[op])
    return out


@dataclass
class Session:
    backend: str
    ops: tuple
    remaining: int
    expires: int


class TrialCoordinator(Coordinator):
    # A guest may disappear before the next one arrives. Keep the eight-attempt ceiling.
    wait_for_new_workers = True


class Trial:
    """Single writer. Never point a round at an existing coordinator or signing key."""

    def __init__(self, directory, clock=time.time):
        state = Path(directory) / "round"
        state.mkdir(mode=0o700, exist_ok=False)
        self.net = TrialCoordinator(state / "work.db", wire.key_from(wire.new_key()), clock=clock)
        self.pin = self.net.public
        self.end = self.net.now() + ROUND_TTL
        self.active = {}
        self.used = set()
        self.owner = "trial-owner"
        self.net.enroll(
            dict(id=self.owner, role="requester", public=wire.pub(wire.key_from(wire.new_key())))
        )
        self.campaigns = {
            op: self.net.create(
                self.owner,
                dict(op=op, params=params, public_confirmed=True, request_id=secrets.token_hex(16)),
            )["id"]
            for op, params in TASKS.items()
        }

    def expire(self):
        now = self.net.now()
        for identity, session in list(self.active.items()):
            if session.expires <= now:
                self.leave(identity)
        if now >= self.end:
            raise PermissionError("round expired")

    def leave(self, identity):
        self.net.revoke(identity)
        self.active.pop(identity, None)

    def challenge(self, offer):
        check_offer(offer)
        if len(self.active) >= MAX_ACTIVE or len(self.used) >= MAX_KEYS:
            raise Busy("round full")
        require(offer["key"] not in self.used)
        return wire.sign(
            self.net.key,
            dict(
                domain=SCOPE + "/challenge",
                server=self.pin,
                offer=offer,
                nonce=secrets.token_hex(16),
                until=min(self.end, self.net.now() + PROBE_TTL),
            ),
        )

    def join(self, request):
        wire.fields(request, "ticket proof")
        ticket = wire.verify(self.pin, request["ticket"])
        require(ticket["domain"] == SCOPE + "/challenge" and ticket["server"] == self.pin)
        if ticket["until"] <= self.net.now():
            raise PermissionError("challenge expired")
        offer = ticket["offer"]
        check_offer(offer)
        key = offer["key"]
        if key in self.used:
            raise PermissionError("key already used this round")
        if len(self.active) >= MAX_ACTIVE or len(self.used) >= MAX_KEYS:
            raise Busy("round full")
        proof = wire.verify(key, request["proof"])
        wire.fields(proof, "domain ticket answers")
        require(
            proof["domain"] == SCOPE + "/join" and proof["ticket"] == wire.sha(request["ticket"])
        )
        expected = probe(ticket["nonce"], offer["ops"], wire.compute)
        require(wire.canonical(proof["answers"]) == wire.canonical(expected))
        identity = "v-" + secrets.token_hex(16)
        expires = min(self.net.now() + SESSION_TTL, self.end)
        self.net.enroll(dict(id=identity, role="worker", public=key))
        self.used.add(key)
        self.active[identity] = Session(
            offer["backend"], tuple(offer["ops"]), offer["parts"], expires
        )
        return dict(id=identity, expires=expires)

    def work(self, route, request):
        wire.fields(request, "data signature")
        require(isinstance(request["data"], dict) and isinstance(request["data"].get("id"), str))
        require(re.fullmatch("v-[a-f0-9]{32}", request["data"]["id"]))
        identity, body = self.net.authenticate(PREFIX + route, request, "worker")
        session = self.active.get(identity)
        if session is None or session.expires <= self.net.now():
            raise PermissionError("session unavailable")
        if route == "leave":
            wire.fields(body, "")
            self.leave(identity)
            return dict(left=True)
        if route == "claim":
            wire.fields(body, "contract")
            if not session.remaining:
                raise Conflict("fragment limit reached")
            return self.net.claim(identity, body, allowed_ops=session.ops)
        require(route == "submit")
        wire.fields(body, "job lease generation result")
        require(
            isinstance(body["job"], str) and re.fullmatch("[a-f0-9]{32}:[0-9]{1,3}", body["job"])
        )
        require(isinstance(body["lease"], str) and re.fullmatch("[a-f0-9]{32}", body["lease"]))
        reply = self.net.submit(identity, body)
        if reply["status"] != "committed":
            self.active.pop(identity, None)  # coordinator has already quarantined this ID
            return reply
        if not reply["duplicate"]:
            session.remaining -= 1
        with self.net.read() as db:
            row = db.execute(
                """SELECT c.receipt FROM contributions c JOIN jobs j
                        ON c.address=j.address WHERE j.id=? AND c.worker=?""",
                (body["job"], identity),
            ).fetchone()
        require(row is not None)
        return {**reply, "receipt": wire.loads(row[0])}

    def public_stats(self):
        snapshot = wire.verify(
            self.pin, self.net.network_stats(self.owner, {"contract": wire.CONTRACT}, "requester")
        )
        # No worker IDs, request/receipt data, peer addresses, task payloads or individual rates.
        public = {
            key: snapshot[key]
            for key in (
                "at",
                "workers_online",
                "workers_busy",
                "ready_fragments",
                "live_leases",
                "verified_fragments_last_60s",
                "verified_units_last_60s_by_op",
                "verified_worker_fragments",
                "failed_attempts",
            )
        }
        backends = dict.fromkeys(DEVICES, 0)
        for session in self.active.values():
            backends[session.backend] += 1
        states = {
            c["op"]: c["state"] for c in self.net.status(self.owner, {"id": None})["campaigns"]
        }
        public.update(
            scope="disposable-trial",
            sessions=len(self.active),
            session_limit=MAX_ACTIVE,
            session_backends_declared=backends,
            total_fragments=MAX_PARTS,
            campaigns=states,
            expires=self.end,
        )
        return public

    def dispatch(self, route, body):
        self.expire()
        digest = wire.sha(body)
        if route == "stats":
            wire.fields(body, "")
            result = self.public_stats()
        elif route == "challenge":
            result = self.challenge(body)
        elif route == "join":
            result = self.join(body)
        elif route in ("claim", "submit", "leave"):
            result = self.work(route, body)
        else:
            raise PermissionError("unknown route")
        return wire.sign(
            self.net.key,
            dict(
                domain=SCOPE + "/" + route + "/reply",
                request=digest,
                at=self.net.now(),
                result=result,
            ),
        )
