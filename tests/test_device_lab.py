"""Conformance tests. Set FZOR_LAB_OPENCL=cpu or gpu only to opt in on a lab host."""
import os
from pathlib import Path
import tempfile
import unittest

from coordinator import Coordinator
import device_lab as lab
import protocol as wire


class Devices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kind = os.environ.get('FZOR_LAB_OPENCL')
        cls.device = lab.OpenCL(kind) if kind else None

    def secondary(self, op, part):
        if self.device:
            return self.device.compute(op, part)
        return wire.compute(op, part)

    def test_examples(self):
        for op in lab.EXAMPLES:
            with self.subTest(op=op):
                ref = lab.experiment(op)
                self.assertEqual(ref['opencl_parts'], 0)
                if self.device:
                    result = lab.experiment(op, self.device.compute)
                    self.assertEqual(result['result'], ref['result'])
                    self.assertEqual(result['opencl_parts'], 4)
                    self.assertEqual(result['exact_rechecks'], 4)
        self.assertEqual(lab.experiment('prime-count-v1')['result'], {'prime_count': 1229})

    def test_bad_output(self):
        for invalid in ({'count': 0}, {'count': True}, {'count': 11, 'other': 1}):
            with self.assertRaises(ValueError):
                lab.experiment('prime-count-v1', lambda op, p: invalid)

    def test_selection(self):
        self.assertEqual(lab.select(['a', 'b'], 1), 'b')
        for devices, index in (([], None), (['a', 'b'], None), (['a'], 1), (['a'], -1)):
            with self.assertRaises(ValueError):
                lab.select(devices, index)
        with self.assertRaises(ValueError):
            lab.OpenCL('automatic')

    def test_edges(self):
        for op, part in (
            ('prime-count-v1', dict(lo=2, hi=3)),
            ('prime-count-v1', dict(lo=99_999_985, hi=100_000_001)),
            ('variance-int-v1', dict(lo=90, hi=2003, seed=wire.MASK, offset=-10**15, spread=10**9)),
            ('variance-int-v1', dict(lo=0, hi=1, seed=0, offset=0, spread=1)),
            ('monte-carlo-pi-v1', dict(lo=0, hi=4095, seed=wire.MASK)),
        ):
            with self.subTest(op=op):
                self.assertEqual(self.secondary(op, part), wire.compute(op, part))
        if self.device:
            with self.assertRaises(ValueError):
                self.device.compute('prime-count-v1', dict(lo=2, hi=lab.MAX_ITEMS+3))

    def test_two_identities_same_contract(self):
        # Use the real coordinator and signatures in a disposable local database.
        with tempfile.TemporaryDirectory() as d:
            net = Coordinator(Path(d) / 'lab.db', wire.key_from(wire.new_key()))
            for identity, role in (('a', 'worker'), ('b', 'worker'), ('owner', 'requester')):
                net.enroll(dict(id=identity, role=role, public=wire.pub(wire.key_from(wire.new_key()))))
            for op, params in lab.EXAMPLES.items():
                cid = net.create('owner', dict(op=op, params=params, request_id=os.urandom(16).hex(),
                                                public_confirmed=True))['id']
                for i in range(len(wire.split(op, params))):
                    name, fn = ('a', wire.compute) if i % 2 == 0 else ('b', self.secondary)
                    grant = wire.verify(net.public, net.claim(name, {'contract': wire.CONTRACT}))
                    self.assertEqual((grant['worker'], grant['op']), (name, op))
                    self.assertEqual(grant['address'], wire.address(op, grant['payload']))
                    scope = {k: grant[k] for k in ('job', 'lease', 'generation')}
                    reply = net.submit(name, {**scope, 'result': fn(op, grant['payload'])})
                    self.assertEqual(reply, {'status': 'committed', 'duplicate': False})
                status = net.status('owner', {'id': cid})['campaigns'][0]
                self.assertEqual((status['state'], status['cached']), ('done', 0))
                manifest = wire.verify(net.public, status['manifest'])
                self.assertEqual(manifest['result'], lab.experiment(op)['result'])
            nodes = {n['id']: n['completed'] for n in net.admin_status()['nodes']}
            self.assertEqual((nodes['a'], nodes['b']), (12, 12))
