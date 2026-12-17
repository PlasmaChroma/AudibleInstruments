"""Measure nominal Blades CV bandwidth and the small-signal oscillation boundary."""
import argparse
import csv
import shutil
from pathlib import Path
import tempfile

import numpy as np

from validate import ROOT, WORK, core, model_library, spice, db


def controls(path, knob):
    trim = 2500 * (.3 / (.66*np.log10(2)) - 1)
    deck = model_library() + f"""
.include spice/subcircuits/control.lib
Vcv cv 0 dc 0 ac 1
Vstim stim 0 .1
Xfreq neg cv pre fc cutoff knob={knob} trim={trim}
Xreso neg cv rc resonance knob={knob}
Xmode 0 stim 0 pos neg cv mode morph knob={knob}
Xroute 0 stim 0 pos neg cv normal main routing knob={knob}
Rload normal 0 30k
Xdrive stim cv pos neg drive drive1 drive={knob} fold=0 jack=1
"""
    # Observe control nodes before audio filtering. Inside an active VCA
    # the local gain derivative is constant in a small-signal AC analysis.
    nodes = {'pitch': 'fc', 'resonance': 'rc', 'drive': 'xdrive.gaincv',
             'mode': 'xmode.b' if knob <= .5 else 'xmode.a',
             'main': 'xroute.q'}
    if knob >= .5:
        nodes['normal'] = 'xroute.p'
    ports = ' '.join(f'v({p})' for p in nodes.values())
    data = spice(path, deck, f'ac dec 100 1 100000\nwrdata measure.dat {ports}')
    freq = data[0]
    for name, re, im in zip(nodes, data[1::2], data[2::2]):
        z = re + 1j*im
        if abs(z[0]) < 1e-4:
            raise ValueError((name, knob, 'inactive control'))
        h = z/z[0]
        gain = db(h)
        phase = np.unwrap(np.angle(h))*180/np.pi
        i = np.flatnonzero(gain < -3.0103)[0]
        corner = np.interp(-3.0103, gain[i-1:i+1][::-1], freq[i-1:i+1][::-1])
        yield [name, knob, re[0], corner, *[np.interp(f, freq, v)
            for f in (1000, 5000, 10000) for v in (gain, phase)]]


def slope(path, hz, voltage, resolution):
    # A 2 mV pulse keeps the BP signal below the nonlinear limiting region.
    dt = 1/(resolution*hz)
    time, b = core.run(path, 'corrected', hz, 10**(-voltage/.66),
        f'tran {dt} {60/hz} 0 {dt}\nlinearize v(bp)\nwrdata response.dat v(bp)',
        source=f'pulse(0 2m {dt} 10n 10n {.05/hz} 10)')
    np.testing.assert_allclose(time[-1], 60/hz, atol=dt)
    peaks = np.where((b[1:-1] > b[:-2]) & (b[1:-1] >= b[2:]))[0]+1
    peaks = peaks[time[peaks] > 5/hz]
    if len(peaks) < 40 or np.any(b[peaks] <= 0):
        raise ValueError('Incomplete ringing envelope')
    return np.polyfit(time[peaks]*hz, np.log(b[peaks]), 1)[0]


def onset(path, hz):
    # At the BP phase crossing the sign of Re(1/Hbp) changes at onset.
    def boundary(steps):
        gains = [.04, .06]
        damping = [core.response(path, 'corrected', hz, g, steps)[1] for g in gains]
        if not damping[0] < 0 < damping[1]:
            raise ValueError('Unbracketed onset')
        return core.voltage(np.interp(0., damping, gains))
    v = boundary(601)
    np.testing.assert_allclose(v, boundary(301), atol=1e-6)
    ideal = core.voltage(.05)
    # R14 with the 100k summing resistor and no external CV.
    k = np.linspace(0., 1., 10001)
    port = k/(1+.1*k*(1-k))
    row = [hz, v, ideal, 100*np.interp(v, port, k), 100*np.interp(ideal, port, k)]
    for offset in (-.003, .003):
        coarse, fine = [slope(path, hz, v+offset, n) for n in (96, 192)]
        np.testing.assert_allclose(coarse, fine, rtol=.01)
        if not offset*fine > 0:
            raise ValueError('Transient disagrees with AC onset')
        row.append(fine)
    # Vary only the op-amp pole capacitor for small-signal sensitivity.
    # A temporary model copy keeps the checked-in circuit unchanged.
    model = path/'spice/models/analog.lib'
    original = model.read_text()
    try:
        for cap in ('2n', '.5n'):
            altered = original.replace('Cp pole 0 1n', 'Cp pole 0 '+cap)
            if altered == original:
                raise ValueError('Check op-amp pole model')
            model.write_text(altered)
            row.append(boundary(601))
    finally:
        model.write_text(original)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true', help='update tracked reference tables')
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True)
    target = ROOT/'reference' if args.write else WORK
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        shutil.copytree(ROOT/'spice', path/'spice')
        rows = [row for knob in (.125, .25, .5, .75, .875) for row in controls(path, knob)]
        limits = [onset(path, hz) for hz in (100, 440, 1000, 4000, 10000, 18000)]
    for name, header, values in [
        ('cv-response', 'control,knob,port_V_per_V,corner_Hz,dB_1k,deg_1k,dB_5k,deg_5k,dB_10k,deg_10k', rows),
        ('onset', 'nominal_Hz,spice_V,ideal_V,spice_knob_percent,ideal_knob_percent,log_slope_minus3mV,log_slope_plus3mV,half_GBW_V,double_GBW_V', limits)]:
        with (target/f'{name}.csv').open('w', newline='') as out:
            writer = csv.writer(out, lineterminator='\n')
            writer.writerow(header.split(','))
            writer.writerows([[v if isinstance(v, str) else f'{v:.9g}' for v in row] for row in values])
        print(target/f'{name}.csv')


if __name__ == '__main__':
    main()
