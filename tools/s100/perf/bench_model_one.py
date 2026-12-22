#!/usr/bin/env python3
"""Benchmark one .hbm model on the S100 BPU (inference only)."""
import argparse
import statistics
import time

import numpy as np
import hbm_runtime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('model')
    ap.add_argument('--n', type=int, default=200)
    ap.add_argument('--cores', type=int, nargs='+', default=[0])
    args = ap.parse_args()
    try:
        rt = hbm_runtime.HB_HBMRuntime(args.model)
        name = rt.model_names[0]
        ins = rt.input_names[name]
        shapes = rt.input_shapes[name]
        rt.set_scheduling_params(bpu_cores={name: list(args.cores)})
        feed = {}
        desc = []
        for k in ins:
            shp = tuple(int(x) for x in shapes[k])
            feed[k] = np.full(shp, 128, np.uint8)
            desc.append(f'{k}{list(shp)}')
        t0 = time.perf_counter()
        rt.run({name: feed})
        load_ms = (time.perf_counter() - t0) * 1e3
        for _ in range(20):
            rt.run({name: feed})
        ts = []
        for _ in range(args.n):
            t = time.perf_counter()
            rt.run({name: feed})
            ts.append(time.perf_counter() - t)
        m = statistics.mean(ts)
        s = sorted(ts)
        p95 = s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]
        print(f'MODEL {args.model} inputs={" ".join(desc)} '
              f'mean_ms={m * 1e3:.3f} p95_ms={p95 * 1e3:.3f} '
              f'fps={1 / m:.1f} first_run_ms={load_ms:.1f}', flush=True)
    except Exception as e:  # noqa: BLE001
        print(f'MODEL {args.model} FAIL {e!r}', flush=True)


if __name__ == '__main__':
    main()
