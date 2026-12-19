"""Compare forced-control Blades filter transients with TI and bounded amplifiers."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from board import ROOT, WORK, configure, prepare, run, save
from validate import core, periods, render, signal


def duration(case, hz, amp):
    # Low-level harmonic bins are especially sensitive to residual ringing.
    if hz == 1000:
        return .032 if amp == .1 else .020
    return .016 if case == 'tone' and amp <= 1 else .008


def analog(job, tolerance):
    case, hz, res, amp, ti, resolution = job
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        prepare(path, ti)
        deck = configure(path, ti, 0)
        if case == 'osc':
            step = 1/(hz*resolution)
            stop = 160/hz
            source = f'pulse(0 2 1u 100n 100n {.1/hz} 10)'
        else:
            step = 1e-6*48/resolution
            stop = duration(case, hz, amp)
            source = (f'sin(0 {amp} 1000)' if case == 'tone' else
                      f'pwl(0 0 1m 0 1.001m {amp} 2m {amp} 2.001m -{amp} 3m -{amp} 3.001m 0)')
            deck += "\n.options abstol=1e-9 vntol=1e-5\n"
            # LP endpoint. IC9A's input and IC4B's virtual ground load OUT 1.
            deck += """Xm hp bp lp pos neg 0 out morph knob=0
Rinv out 0 31k
Rvca out 0 62k
"""
        deck += f"""
.options method=gear reltol={tolerance} itl4=100
Vin input 0 {source}
Vf freq 0 {core.voltage(2*np.pi*core.RC*hz)}
Vr res 0 {res}
Xf input freq res hp bp lp filter1
.nodeset v(hp)=0 v(bp)=0 v(lp)=0
"""
        nodes = 'v(bp) v(lp) v(hp)' if case == 'osc' else 'v(bp) v(lp) v(out)'
        t, bp, lp, out = run(path, deck, f'tran {step} {stop} 0 {step}\n'
                            f'linearize {nodes}\nwrdata measure.dat {nodes}')
        np.testing.assert_allclose(t[-1], stop, atol=step*.1)
        if case == 'osc':
            return periods(t, bp)
        return np.concatenate([metrics(case, t, bp, lp), metrics(case, t, bp, out)])


def metrics(case, t, bp, lp):
    if case == 'pulse':
        # Remove static offsets and measure from the beginning of release.
        y = lp - np.mean(lp[t>.0075])
        peak = max(abs(y))
        last = t[(t>=.003) & (abs(y)>.01*peak)][-1]
        assert last < .0074
        result = [peak, (last-.003)*1e6, np.ptp(bp)]
    else:
        # Last three 1 kHz cycles. Reject incomplete settling.
        n = round(.001/(t[1]-t[0]))
        y = lp[-3*n-1:-1]
        bins = abs(np.fft.rfft(y))*np.sqrt(2)/len(y)
        harmonic = np.linalg.norm(bins[6:61:3])
        result = [np.std(y), np.ptp(y), np.ptp(bp[-3*n-1:-1]), bins[3], harmonic,
                  20*np.log10(harmonic/bins[3]), np.std(y[:n])/np.std(y[-n:])-1]
    if case == 'tone' and abs(result[-1]) > .0002:
        raise ValueError("Incomplete settling")
    return np.array(result)


CASES = [('osc', hz, 1, 2) for hz in (440, 1000, 4000, 10000, 18000)]
CASES += [('tone', 2000, .45, a) for a in (.1, 1, 5, 8, 10, 12)]
CASES += [('tone', 1000, .60, a) for a in (.1, 1, 5)]
CASES += [('pulse', 2000, .45, a) for a in (5, 10, 12)]


def digital(path, job, rate):
    case, hz, res, amp = job
    if case == 'osc':
        t = np.arange(int(180*rate/hz))/rate
        x = amp*(t<.1/hz)
    else:
        t = np.arange(round(rate*duration(case, hz, amp))+1)/rate
        x = (amp*np.sin(2*np.pi*1000*t) if case == 'tone' else
             np.interp(t*1000, [1, 1.001, 2, 2.001, 3, 3.001], [0, amp, amp, -amp, -amp, 0]))
    frame = signal(len(t))
    frame[:, 0] = x
    frame[:, 1:4] = hz, res, 0.
    out, bp, lp = render(path, frame, rate, 1)
    if case == 'osc':
        return periods(t, bp, reconstruct=True)
    return np.concatenate([metrics(case, t, bp, lp), metrics(case, t, bp, out)])


def measure(job):
    case, hz, res, amp, ti, resolution = job
    # The TI overload switches can stall Newton iteration near the rails.
    # Use consistent tolerances across both steps, and cross-check separately.
    tol = .002 if ti and amp >= 10 else .001
    if case == 'osc':
        tol = 1e-5
    result = analog(job, tol)
    if ti and amp >= 10 and resolution == 192:
        check(case, result, analog(job, .003))
    print('OK', *job, tol, flush=True)
    return [*job, tol, *result]


def jobs():
    return [(*case, ti, resolution) for ti in (True, False) for case in CASES
            for resolution in ((192, 384) if case[0] == 'osc' else (96, 192))]


def check(case, coarse, fine):
    if case == 'osc':
        np.testing.assert_allclose(coarse, fine, rtol=.00028)
    elif case == 'pulse':
        for a, b in zip(coarse.reshape(2, 3), fine.reshape(2, 3)):
            np.testing.assert_allclose(a[[0, 2]], b[[0, 2]], rtol=.002)
            np.testing.assert_allclose(a[1], b[1], atol=2)
    else:
        for a, b in zip(coarse.reshape(2, 7), fine.reshape(2, 7)):
            np.testing.assert_allclose(a[:4], b[:4], rtol=.002)
            np.testing.assert_allclose(a[4], b[4], rtol=.005, atol=1e-6)


def report(path, rows):
    subprocess.run(['g++', '-std=c++11', '-O3', ROOT/'tests/probe.cpp', '-o', path/'probe'], check=True)
    tables = {name: [] for name in ('osc', 'tone', 'pulse')}
    for job in CASES:
        case = job[0]
        def record(model, rate, step, tol, result):
            if not np.isfinite(result).all():
                raise ValueError(job)
            tables[case].append([*job[1:], model, rate, step, tol, *result])
        for ti in (True, False):
            batch = sorted([row for row in rows if tuple(row[:5]) == (*job, ti)])
            assert len(batch) == 2 and batch[0][5]*2 == batch[1][5], job
            check(case, *[np.array(row[7:]) for row in batch])
            for row in batch:
                dt = (1e6/job[1] if case == 'osc' else 48)/row[5]
                record('TI' if ti else 'bounded', '', dt, row[6], row[7:])
        for rate in (144000, 192000):
            record('DSP', rate, '', '', digital(path, job, rate))
    for case, fields in [('osc', 'osc_Hz,bp_Vpp'),
                         ('pulse', 'peak_V,settle_us,bp_Vpp'),
                         ('tone', 'rms_V,span_V,bp_Vpp,fund_V,harmonic_V,thd_dB,cycle_drift')]:
        if case != 'osc':
            fields = ','.join(node+'_'+field for node in ('lp','out') for field in fields.split(','))
        save('large-'+case, 'tuning_Hz,res_V,input_peak_V,model,internal_Hz,max_step_us,reltol,'+fields,
             tables[case])


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(measure, jobs()))
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        report(Path(tmp), rows)
