"""Console and link recovery tests use loopback and temporary, disposable profiles."""

import asyncio
import hashlib
import importlib.util
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import fzor
import network_view
import protocol as wire
import trial
import volunteer
import worker
from coordinator import Coordinator
from transport import Client, make_server

ROOT = Path(__file__).resolve().parents[1]


def cli(*args):
    return subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "fzor.py"), "status", "--json", *map(str, args)],
        check=False,
        capture_output=True,
        timeout=22,
        encoding="utf-8",
    )


class Console(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.now = int(time.time())
        self.net = Coordinator(self.d / "db", wire.key_from(wire.new_key()), clock=lambda: self.now)
        srv = make_server(self.net, "127.0.0.1", 0)
        threading.Thread(
            target=srv.serve_forever, daemon=True, kwargs={"poll_interval": 0.025}
        ).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.members = []
        for name, role in (
            ("operator", "requester"),
            ("member-a", "worker"),
            ("member-b", "worker"),
        ):
            key = wire.new_key()
            self.net.enroll(dict(id=name, role=role, public=wire.pub(wire.key_from(key))))
            cfg = dict(
                id=name,
                role=role,
                private=key,
                allow_loopback_http=True,
                coordinator_public=self.net.public,
                url=f"http://127.0.0.1:{srv.server_port}",
            )
            (self.d / name).write_bytes(wire.canonical(cfg))
            self.members.append(Client(cfg))
        self.owner, self.a, self.b = self.members

    def snapshot(self):
        return fzor.project(network_view.fetch(self.owner), self.owner.public, self.now)

    def test_same_network_for_every_role_without_private_data(self):
        self.net.set_slots(self.a.id, 6)
        self.a.call(
            "/v1/telemetry",
            dict(
                contract=wire.CONTRACT,
                logical_cpus=12,
                cpu_millicores=6000,
                memory_mib=4096,
                slots=6,
            ),
        )
        self.b.call("/v1/heartbeat", {"contract": wire.CONTRACT})
        for user in self.members:
            p = cli("--app", ROOT, "--config", self.d / user.id)
            self.assertEqual(p.returncode, 0, p.stderr)
            s = json.loads(p.stdout)
            self.assertEqual(s["network"], hashlib.sha256(wire.unb(user.public)).hexdigest())
            self.assertEqual((s["workers_online"], s["workers_capacity_unknown"]), (2, 1))
            self.assertEqual(s["reported_active_slots"], 6)
            self.assertIn("6 vCPU", fzor.render(s))
            for private in (user.id, user.public, user.config["private"], "127.0.0.1", '"own"'):
                self.assertNotIn(private, p.stdout)

    def text_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(ROOT / "fzor.py"), *args],
            check=False,
            capture_output=True,
            timeout=22,
            encoding="utf-8",
            env={**os.environ, "LANGUAGE": "ru"},
        )

    def test_english_default_and_russian_opt_in(self):
        self.a.call("/v1/heartbeat", {"contract": wire.CONTRACT})
        args = ["status", "--app", str(ROOT), "--config", str(self.d / self.a.id)]
        en = self.text_cli(*args)
        self.assertEqual(en.returncode, 0, en.stderr)
        self.assertIn("Signature verified", en.stdout)
        self.assertIn("1 online", en.stdout)
        self.assertNotRegex(en.stdout, "[А-Яа-яЁё]")
        self.assertEqual(en.stdout, self.text_cli("--lang=en", *args).stdout)
        ru = self.text_cli(*args, "--lang", "ru")
        self.assertEqual(ru.returncode, 0, ru.stderr)
        self.assertIn("Подпись проверена", ru.stdout)
        self.assertIn("1 онлайн", ru.stdout)
        self.assertIn("unknown", en.stdout)
        for out in (ru.stdout, en.stdout):
            self.assertNotIn(self.a.config["private"], out)
            self.assertNotIn(self.a.id, out)

    def test_json_is_language_independent(self):
        args = ["--app", ROOT, "--config", self.d / self.owner.id]
        p, q = cli(*args), cli(*args, "--lang=ru")
        self.assertEqual((p.returncode, q.returncode), (0, 0))
        self.assertEqual(p.stdout, q.stdout)
        self.assertEqual(json.loads(q.stdout), self.snapshot())

    def test_help_failure_and_unsupported_language(self):
        self.assertIn("display language", self.text_cli("--help").stdout)
        self.assertIn("язык вывода", self.text_cli("--lang", "ru", "--help").stdout)
        blocked = self.text_cli("restart", "--lang", "fr", "--yes")
        self.assertEqual(blocked.returncode, 2)
        args = ["status", "--config", str(self.d / "absent")]
        self.assertIn("Missing FZOR profile", self.text_cli(*args).stderr)
        self.assertIn("Нет профиля", self.text_cli("--lang=ru", *args).stderr)

    def test_unverified_display_never_reports_zero(self):
        path = self.d / self.a.id
        wrong = {**self.a.config, "coordinator_public": wire.pub(wire.key_from(wire.new_key()))}
        path.write_bytes(wire.canonical(wrong))
        for args, message in (
            ([], "Worker count unknown"),
            (["--lang=ru"], "Число узлов неизвестно"),
        ):
            p = self.text_cli("status", "--config", str(path), "--app", str(ROOT), *args)
            self.assertEqual(p.returncode, 1)
            self.assertIn(message, p.stdout)
            self.assertNotIn(wrong["private"], p.stdout + p.stderr)
            self.assertNotIn("0 online", p.stdout)
            self.assertNotIn("0 онлайн", p.stdout)

    def test_open_console_does_not_count_as_worker(self):
        network_view.fetch(self.a)
        self.assertEqual(self.snapshot()["workers_online"], 0)
        self.a.call("/v1/heartbeat", {"contract": wire.CONTRACT})
        self.assertEqual(self.snapshot()["workers_online"], 1)
        self.now += 36
        self.assertEqual(self.snapshot()["workers_online"], 0)
        self.b.call("/v1/heartbeat", {"contract": wire.CONTRACT})
        self.assertEqual(self.snapshot()["workers_online"], 1)

    def test_stale_bad_signature_invalid_count(self):
        d = network_view.fetch(self.owner)
        for k, v in (
            ("at", self.now - 30),
            ("workers_online", True),
            ("workers_busy", 3),
            ("verified_units_last_60s_by_op", {"private": 4}),
        ):
            with self.assertRaises(ValueError):
                fzor.project({**d, k: v}, self.owner.public, self.now)
        path = self.d / self.a.id
        wrong = {**self.a.config, "coordinator_public": wire.pub(wire.key_from(wire.new_key()))}
        path.write_bytes(wire.canonical(wrong))
        p = cli("--app", ROOT, "--config", path)
        self.assertEqual((p.returncode, p.stdout), (1, ""))
        self.assertNotIn(wrong["private"], p.stderr)

    def test_check_new_work_then_cache(self):
        self.net.set_slots(self.a.id, 6)
        stop = threading.Event()

        def run():
            while not stop.wait(0.05):
                if worker.step(self.a) == "committed":
                    break

        with patch("fzor.secrets.randbelow", return_value=0):
            t = threading.Thread(target=run, daemon=True)
            t.start()
            try:
                self.assertEqual(fzor.probe(self.owner), ("exact", 10001, 1229))
                self.assertEqual(fzor.probe(self.owner), ("cache-exact", 10001, 1229))
                self.assertEqual(self.snapshot()["verified_worker_fragments"], 1)
            finally:
                stop.set()
                t.join(8)
                self.assertFalse(t.is_alive())

    def test_no_action_if_any_work_pending(self):
        for k in ("leased_fragments", "verifying_fragments", "ready_fragments"):
            raw = json.dumps(dict(dict.fromkeys(fzor.CORE + fzor.COMMON, 0), **{k: 1}))
            with (
                patch.object(fzor, "unit", return_value="active"),
                patch.object(subprocess, "check_output", return_value=raw),
                patch.object(subprocess, "run") as call,
            ):
                with self.assertRaises(SystemExit):
                    fzor.change("restart")
                call.assert_not_called()


