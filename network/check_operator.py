"""Offline regression tests for stage and acceptance reports."""
import unittest
from unittest.mock import patch
import check_stage as stage
import accept_pair as pair
from vpn_plan import rules

PC = 'pc-123456abcdef'


class Stage(unittest.TestCase):
    def test_table(self):
        rendered = rules().replace('priority -5;', 'priority filter - 5;').replace('counter ', 'counter packets 3 bytes 512 ')
        self.assertTrue(stage.check_rules(rendered))
        self.assertFalse(stage.check_rules(rendered.replace('counter packets 3 bytes 512 drop', 'accept', 1)))
        self.assertFalse(stage.check_rules(rendered.replace('18793', '9999')))
        self.assertFalse(stage.check_rules(''))

    def test_pairing(self):
        with patch.object(stage, 'run', return_value=''):
            self.assertTrue(stage.peer_ok(False))
            self.assertFalse(stage.peer_ok(True))
        for t, valid in [(0, False), (100, False), (990, True), (1001, False)]:
            with patch.object(stage, 'run', side_effect=['example 10.77.70.2/32', f'example {t}']), patch.object(stage.time, 'time', return_value=1000):
                self.assertEqual(stage.peer_ok(True), valid)

    def test_status(self):
        for state in ('active', 'review', 'done'):
            status = dict(nodes=[dict(id=k, role='worker', online=True, active=1) for k in (PC, pair.FOUNDER)],
                          campaigns=[dict(state=state)])
            if state == 'done':
                pair.ready(status, PC)
            else:
                with self.assertRaises(ValueError):
                    pair.ready(status, PC)
            status['nodes'][0]['online'] = False
            with self.assertRaises(ValueError):
                pair.ready(status, PC)

    def test_exact_contributions(self):
        p = dict(limit=1000000, chunk=125000)
        m = dict(result={'prime_count':78498}, params=p, campaign='job', op=pair.OP, shards=[dict(source='exact') for _ in range(8)])
        r = dict(id='job', op=pair.OP, manifest=dict(data=m), state='done', cached=0)
        work = {pair.FOUNDER:6, PC:2}
        self.assertTrue(pair.accepted(PC, 'job', p, r, work))
        for bad in [{PC:8}, {pair.FOUNDER:8}, {PC:1, pair.FOUNDER:5}]:
            self.assertFalse(pair.accepted(PC, 'job', p, r, bad))
        self.assertFalse(pair.accepted(PC, 'job', p, dict(r, cached=1), work))
        self.assertFalse(pair.accepted(PC, 'job', p, dict(r, manifest=None), work))
        m['shards'][0]['source'] = 'cache-exact'
        self.assertFalse(pair.accepted(PC, 'job', p, r, work))


if __name__ == '__main__':
    unittest.main(verbosity=2)
