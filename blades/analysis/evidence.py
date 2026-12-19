"""Cross-check V2164 gain bounds and separate fixture and device bandwidth."""
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from validate import ROOT, render, signal

from board import WORK, configure, onset, prepare, run, save


def clipping():
    # 2 kHz sine, equal 33k resistors and 100p feedback, 6.8k MODE.
    # Compare the requested TL072 output with the reported negative swing.
    load = math.hypot(1, 2*math.pi*2000*33000*100e-12)
    for vpp, cv, clipped in [(1,-.8,False), (1,-.9,True), (2,-.6,False), (2,-.7,True)]:
        gain = 10**(-cv/.66)
        vpk = vpp/2*gain/load
        capped = vpp/2*min(10,gain)/load
        yield [vpp, cv, int(clipped), capped, vpk]


def drive_cv(path):
    # Extend only IC4D, and only as far as the external experiment.
    deck = configure(path, False, 0)
    circuit = deck + """
Vin raw 0 0
Vcv cv 0 0
Xd raw cv pos neg drive drive1 drive=1 fold=0 jack=1
"""
    analysis = 'dc Vcv 0 5 .01\nwrdata measure.dat v(xd.gaincv)'
    cv, control = run(path, circuit, analysis)
    print('First CV past 20 dB at full drive', cv[control < -.66][0])
    for source in (0, 2.5, 3, 4, 5):
        test = circuit.replace('Vcv cv 0 0', f'Vcv cv 0 {source}')
        historical = test.replace('gaincv v2164 mincv=-0.9', 'gaincv v2164')
        if historical == test:
            raise ValueError('Check IC4D limit')
        ac = 'ac lin 3 100 1900\nwrdata measure.dat v(drive)'
        gains = []
        for variant in (historical, test):
            _, re, im = run(path, variant.replace('Vin raw 0 0', 'Vin raw 0 dc 0 ac 1'), ac)
            gains.append(math.hypot(re[1], im[1]))
        yield [source, control[round(source*100)], *gains]


def patched_drive(path):
    """Compare the compiled static waveshaper against the full IC4D deck."""
    subprocess.run(['g++', '-std=c++11', '-O3', ROOT/'tests/probe.cpp',
                    '-o', path/'probe'], check=True)
    deck = configure(path, False, 0)
    for cv in (5/2.2, 2.7, 2.71, 3, 4, 5, 6, 7, 10):
        for fold in (0, 1):
            circuit = deck + f"""Vin raw 0 0
Vcv cv 0 {cv}
Xd raw cv pos neg drive drive1 drive=1 fold={fold} jack=1
"""
            x, y = run(path, circuit, 'dc Vin -5 5 .005\nwrdata measure.dat v(drive)')
            frame = signal(len(x))
            frame[:, 0] = x
            frame[:, 4:7] = 1, fold, cv
            actual, = render(path, frame, 48000, -1)
            peak = max(abs(y-actual))
            if peak > .01:
                raise ValueError((cv, fold, peak))
            yield [cv, fold, y[1001]/x[1001], actual[1001]/x[1001], peak]


def bandwidth(path):
    # Assume two independent unity-DC first-order sections. At the measured
    # -3 dB point their squared inverse magnitudes must multiply to two.
    corner = 1/(2*math.pi*30000*10e-12)
    inferred = 500000 / math.sqrt(2/(1+(500000/corner)**2)-1)
    print('Fixture and inferred residual poles (Hz)', corner, inferred)
    for pole in (0, 500000, 1500000, inferred):
        deck = configure(path, False, pole)
        for hz in (100, 440, 1000, 4000, 10000, 18000):
            yield [pole, hz, *onset(path, deck, hz)]


if __name__ == '__main__':
    rows = list(clipping())
    for threshold in (10.9, 11.1):
        assert sum((row[3] >= threshold) == row[2] for row in rows) == 2
        assert all((row[4] >= threshold) == row[2] for row in rows)
    save('external-clipping', 'input_Vpp,cv_V,observed_clip,capped_demand_Vpk,extended_demand_Vpk', rows)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, False)
        save('drive-cv-limit', 'cv_V,IC4D_control_V,historical_V_per_V,extended_V_per_V',
             list(drive_cv(path)))
        save('drive-cv-dc', 'cv_V,fold,spice_gain_5mV,dsp_gain_5mV,max_error_V',
             list(patched_drive(path)))
        save('fixture', 'pole_Hz,nominal_Hz,crossing_Hz,onset_V', list(bandwidth(path)))
