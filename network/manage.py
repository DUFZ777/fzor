"""Root-only operator CLI. Coordinator always runs as its existing unprivileged user."""
from enrollment import *
import pwd,subprocess,tempfile,fcntl
D=Path('/etc/fzor-gate07')
C=Path('/var/lib/fzor06-coordinator')
U='fzor06-coordinator'
def coord(*args):
    return json.loads(subprocess.check_output(['runuser','-u',U,'--','/usr/bin/python3','-B','/opt/fzor-06/coordinator.py','--data',str(C),*map(str,args)],timeout=25))
def approve(path,sha,slots):
    j=validate(D,path,sha);node=j['id']
    require(1<=slots<=16,'Slots 1..16')
    target=D/'peers'/(node+'.json')
    require(not target.exists(),'Already approved')
    require(len(list(target.parent.glob('pc-*.json')))<4,'Closed pilot limit')
    raw=canonical(dict(id=node,public=j['public'],role='worker'))
    user=pwd.getpwnam(U)
    fd,p=tempfile.mkstemp(dir=C)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(raw);f.flush();os.fchown(f.fileno(),user.pw_uid,user.pw_gid)
        coord('enroll',p,'--sha256',hashlib.sha256(raw).hexdigest())
    finally:os.unlink(p)
    try:
        coord('set-slots',node,slots)
        write(target,j)
        target.chmod(0o640)
        subprocess.run(['systemctl','restart','fzor-gate07'],check=True,timeout=35)
        subprocess.run(["systemctl","is-active","--quiet","fzor-gate07"],check=True,timeout=10)
    except BaseException:
        target.unlink(missing_ok=True)
        coord('revoke',node)
        raise
    print('Approved',node,'slots',slots)
def revoke(node):
    require(re.fullmatch('pc-[0-9a-f]{12}',node),'Only remote worker IDs')
    (D/'peers'/(node+'.json')).unlink(missing_ok=True)
    coord('revoke',node)
    subprocess.run(['systemctl','restart','fzor-gate07'],check=True,timeout=35)
    print('Revoked',node)
if __name__=='__main__':
    require(os.getuid()==0,'Root only')
    a=argparse.ArgumentParser();s=a.add_subparsers(dest='op',required=True)
    q=s.add_parser('approve');q.add_argument('file');q.add_argument('sha');q.add_argument('--slots',type=int,default=1)
    q=s.add_parser('revoke');q.add_argument('node')
    s.add_parser('status')
    args=a.parse_args()
    with open('/run/fzor-gate07.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.op=='approve':approve(args.file,args.sha,args.slots)
        elif args.op=='revoke':revoke(args.node)
        else:
            fingerprint(D/'gateway.public.json')
            for n in coord('status')['nodes']:
                if n['role']=='worker':print(n['id'],'active',n['active'],'online',n['online'],'completed',n['completed'],'failed',n['failed'])
