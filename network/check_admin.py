"""Simulate systemd operations and use a real temporary coordinator."""
import os, tempfile, unittest,contextlib,io
from pathlib import Path
from unittest.mock import patch
import manage as m
from coordinator import Coordinator
from enrollment import *
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Control(unittest.TestCase):
    def setUp(self):
        stack=contextlib.ExitStack();self.addCleanup(stack.close)
        root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.net=Coordinator(root/'db',key_from(new_key()))
        d=root/'gate';init(d,'127.0.0.1',self.net.public)
        gp=d/'gateway.public.json';join(root/'device',gp,digest(gp))
        self.p=root/'device/device.public.json';self.sha=digest(self.p)
        self.node=loads(self.p.read_bytes())['data']['id']
        def command(op,*args):
            if op=='enroll':
                self.assertEqual(digest(Path(args[0])),args[2])
                return self.net.enroll(loads(Path(args[0]).read_bytes()))
            if op=='set-slots':return self.net.set_slots(*args)
            if op=='revoke':return self.net.revoke(*args)
            raise AssertionError
        stack.enter_context(patch.multiple(m,D=d,C=root,coord=command))
        stack.enter_context(patch.object(m.pwd,'getpwnam',return_value=m.pwd.getpwuid(os.getuid())))
        self.restart=stack.enter_context(patch.object(m.subprocess,'run'))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    def test_approval(self):
        m.approve(self.p,self.sha,2)
        with self.net.read() as c:self.assertEqual(self.net.slots(c,self.node),2)
        with self.assertRaises(ValueError):m.approve(self.p,self.sha,1)
        m.revoke(self.node)
        self.assertFalse(self.net.admin_status()['nodes'][0]['active'])
    def test_rollback(self):
        self.restart.side_effect=RuntimeError()
        with self.assertRaises(RuntimeError):m.approve(self.p,self.sha,1)
        self.assertFalse(self.net.admin_status()['nodes'][0]['active'])
        self.assertFalse(list((m.D/'peers').iterdir()))
    def test_second_enrollment_and_wrong_revoke(self):
        m.approve(self.p,self.sha,1)
        gp=m.D/'gateway.public.json'
        more=m.D.parent/'other'
        join(more,gp,digest(gp))
        f=more/'device.public.json'
        with self.assertRaises(ValueError):
            m.approve(f,digest(f),1)
        with self.assertRaises(ValueError):
            m.revoke(loads(f.read_bytes())['data']['id'])
        self.assertEqual(len(self.net.admin_status()['nodes']),1)
        self.assertEqual(len(list((m.D/'peers').iterdir())),1)
        m.revoke(self.node)
        self.assertEqual(self.restart.call_args.args[0],['systemctl','stop','fzor-gate07'])
        m.approve(f,digest(f),1)

    def test_stop_if_coordinator_unavailable(self):
        m.approve(self.p,self.sha,1)
        with patch.object(m,'coord',side_effect=RuntimeError()):
            with self.assertRaises(RuntimeError):
                m.revoke(self.node)
        self.assertFalse(list((m.D/'peers').iterdir()))
        self.assertEqual(self.restart.call_args.args[0],['systemctl','stop','fzor-gate07'])
        m.revoke(self.node)
        self.assertFalse(self.net.admin_status()['nodes'][0]['active'])

    def test_bounds(self):
        with self.assertRaises(ValueError):m.approve(self.p,self.sha,17)
        with self.assertRaises(ValueError):m.approve(self.p,self.sha,True)
        with self.assertRaises(ValueError):m.revoke('founder-worker')
        self.assertFalse(self.net.admin_status()['nodes'])
if __name__=='__main__':unittest.main(verbosity=2)
