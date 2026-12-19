"""Compare Blades component models with the same corrected Zeners and controls."""
import argparse
import csv
import hashlib
from pathlib import Path
import re
import shutil
import tempfile

import numpy as np

from dynamics import slope
from sensitivity import unbounded
from validate import ROOT, WORK, core, model_library, spice


def run(path, deck, analysis):
    modules = (WORK/"ng/usr/lib").glob("*/ngspice/*.cm")
    init = "".join(f"codemodel {p}\n" for p in sorted(modules))
    return spice(path, deck, analysis, init=init)


def prepare(path, ti):
    shutil.copytree(ROOT/'spice', path/'spice')
    if not ti:
        return
    for name, digest in [
        ('OPA167x', 'a4a2f63b714c799bd4ccbf52fa71922d2786f93fcdfcc10f0b11377194beef77'),
        ('TL074', 'a5f384a32ed660490d7ad57b82ddad836dfcf3b462d9dd8987e8fd4de603b1f3')]:
        data = (WORK/'vendor'/f'{name}.lib').read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Check TI model revision for {name}')
        (path/f'{name}.lib').write_bytes(data)


def configure(path, ti, bandwidth):
    devices = core.DEVICES
    deck = model_library() + (ROOT/'spice/subcircuits/control.lib').read_text()
    if ti:
        devices = re.sub(r'(?s)\.subckt opa167x .*?\.ends opa167x',
                         '.include OPA167x.lib\n.include TL074.lib', devices)
        deck += '\nVplus vcc 0 12\nVminus vee 0 -12\n.global vcc vee\n'
        def amp(match):
            name, inputs, output = match.groups()
            part = 'TL074' if name in ('3', '19', '20') else 'OPA167x'
            return f'XIC{name}{inputs} vcc vee {output} {part}'
        deck = re.sub(r'^XIC(\d+)([A-D] \S+ \S+) (\S+) opa167x$', amp, deck, flags=re.M)
        # Sheet 3 uses IC18C/D for morph, sheet 5 uses IC3B/C for routing.
        start = deck.index('.subckt crossservo')
        end = deck.index('.ends crossservo', start) + len('.ends crossservo')
        servo = deck[start:end].replace('buf opa167x', 'vcc vee buf OPA167x')
        route = servo.replace('crossservo', 'routeservo').replace('OPA167x', 'TL074')
        deck = deck[:start] + servo + '\n' + route + deck[end:]
        deck = deck.replace('neg p crossservo', 'neg p routeservo').replace(
            'neg q crossservo', 'neg q routeservo')
        if ' opa167x' in deck or ' TL074' not in deck:
            raise ValueError('Check amplifier mapping')
    if bandwidth:
        # Filter the commanded current. Unity DC transimpedance preserves gain.
        devices = devices.replace('Bsignal 0 out', 'Bsignal 0 state').replace(
            '.ends v2164', f'Rlag state 0 1\nClag state 0 {1/(2*np.pi*bandwidth)}\n'
            'Gout 0 out state 0 1\n.ends v2164')
    (path/'spice/models/analog.lib').write_text(devices)
    return deck


def onset(path, deck, hz, bracket=(.035, .16)):
    def response(gain, steps):
        circuit = deck + f"""Vin input 0 dc 0 ac 1
Vf freq 0 {core.voltage(2*np.pi*core.RC*hz)}
Vr res 0 {core.voltage(gain)}
Xf input freq res hp bp lp filter1
.nodeset v(hp)=0 v(bp)=0 v(lp)=0
"""
        f, r, i = run(path, circuit, f'ac lin {steps} {.65*hz} {1.1*hz}\nwrdata measure.dat v(bp)')
        inv = 1/(r+1j*i)
        if len(f) != steps or not inv.imag[0] < 0 < inv.imag[-1] or np.any(np.diff(inv.imag)<=0):
            raise ValueError('Ambiguous crossing')
        return np.interp(0, inv.imag, f), np.interp(0, inv.imag, inv.real)

    low, high = bracket
    a, b = response(low, 601)[1], response(high, 601)[1]
    if not a < 0 < b:
        raise ValueError((hz, a, b))
    for _ in range(4):
        g = np.interp(0, [a,b], [low,high])
        freq, damping = response(g, 1201)
        if abs(damping) < 1e-6:
            return freq, core.voltage(g)
        if damping < 0:
            low, a = g, damping
        else:
            high, b = g, damping
    raise ValueError((hz, damping))


