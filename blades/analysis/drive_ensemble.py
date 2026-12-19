"""Cross-check IC4A and IC4D with the TI amplifiers and alternative VCA fits."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import tempfile
import numpy as np
from board import ROOT, WORK, run, save, configure, prepare

FITS = np.loadtxt(ROOT/'reference/fixture-ambiguity.csv', delimiter=',', skiprows=1)[::6, :2]


def circuit(path, variant, source, cv=None, fold=1, temp=27, knob=1, scale=1):
    deck = configure(path, True, 0)
    if variant != 'ideal':
        cap, gm = FITS[int(variant)]
        deck += f"""
.include spice/models/ssm-core.lib
.subckt paircell input output ctrl
Rmode vcc mode {6200*scale}
Xcore input output ctrl mode vcc vee ssmcore beta=407 ratio=.08965 cap={cap}p gm={gm}
.ends paircell
"""
        if temp == 45 and cap == .2:
            # Seed the junction voltages only at startup for this stiff corner.
            deck = deck.replace('.ends paircell', '.ic v(xcore.left)=-.65 v(xcore.right)=-.65 '
                                'v(xcore.mirrorL)=.75 v(xcore.mirrorR)=.75\n.ends paircell')
        deck = deck.replace('gaincv v2164 mincv=-0.9', 'gaincv paircell')
        deck = deck.replace('bias sum half v2164', 'bias sum half paircell')
    return deck + f"""
.temp {temp}
.options method=gear reltol=1e-4 itl1=500 itl4=100
Vin raw 0 {source}
Vcv cv 0 {cv or 0}
Xd raw cv pos neg drive drive1 drive={knob} fold={fold} jack={int(cv is not None)}
"""


BINS = {'sine': [2, 4, 6], 'pair': [8, 6, 12], 'mod': [2, 4, 8], 'offset': [2, 3, 7]}
MODELS = ['ideal', '0', '1', '2']


def bench(path):
    from fixture import checked_sine
    configure(path, False, 0)
    data = np.loadtxt(ROOT/'reference/scope.csv', skiprows=1, delimiter=',')
    for model in MODELS:
        kw = dict(model='ideal')
        cap = 'ideal'
        if model != 'ideal':
            cap, gm = FITS[int(model)]
            kw = dict(params=f'beta=407 ratio=.08965 cap={cap}p gm={gm}')
        thd = checked_sine(path, 2*np.sqrt(2)*.775, mode=7500, cf=100, **kw)[2]
        for vpp, cv, span, _, _, gain, _ in data:
            if span > 20:
                continue  # exclude clipped captures
            y = checked_sine(path, vpp, freq=2000, cv=cv, rail=12, cf=100,
                             resistance=33000, comp=560, gbw=3e6, mode=6800, **kw)
            yield [cap, vpp, cv, gain, 20*np.log10(y[0]/vpp), y[3], thd]


def check_bench():
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, False)
        save('ensemble-bench', 'cap_pF,input_Vpp,cv_V,observed_dB,model_dB,offset_V,classA_THD_pct',
             list(bench(path)))




def simulate(job):
    model, case, temp, scale, step = job
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, True)
        cv = {'mod': 'sin(3 2 3k)', 'offset': 'sin(3 2 2.5k)'}.get(case)
        if case == 'gate':
            cv = 'pwl(0 0 1m 0 1.001m -5 3m -5 3.001m 0)'
            deck = circuit(path, model, .2, cv, fold=0, knob=.43)
        else:
            deck = circuit(path, model, 'sin(0 5 1k)', cv, temp=temp, scale=scale)
            if case == 'pair':
                deck = deck.replace('Vin raw 0 sin(0 5 1k)',
                                    'Vin raw mid sin(0 2.5 4k)\nVtwo mid 0 sin(0 2.5 5k)')
        nodes = 'v(drive) v(xd.gaincv) v(xd.clip)'
        analysis = (f'tran .5u 4m 0 {step}u uic\n'
                    f'linearize {nodes}\nwrdata measure.dat {nodes}')
        t, y, g, clip = run(path, deck, analysis)
        np.testing.assert_allclose(t[-1], .004, atol=1e-9)
        if case == 'gate':
            # Cancel input-independent offsets, including CV feedthrough.
            negative = deck.replace('Vin raw 0 0.2', 'Vin raw 0 -0.2')
            tn, yn, _, _ = run(path, negative, analysis)
            np.testing.assert_allclose(t, tn)
            y = (y-yn)/2
            on = np.mean(y[(t>.0005) & (t<.001)])
            off = np.mean(y[(t>.002) & (t<.003)])
            last = t[(t>=.003) & (abs(y-on)>.01*abs(on-off))][-1]
            assert on-off > .01 and last < .0039 and 10 < max(g) < 12
            values = [on, off, max(g), (last-.003)*1e6]
        else:
            w = slice(-4001, -1)
            spec = abs(np.fft.rfft(y[w]))*np.sqrt(2)/4000
            values = [*spec[BINS[case]], np.mean(y[w]), np.mean(g[w]), np.ptp(clip[w])]
        label = 'ideal' if model == 'ideal' else str(FITS[int(model), 0])
        print(job, *values, flush=True)
        return [label, case, temp, scale, step, *values]


def cases():
    jobs = [(m, case, 27, 1, step) for step in (.4, .2)
            for case in [*BINS, 'gate'] for m in MODELS]
    jobs += [(m, 'sine', temp, scale, .2) for temp, scale in
             [(10, 1), (45, 1), (27, .99), (27, 1.01)] for m in MODELS[1:]]
    jobs += [(m, 'sine', t, 1, step) for t in (10, 45)
             for m, step in [('ideal', .2), ('ideal', .4), ('1', .4)]]
    return jobs + [('0', 'sine', 45, 1, .4)]


def report(rows):
    fine = {tuple(r[:4]): r[5:] for r in rows if r[4] == .2}
    for row in rows:
        if row[4] == .4:
            tol = [.0001, .0001, .001, .51] if row[1] == 'gate' else .0002
            delta = np.abs(np.subtract(row[5:], fine[tuple(row[:4])]))
            if np.any(delta > tol):
                raise ValueError((row, delta))
    header = 'cap_pF,case,temp_C,mode_scale,step_us,'
    save('ensemble-tones', header+'carrier_V,product1_V,product2_V,dc_V,control_V,clip_Vpp',
         [r for r in rows if r[1] != 'gate'])
    save('ensemble-gate', header+'on_V,off_V,peak_cv_V,recovery_us',
         [r for r in rows if r[1] == 'gate'])


if __name__ == '__main__':
    check_bench()
    with ProcessPoolExecutor(8) as pool:
        report(list(pool.map(simulate, cases())))
