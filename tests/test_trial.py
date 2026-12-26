"""Admission, routing, receipts and privacy for a disposable FZOR round."""

import asyncio
import copy
import importlib.util
import tempfile
import time
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature

import protocol as wire
import trial
import volunteer
from coordinator import Busy, Conflict


class InProcess(volunteer.Remote):
    def __init__(self, server):
        super().__init__("http://127.0.0.1:18808", server.pin)
        self.server = server

    def send(self, route, body):
        return self.server.dispatch(route, body)


class RoundTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = int(time.time())
        self.round = trial.Trial(tmp.name, clock=lambda: self.now)
        self.client = InProcess(self.round)

    def worker(self, ops=wire.OPS, parts=4):
        return volunteer.Volunteer(self.client, "python", None, ops, parts)

    def proof(self, w):
        t = self.client.call("challenge", w.offer)
        proof = dict(
            domain=trial.SCOPE + "/join",
            ticket=wire.sha(t),
            answers=trial.probe(t["data"]["nonce"], w.offer["ops"], wire.compute),
        )
        return dict(ticket=t, proof=wire.sign(w.key, proof))

    def test_only_opt_in(self):
        worker = self.worker()
        for change in (
            dict(consent=1),
            dict(consent=False),
            dict(role="requester"),
            dict(parts=0),
            dict(parts=117),
            dict(parts=True),
            dict(ops=[]),
            dict(ops=["unknown"]),
            dict(backend="auto"),
            dict(ops=[wire.OPS[1]] * 2),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.client.call("challenge", {**worker.offer, **change})
        self.assertEqual(self.round.public_stats()["sessions"], 0)

    def test_expired_ticket(self):
        payload = self.proof(self.worker())
        self.now += trial.PROBE_TTL
        with self.assertRaises(PermissionError):
            self.round.dispatch("join", payload)
        self.assertFalse(self.round.used)

    def test_wrong_key_and_wrong_answer(self):
        worker = self.worker()
        payload = self.proof(worker)
        answer = payload["proof"]["data"]
        with self.assertRaises(InvalidSignature):
            self.client.call("join", {**payload, "proof": wire.sign(self.worker().key, answer)})
        answer["answers"][wire.OPS[0]]["count"] = False
        with self.assertRaises(ValueError):
            self.client.call("join", {**payload, "proof": wire.sign(worker.key, answer)})
        self.assertEqual(len(self.round.used), 0)

    def test_old_offer_and_proof_cannot_be_substituted(self):
        w = self.worker()
        first, second = self.proof(w), self.proof(w)
        with self.assertRaises(ValueError):
            self.client.call("join", {**first, "proof": second["proof"]})
        first["ticket"]["data"]["offer"]["parts"] += 1
        with self.assertRaises(InvalidSignature):
            self.client.call("join", first)

    def test_cannot_rejoin_same_key(self):
        request = self.proof(self.worker())
        who = self.client.call("join", request)["id"]
        with self.assertRaises(PermissionError):
            self.client.call("join", request)
        self.round.leave(who)
        with self.assertRaises(PermissionError):
            self.client.call("join", request)

    def test_admission_checked_again_at_join(self):
        waiting = self.proof(self.worker())
        active = [self.worker() for _ in range(5)]
        for w in active:
            w.join()
        with self.assertRaises(Busy):
            self.client.call("join", waiting)
        active[0].leave()
        self.client.call("join", waiting)
        self.assertEqual(len(self.round.active), 5)

    def test_old_session_and_expired_round(self):
        w = self.worker()
        w.join()
        self.now += trial.SESSION_TTL
        self.assertEqual(self.round.dispatch("stats", {})["data"]["result"]["sessions"], 0)
        with self.assertRaises(PermissionError):
            w.signed("claim", {"contract": wire.CONTRACT})
        self.now = self.round.end
        with self.assertRaises(PermissionError):
            self.round.dispatch("stats", {})

    def test_no_production_route_or_nonce_reuse(self):
        w = self.worker()
        w.join()
        env = wire.request(w.key, w.identity, trial.PREFIX + "claim", {"contract": wire.CONTRACT})
        self.client.call("claim", env)
        with self.assertRaises(PermissionError):
            self.client.call("claim", env)
        with self.assertRaises(PermissionError):
            self.round.net.route("/v1/claim", env)
        with self.assertRaises(PermissionError):
            self.round.dispatch("create", {})

    def test_filter_and_part_budget(self):
        only = wire.OPS[2]
        w = self.worker([only], 1)
        w.join()
        self.assertTrue(w.step())
        self.assertEqual(dict(w.done), {only: 1})
        self.assertFalse(w.step())
        with self.assertRaises(Conflict):
            w.signed("claim", {"contract": wire.CONTRACT})
        before = self.round.public_stats()
        self.assertEqual(before["verified_worker_fragments"], 1)
        self.assertEqual(before["verified_units_last_60s_by_op"], {only: 2000})
        self.now += 60
        after = self.round.public_stats()
        self.assertEqual(after["verified_fragments_last_60s"], 0)
        self.assertFalse(after["verified_units_last_60s_by_op"])
        self.assertEqual(after["verified_worker_fragments"], 1)

    def test_filter_rejected_if_invalid(self):
        w = self.worker()
        w.join()
        for ops in ([], "x", ["not-supported"], ["prime-count-v1"] * 2):
            with self.assertRaises(ValueError):
                self.round.net.claim(w.identity, {"contract": wire.CONTRACT}, allowed_ops=ops)

    def test_public_allowlist(self):
        w = self.worker()
        w.join()
        ready = self.client.call("stats", {})
        self.assertEqual((ready["sessions"], ready["workers_online"]), (1, 0))
        w.step()
        data = self.client.call("stats", {})
        self.assertEqual((data["workers_online"], data["workers_busy"]), (1, 0))
        self.assertEqual(
            set(data),
            set(
                (
                    "at workers_online workers_busy ready_fragments live_leases "
                    "verified_fragments_last_60s verified_units_last_60s_by_op verified_worker_fragments "
                    "failed_attempts scope sessions session_limit session_backends_declared total_fragments "
                    "campaigns expires"
                ).split()
            ),
        )
        for secret in (w.identity, w.offer["key"], self.round.pin, "trial-owner", *w.addresses):
            self.assertNotIn(secret, wire.canonical(data).decode())
        w.leave()
        self.assertEqual(self.client.call("stats", {})["sessions"], 0)

    def test_quarantine_and_replacement(self):
        w = self.worker([wire.OPS[0]])
        w.join()
        w.compute = lambda op, p: {"count": 0}
        with self.assertRaisesRegex(RuntimeError, "rejected"):
            w.step()
        self.assertFalse(self.round.active)
        self.assertEqual(self.round.public_stats()["verified_worker_fragments"], 0)
        v = self.worker([wire.OPS[0]])
        v.join()
        self.assertTrue(v.step())
        self.assertEqual(self.round.public_stats()["verified_worker_fragments"], 1)

    def test_lease_reassignment_and_old_result(self):
        w = self.worker([wire.OPS[2]])
        w.join()
        claim = {"contract": wire.CONTRACT}
        g = w.signed("claim", claim)["data"]
        self.assertIsNone(w.signed("claim", claim))
        v = self.worker([wire.OPS[2]])
        v.join()
        self.now += wire.LEASE
        with patch.object(time, "time", return_value=self.now):
            fresh = v.signed("claim", claim)["data"]
        self.assertEqual(g["job"], fresh["job"])
        self.assertGreater(fresh["generation"], g["generation"])
        old = {k: g[k] for k in ("job", "generation", "lease")}
        with self.assertRaises(Conflict):
            w.signed("submit", {**old, "result": wire.compute(g["op"], g["payload"])})

    def test_ack_retry_unique_credit(self):
        w = self.worker()
        w.join()
        g = w.signed("claim", {"contract": wire.CONTRACT})["data"]
        payload = {k: g[k] for k in ("job", "generation", "lease")}
        payload["result"] = wire.compute(g["op"], g["payload"])
        first, retry = (w.signed("submit", payload) for _ in range(2))
        self.assertTrue(retry["duplicate"])
        self.assertEqual(first["receipt"], retry["receipt"])
        self.assertEqual(self.round.active[w.identity].remaining, 3)
        self.assertEqual(self.round.public_stats()["verified_worker_fragments"], 1)

    def test_host_scope_and_reply_freshness(self):
        for url in (
            "http://example.org",
            "https://user@localhost",
            "https://example.org/path",
            "http://127.0.0.1",
            "http://127.0.0.1:0",
            "https://a/?q=a",
            "file:///tmp/x",
        ):
            with self.assertRaises(ValueError):
                volunteer.endpoint(url)
        volunteer.endpoint("https://trial.example.org")
        reply = self.round.dispatch("stats", {})
        for change in (dict(at=self.now - 31), dict(domain="other"), dict(request="mismatch")):
            forged = wire.sign(self.round.net.key, {**reply["data"], **change})
            with (
                patch.object(self.client, "send", return_value=forged),
                self.assertRaises(ValueError),
            ):
                self.client.call("stats", {})
        self.client.pin = wire.pub(wire.key_from(wire.new_key()))
        with self.assertRaises(InvalidSignature):
            self.client.call("stats", {})

    def test_even_signed_unplanned_work_rejected(self):
        w = self.worker()
        w.join()
        g = copy.deepcopy(w.signed("claim", {"contract": wire.CONTRACT})["data"])
        g["payload"]["hi"] -= 1
        g["address"] = wire.address(g["op"], g["payload"])
        with (
            patch.object(w, "signed", return_value=wire.sign(self.round.net.key, g)),
            patch.object(w, "compute") as compute,
        ):
            with self.assertRaises(ValueError):
                w.step()
            compute.assert_not_called()


@unittest.skipUnless(
    importlib.util.find_spec("aiohttp"), "Install the network lock for socket tests"
)
class HttpTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_client_and_filters(self):
        from aiohttp import ClientSession

        from trial_service import running

        async with running() as (server, url):
            client = volunteer.Remote(url, server.pin)
            w = volunteer.Volunteer(client, "python", None, [wire.OPS[1]], 1)
            await asyncio.to_thread(w.join)
            self.assertTrue(await asyncio.to_thread(w.step))
            await asyncio.to_thread(w.leave)
            self.assertEqual((await asyncio.to_thread(client.call, "stats", {}))["sessions"], 0)
            async with ClientSession() as session:
                for path, body, headers, code in (
                    ("/v1/create", "{}", {}, 404),
                    (trial.PREFIX + "join", "{}", {}, 415),
                    (trial.PREFIX + "claim", "{}", {"Content-Encoding": "gzip"}, 415),
                    (
                        trial.PREFIX + "join",
                        '{"k":1,"k":2}',
                        {"Content-Type": "application/json"},
                        400,
                    ),
                    (trial.PREFIX + "join", "0" * 8200, {"Content-Type": "application/json"}, 400),
                ):
                    async with session.post(url + path, data=body, headers=headers) as res:
                        self.assertEqual(res.status, code)
                async with session.get(url + trial.PREFIX + "stats?verbose=1") as res:
                    self.assertEqual(res.status, 403)

    async def test_five_distinct_session_receipts(self):
        from trial_service import running

        async with running() as (server, url):
            clients = [
                volunteer.Volunteer(
                    volunteer.Remote(url, server.pin), "python", None, [wire.OPS[0]], 2
                )
                for _ in range(5)
            ]

            async def together(method):
                return await asyncio.gather(
                    *(asyncio.to_thread(getattr(w, method)) for w in clients)
                )

            await together("join")
            try:
                for _ in range(2):
                    self.assertTrue(all(await together("step")))
                self.assertEqual(len(set.union(*(w.addresses for w in clients))), 10)
                self.assertEqual(server.public_stats()["workers_online"], 5)
            finally:
                await together("leave")
            self.assertEqual(server.public_stats()["sessions"], 0)

    async def test_limit_has_bounded_history(self):
        from trial_service import Window

        window = Window(2, 1)
        self.assertTrue(window.accept(0))
        self.assertTrue(window.accept(0))
        self.assertFalse(window.accept(0.99))
        self.assertTrue(window.accept(1))
        self.assertEqual(len(window.events), 1)
