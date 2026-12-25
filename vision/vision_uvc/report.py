import sys
import numpy as np

def report(path, duration):
    tx = np.loadtxt(path + '/tx', dtype=np.int64, comments='[')
    rx = np.loadtxt(path + '/rx', dtype=np.int64, comments='[')
    seq, stamp = tx.T
    tick, received, wall, valid = rx.T[:4]
    assert np.all(np.diff(stamp) > 0)
    indices = np.searchsorted(stamp, received)
    assert np.array_equal(stamp[indices], received)
    matched = seq[indices]
    start = tick[0] + 2_000_000_000
    elapsed = (tick - start) // 1_000_000_000
    mask = (elapsed >= 0) & (elapsed < duration)
    print('window gaps', np.sum(np.diff(matched[mask])-1), 'startup missed', matched[0]-seq[0])
    bins = np.bincount(elapsed[mask & (valid == 1)], minlength=duration)
    delay = (wall - received) / 1e6
    print('tx rx', len(tx), len(rx), 'seq gaps', np.sum(np.diff(seq)-1),
          'missing', np.sum(np.diff(matched)-1), 'order errors', np.sum(np.diff(matched)<=0),
          'invalid', np.sum(valid!=1))
    print('window', duration, 'frames', bins.sum(), 'fps', bins.mean(), bins.min(), bins.max(),
          'below150', np.sum(bins<150), 'max gap ms', np.max(np.diff(tick[mask]))/1e6)
    assert tick[-1] >= start + duration * 1_000_000_000
    for i in range(0, duration, 60):
        samples = delay[(elapsed >= i) & (elapsed < i+60)]
        print(i, 'lat ms', np.round(np.percentile(samples, [50,99,100]), 3))
    print('total latency', np.round(np.percentile(delay[mask], [50,95,99,100]), 3))
    if rx.shape[1] == 8:
        start, prepared, inferred, boxes = rx.T[4:]
        stages = np.stack([prepared-start, inferred-prepared, tick-inferred])
        print('pre inference post mean ms', stages[:, mask].mean(axis=1)/1e6)
        print('frames with detections', np.count_nonzero(boxes[mask]))
    data = np.loadtxt(path+'/resources', usecols=(1,2))
    for name, rows in [('receiver',data[::2]), ('camera',data[1::2])]:
        print(name, 'RSS KiB first/max/last', rows[0,0], rows[:,0].max(), rows[-1,0],
              'CPU %', rows[-1,1])

if __name__ == '__main__':
    report(sys.argv[1], int(sys.argv[2]))
