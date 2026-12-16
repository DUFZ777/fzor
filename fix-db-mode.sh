#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo 'Run as root'; exit 1; }
exec /usr/bin/python3 -I -B - <<'PYFIX'
import os, pwd, stat
u = pwd.getpwnam('fzor06-coordinator')
d = os.open('/var/lib/fzor06-coordinator', os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
def owned(s):
    return s.st_uid == u.pw_uid and s.st_gid == u.pw_gid
s = os.fstat(d)
if not owned(s) or stat.S_IMODE(s.st_mode)!=0o700:
    raise SystemExit('Unexpected state directory. No repair.')
files=[]
for name in ('compute.db','compute.db-wal','compute.db-shm','compute.db-journal'):
    try:
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d)
    except FileNotFoundError:
        if name=='compute.db': raise
        continue
    s=os.fstat(fd)
    if not owned(s) or not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or stat.S_IMODE(s.st_mode) not in (0o600,0o640,0o644,0o660,0o664):
        raise SystemExit('Unexpected owner, type, link count or mode: '+name)
    files.append((name,fd))
for name,fd in files:
    os.fchmod(fd,0o600)
    if stat.S_IMODE(os.fstat(fd).st_mode)!=0o600:raise SystemExit('Check failed')
    print(name,'0600')
PYFIX