class Ack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = trial.Trial(tmp.name)
        self.link = volunteer.Remote("http://127.0.0.1:18808", self.t.pin)
        self.link.send = self.t.dispatch
        self.w = volunteer.Volunteer(self.link, "python", None, wire.OPS, 1)
        self.w.join()

    def test_ack_lost_twice(self):
        submissions = []

        def send(route, req):
            reply = self.t.dispatch(route, req)
            if route == "submit":
                submissions.append(req["data"])
                if len(submissions) < 3:
                    raise ConnectionResetError()
            return reply

        self.link.send = send
        with patch("volunteer.time.sleep"):
            self.assertTrue(self.w.step())
        self.assertEqual(len({s["nonce"] for s in submissions}), 3)
        self.assertEqual(len({wire.sha(s["body"]) for s in submissions}), 1)
        self.assertEqual(self.t.public_stats()["verified_worker_fragments"], 1)
        self.assertEqual(self.w.report()["verified_receipts"], 1)
        self.assertFalse(self.w.step())
        self.assertEqual(self.t.active[self.w.identity].remaining, 0)

    def test_no_claim_retry_or_certificate_downgrade(self):
        with patch.object(self.link, "send", side_effect=ConnectionResetError) as send:
            with self.assertRaises(ConnectionResetError):
                self.w.step()
            self.assertEqual(send.call_count, 1)
        sent = []

        def reject(route, body):
            sent.append(route)
            if route == "submit":
                raise ssl.SSLCertVerificationError()
            return self.t.dispatch(route, body)

        self.link.send = reject
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.w.step()
        self.assertEqual(sent, ["claim", "submit"])

    def test_retries_stop(self):
        def fail(route, body):
            if route == "submit":
                raise volunteer.GatewayUnavailable()
            return self.t.dispatch(route, body)

        self.link.send = fail
        with patch("volunteer.time.sleep") as wait:
            with self.assertRaises(volunteer.GatewayUnavailable):
                self.w.step()
            self.assertEqual(wait.call_count, 2)


