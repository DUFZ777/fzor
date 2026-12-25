"""Offline integer conformance lab. No node credentials, leases or device discovery on import."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json

import protocol as wire

EXAMPLES = {
    'prime-count-v1': dict(limit=10_000, chunk=1250),
    'variance-int-v1': dict(count=16_000, chunk=2000, seed=88, offset=10**15, spread=50),
    'monte-carlo-pi-v1': dict(count=16_000, chunk=2000, seed=123),
}
CLASSES = ('cpu', 'gpu', 'accelerator')
MAX_ITEMS = 65536

# Only this reviewed, constant program is built. No generated or network-supplied code.
SOURCE = r"""
inline ulong sample64(ulong x) {
    x += 0x9E3779B97F4A7C15UL;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9UL;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBUL;
    return x ^ (x >> 31);
}
__kernel void primes(uint lo, __global uint *out) {
    uint k = get_global_id(0), n = lo + k;
    uint prime = (uint)(n >= 2);
    for (uint p = 2; p*p <= n; ++p) {
        if (n % p == 0) { prime = 0; break; }
    }
    out[k] = prime;
}
__kernel void residues(uint lo, ulong seed, uint spread, __global uint *out) {
    uint k = get_global_id(0);
    out[k] = (uint)(sample64(seed + (ulong)(lo+k)) % spread);
}
__kernel void circle(uint lo, ulong seed, __global uint *out) {
    uint k = get_global_id(0);
    ulong pos = seed + 2UL * (lo+k);
    ulong a = sample64(pos) >> 32, b = sample64(pos+1UL) >> 32;
    // a*a + b*b < 2^64, without overflowing the 64-bit addition.
    out[k] = (uint)(a*a <= (~(ulong)0) - b*b);
}
"""


def select(devices, index):
    if not devices:
        raise ValueError('Requested OpenCL device class unavailable. No fallback.')
    if index is None and len(devices) != 1:
        raise ValueError('Multiple devices. Select an index explicitly with --index.')
    return devices[wire.integer(0 if index is None else index, 0, len(devices)-1)]


class OpenCL:
    def __init__(self, kind, index=None):
        if kind not in CLASSES:
            raise ValueError('Unknown device class')
        import numpy as np
        import pyopencl as cl
        flag = getattr(cl.device_type, kind.upper())
        devices = [d for p in cl.get_platforms() for d in p.get_devices() if d.type & flag]
        device = select(devices, index)
        if not (device.available and device.compiler_available and device.endian_little and np.little_endian):
            raise ValueError('Need an available little-endian device, compiler and host')
        self.cl, self.np = cl, np
        self.ctx = cl.Context(devices=[device])
        self.queue = cl.CommandQueue(self.ctx, device=device)
        program = cl.Program(self.ctx, SOURCE).build(options=['-cl-std=CL1.2'])
        self.kernels = {op: cl.Kernel(program, name) for op, name in
                        zip(EXAMPLES, ('primes', 'residues', 'circle'), strict=True)}

    def compute(self, op, part):
        lo, hi = wire.validate_part(op, part)
        n = wire.integer(hi-lo, 1, MAX_ITEMS)
        cl, np = self.cl, self.np
        args = [np.uint32(lo)]
        if 'seed' in part:
            args.append(np.uint64(part['seed']))
        if 'spread' in part:
            args.append(np.uint32(part['spread']))
        result = np.empty(n, dtype=np.uint32)
        buf = cl.Buffer(self.ctx, cl.mem_flags.WRITE_ONLY, result.nbytes)
        event = self.kernels[op](self.queue, (n,), None, *args, buf)
        cl.enqueue_copy(self.queue, result, buf, is_blocking=True, wait_for=[event])
        values = result.tolist()
        if op == 'prime-count-v1':
            return {'count': sum(values)}
        if op == 'monte-carlo-pi-v1':
            return {'n': n, 'hits': sum(values)}
        # The contract allows squares and totals larger than a machine word.
        full = [part['offset'] + v for v in values]
        return {'n': n, 'sum': sum(full), 'sum_sq': sum(v*v for v in full)}


def experiment(op, secondary=None):
    """Fixed plan only. Recompute each secondary output before combining."""
    parts = wire.split(op, EXAMPLES[op])
    outputs = [None] * len(parts)
    external = 0
    with ThreadPoolExecutor(max_workers=1) as pool:
        for i in range(0, len(parts), 2):
            other = i + 1
            dispatch = secondary is not None and other < len(parts)
            if dispatch:
                task = pool.submit(secondary, op, parts[other].copy())
            outputs[i] = wire.compute(op, parts[i])
            if other >= len(parts):
                break
            ref = wire.compute(op, parts[other])
            received = task.result() if dispatch else ref
            wire.validate_result(op, parts[other], received)
            if received != ref:
                raise ValueError(f'Exact result mismatch for {op}, fragment {other}')
            outputs[other] = received
            external += int(dispatch)
    return dict(operation=op, python_parts=len(parts)-external, opencl_parts=external,
                exact_rechecks=external, result=wire.reduce(op, outputs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--opencl', choices=CLASSES, help='Also use this class for half of the fragments')
    parser.add_argument('--index', type=int, help='Local index within the selected OpenCL class')
    parser.add_argument('--run', action='store_true', required=True, help='Run the three small CPU-verified examples')
    args = parser.parse_args()
    if args.opencl is None and args.index is not None:
        parser.error('--index requires --opencl')
    try:
        device = OpenCL(args.opencl, args.index) if args.opencl else None
        rows = [experiment(op, device.compute if device else None) for op in EXAMPLES]
    except Exception as exc:
        parser.exit(1, f'Lab stopped ({type(exc).__name__}): {exc}\n')
    print(json.dumps(dict(scope='local-only', contract=wire.CONTRACT,
                          opencl_class=args.opencl, results=rows), indent=2))


if __name__ == '__main__':
    main()
