import json
from unittest import TestCase
from unittest.mock import patch

import ubuntu_status as report


class OperatorTests(TestCase):
    def setUp(self):
        self.data = dict.fromkeys(report.COUNTERS, 0)
        self.data.update(
            domain="fzor-network-stats-v1",
            at=100,
            workers_online=1,
            workers_registered=1,
            reported_cpu_millicores=6000,
            reported_active_slots=6,
            online_slots_authorized=6,
            workers_memory_reported=1,
            reported_memory_mib=4096,
            verified_worker_fragments=10,
            verified_units_last_60s_by_op={},
            own={"secret": "forbidden"},
            unrelated="forbidden",
        )

    def test_only_aggregate(self):
        out = report.project(self.data, 100)
        self.assertNotIn("forbidden", json.dumps(out))
        self.assertEqual(len(out), len(report.COUNTERS) + 2)
        self.assertEqual(out["reported_active_slots"], 6)

    def test_missing_stale_inconsistent_or_invalid(self):
        for changed in (
            {"at": 40},
            {"at": 106},
            {"workers_online": True},
            {"workers_busy": 2},
            {"domain": "other"},
            {"verified_units_last_60s_by_op": {"unknown": 1}},
            {"verified_units_last_60s_by_op": {"prime-count-v1": -1}},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                report.project({**self.data, **changed}, 100)

    def test_listener_must_be_exclusive(self):
        line = "LISTEN 0 32 127.0.0.1:18790 0.0.0.0:*"
        for output, expected in (
            ("", "closed"),
            (line, "expected"),
            (line + "\n" + line, "review"),
            (line.replace("127.0.0.1", "0.0.0.0"), "review"),
        ):
            with patch.object(report, "run", return_value=output):
                self.assertEqual(report.listener(18790, "127.0.0.1"), expected)
        with patch.object(report, "run", side_effect=OSError):
            self.assertEqual(report.listener(18790, "127.0.0.1"), "unknown")

    def test_possible_gateway_states(self):
        d = {
            "fzor06-coordinator": "active",
            "fzor06-worker": "active",
            "core_socket": "expected",
            "fzor-gate07": "inactive",
            "gate_socket": "closed",
            "vpn_peers": 0,
        }
        self.assertEqual(report.classify(d), "CHECK_STAGE")
        self.assertEqual(report.classify({**d, "vpn_peers": "unknown"}), "REVIEW_GATEWAY")
        self.assertEqual(report.classify({**d, "fzor-gate07": "absent"}), "CORE_ONLY")
        d.update({"fzor-gate07": "active", "gate_socket": "expected", "vpn_peers": 1})
        self.assertEqual(report.classify(d), "CHECK_REMOTE_CONTRIBUTION")
        self.assertEqual(report.classify({**d, "vpn_peers": 2}), "REVIEW_GATEWAY")
        self.assertEqual(report.classify({**d, "core_socket": "review"}), "REVIEW_CORE")

    def test_command_is_unprivileged(self):
        with (
            patch.object(report, "run", return_value="{}") as run,
            patch.object(report.os, "geteuid", return_value=0, create=True),
        ):
            report.read_signed()
        self.assertEqual(run.call_args.args[:4], ("runuser", "-u", "fzor06-requester", "--"))
        self.assertIn("/opt/fzor-06/network_view.py", run.call_args.args)