@unittest.skipUnless(importlib.util.find_spec("aiohttp"), "requires trial dependencies")
class Link(unittest.IsolatedAsyncioTestCase):
    async def test_real_dropped_connection_and_signed_console(self):
        from aiohttp import web

        from trial_service import running

        async with running() as (server, url):
            # Close the link once, after processing submit but before sending the ACK.
            submissions = []

            async def submit(req):
                body = wire.loads(await req.read())
                result = server.dispatch("submit", body)
                submissions.append(result["data"]["result"]["duplicate"])
                if len(submissions) == 1:
                    req.transport.abort()
                return web.Response(body=wire.canonical(result), content_type="application/json")

            app = web.Application()
            app.router.add_post(trial.PREFIX + "submit", submit)
            runner = web.AppRunner(app, access_log=None)
            await runner.setup()
            self.addAsyncCleanup(runner.cleanup)
            await web.TCPSite(runner, "127.0.0.1", 0).start()
            target = volunteer.Remote(url, server.pin)
            relay = volunteer.Remote(f"http://127.0.0.1:{runner.addresses[0][1]}", server.pin)
            send = target.send
            target.send = lambda route, body: (relay.send if route == "submit" else send)(
                route, body
            )
            guest = volunteer.Volunteer(target, "python", None, wire.OPS, 1)
            await asyncio.to_thread(guest.join)
            self.assertTrue(await asyncio.to_thread(guest.step))
            self.assertEqual(submissions, [False, True])
            p = await asyncio.to_thread(cli, "--url", url, "--pin=" + server.pin)
            self.assertEqual(p.returncode, 0, p.stderr)
            s = json.loads(p.stdout)
            self.assertEqual(
                (s["sessions"], s["workers_online"], s["verified_worker_fragments"]), (1, 1, 1)
            )
            self.assertIn("Trial 0.8", fzor.render(s))
            self.assertNotRegex(fzor.render(s), "[А-Яа-яЁё]")
            self.assertIn("Пробный раунд 0.8", fzor.render(s, "ru"))
            await asyncio.to_thread(guest.leave)
            self.assertEqual(server.public_stats()["sessions"], 0)
