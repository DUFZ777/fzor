"""Build the standalone pilot ZIP from an explicit list of tracked sources."""
import hashlib
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = 'FZOR_Network_development.zip'
MODULES = """client compute_plan contribution_view control_panel coordinator fzor local_pc
network_view neural_registry personal protocol quota_guard verify_release
windows_guard windows_init worker""".split()
TESTS = ['test_fzor', 'test_multicore', 'test_neural_release']
NETWORK = """README.md START_RU.md check_admin.py check_network.py check_vpn_plan.py
check_operator.py check_stage.py accept_pair.py enrollment.py gateway.py install.sh
manage.py preflight.sh requirements-linux.lock requirements-windows.lock requirements.txt verify_environment.py
vpn-stage.sh vpn_plan.py windows.ps1 fzor-gate07.service""".split()


def read(path):
    if path.is_symlink() or not path.is_file() or ROOT not in path.resolve().parents:
        raise ValueError(f'Expected a regular source file: {path}')
    return path.read_bytes()


def manifest(files):
    return ''.join(f'{hashlib.sha256(data).hexdigest()}  {name}\n'
                   for name, data in sorted(files.items())).encode('ascii')


def files():
    app = {f'{name}.py': read(ROOT / f'{name}.py') for name in MODULES}
    app.update({f'tests/{name}.py': read(ROOT / 'tests' / f'{name}.py') for name in TESTS})
    app['transport.py'] = read(HERE / 'transport.py')
    app['SHA256SUMS'] = manifest(app)
    bundle = {name: read(HERE / name) for name in NETWORK}
    bundle['LICENSE'] = read(ROOT / 'LICENSE')
    bundle['verify_bundle.py'] = read(ROOT / 'verify_release.py')
    bundle.update({'app/' + name: value for name, value in app.items()})
    bundle['SHA256SUMS'] = manifest(bundle)
    return bundle


def build(out):
    out = out.resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError('Choose an output directory outside the source tree')
    out.mkdir(exist_ok=True, parents=True)
    target = out / NAME
    entries = files()
    with zipfile.ZipFile(target, 'x', compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(entries.items()):
            item = zipfile.ZipInfo('network/' + name, (2026, 12, 21, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            z.writestr(item, data)
    print(hashlib.sha256(target.read_bytes()).hexdigest() + '  ' + target.name)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python3 -I -B network/build_network.py OUTSIDE_DIRECTORY')
    build(Path(sys.argv[1]))
