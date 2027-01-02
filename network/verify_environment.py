"""Verify already installed dependency versions against the operator-accepted lock."""
from importlib.metadata import version
from pathlib import Path
import sys
if __name__=='__main__':
    p=Path(__file__).with_name('requirements-linux.lock')
    for line in p.read_text().splitlines():
        if not line or line.startswith('#'):continue
        name,expected=line.split()[0].split('==',1)
        actual=version(name)
        if actual!=expected:sys.exit(f'Version mismatch: {name} {actual} (expected {expected})')
    print('All locked dependency versions match')
