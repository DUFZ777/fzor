"""Verify a clean extracted release before installation; reject unexpected files."""
from pathlib import Path
import hashlib,re

def main():
    root=Path(__file__).resolve().parent; seen=set()
    for line in (root/'SHA256SUMS').read_text(encoding='ascii').splitlines():
        digest,name=line.split('  ',1); p=root/name
        if not re.fullmatch('[a-f0-9]{64}',digest) or name in seen or name=='SHA256SUMS' or root not in p.resolve().parents or p.is_symlink() or not p.is_file(): raise SystemExit('Unsafe or missing manifest entry: '+name)
        seen.add(name)
        if hashlib.sha256(p.read_bytes()).hexdigest()!=digest: raise SystemExit('SHA256 mismatch: '+name)
    actual=set()
    for p in root.rglob('*'):
        if p.is_symlink(): raise SystemExit('Unexpected symbolic link: '+p.relative_to(root).as_posix())
        if p.is_file(): actual.add(p.relative_to(root).as_posix())
    if actual!=seen|{'SHA256SUMS'}: raise SystemExit('Unexpected or missing files: '+str(sorted(actual.symmetric_difference(seen|{'SHA256SUMS'}))))
    print(f'{len(seen)} SHA256 checks passed; no unexpected files')
if __name__=='__main__': main()