def ti_filter(path, deck, hz):
    # Independent operating point solves. Very weak shunts condition the
    # internal TI macro-model nodes without loading the signal path.
    results = []
    for shunt, bracket in [(None, (.045, .06)), (1e14, (.045, .06)),
                           (1e13, (.035, .16)), (1e18, (.035, .16)),
                           (1e15, (.045, .06)), (None, (.04, .12))]:
        options = f'.options rshunt={shunt}\n' if shunt else ''
        try:
            result = onset(path, deck+options, hz, bracket)
        except RuntimeError as exc:
            if 'nan' not in str(exc).lower():
                raise
            continue
        results.append(result)
        if len(results) == 2:
            np.testing.assert_allclose(results[0], results[1], rtol=2e-6)
            return results[0]
    raise ValueError((hz, 'Insufficient converged TI solutions'))


def gate(path, deck, step):
    circuit = deck + """
.options method=gear reltol=1e-4
Vin raw 0 .2
Vcv cv 0 pwl(0 0 1m 0 1.001m -5 3m -5 3.001m 0)
Xd raw cv pos neg drive drive1 drive=.43 fold=0 jack=1
"""
    t, y, cv = run(path, circuit, f'tran 1u 6m 0 {step}u\n'
                   'linearize v(drive) v(xd.gaincv)\nwrdata measure.dat v(drive) v(xd.gaincv)')
    np.testing.assert_allclose(t[-1], .006, atol=1e-6)
    active = np.mean(y[(t>.0005) & (t<.001)])
    muted = np.mean(y[(t>.002) & (t<.003)])
    if active-muted < .01 or not 10 < max(cv) < 12:
        raise ValueError('Drive did not gate')
    last = t[(t>=.003) & (abs(y-active)>.01*abs(active-muted))][-1]
    if last > .0059:
        raise ValueError('Incomplete recovery')
    return active, muted, max(cv), (last-.003)*1e6


def controls(path, deck):
    circuit = deck + """Vcv cv 0 dc 0 ac 1
Xfreq neg cv pre fc cutoff
Xreso neg cv rc resonance
"""
    f, a, b, c, d = run(path, circuit, 'ac dec 200 1 100000\nwrdata measure.dat v(fc) v(rc)')
    for h in (a+1j*b, c+1j*d):
        gain = abs(h/h[0])
        i = np.flatnonzero(gain < 2**-.5)[0]
        yield np.interp(2**-.5, gain[i-1:i+1][::-1], f[i-1:i+1][::-1])


def save(name, header, rows):
    with (WORK/f'{name}.csv').open('w') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(header.split(','))
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ti', action='store_true', help='also compare TI drive, control and filter models')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, args.ti)
        rows = []
        reference = np.loadtxt(ROOT/'reference/onset.csv', delimiter=',', skiprows=1)
        for bw in (0, 1000000, 500000, 250000):
            deck = configure(path, False, bw)
            for hz, nominal, *_ in reference:
                freq, voltage = onset(path, deck, hz)
                if not bw:
                    np.testing.assert_allclose(voltage, nominal, atol=2e-5)
                if bw == 500000:
                    for delta in (-.003, .003):
                        coarse, fine = [slope(path, hz, voltage+delta, n) for n in (96, 192)]
                        np.testing.assert_allclose(coarse, fine, rtol=.02)
                        if delta*fine <= 0:
                            raise ValueError((hz, 'Transient disagrees with onset'))
                rows.append([bw, hz, freq, voltage])
        save('board', 'pole_Hz,nominal_Hz,crossing_Hz,onset_V', rows)
        rows = []
        for profile in ['baseline', 'bounded'] + (['TI'] if args.ti else []):
            deck = configure(path, profile == 'TI', 0)
            if profile == 'baseline':
                model = path/'spice/models/analog.lib'
                model.write_text(unbounded(core.DEVICES))
            fine = gate(path, deck, .25)
            np.testing.assert_allclose(fine, gate(path, deck, .5), rtol=.01, atol=1e-6)
            rows.append([profile, *fine, *controls(path, deck)])
            print(*rows[-1], flush=True)
        if args.ti:
            ti_rows = [[hz, *ti_filter(path, deck, hz)] for hz in reference[:, 0]]
            save('board-ti', 'nominal_Hz,crossing_Hz,onset_V', ti_rows)
            np.testing.assert_allclose(rows[1][4], rows[2][4], atol=3)
        save('board-amps', 'profile,active_V,muted_V,peak_cv_V,recovery_us,pitch_Hz,reso_Hz', rows)


if __name__ == '__main__':
    main()
