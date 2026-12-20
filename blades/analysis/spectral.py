"""Measure the production MAIN spectrum and a separate native-rate limit."""
from concurrent.futures import ThreadPoolExecutor
import csv
import subprocess
import tempfile

import numpy as np

from validate import ROOT, WORK, db


def measure(job):
    exe, rate, mode, peak, fold = job
    raw = subprocess.check_output([exe, str(rate), str(mode), str(peak), str(fold)])
    y = np.frombuffer(raw, dtype=float)
    assert len(y) == rate//10 and np.max(abs(y)) < 30
    bins = abs(np.fft.rfft(y))[1:2001]*np.sqrt(2)/len(y)
    mask = np.arange(1, 2001) % 307 == 0
    h, r = np.linalg.norm(bins[mask]), np.linalg.norm(bins[~mask])
    return ['fold' if fold else 'clip', peak, ('high','balanced','economy','native')[mode],
            rate, h, r, db(r/h), 10*(1+np.argmax(np.where(mask,0,bins))), *bins[mask]]


def main():
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        exe = folder + '/spectral'
        subprocess.run(['g++','-std=c++11','-O3', ROOT/'tests/spectral.cpp','-o',exe], check=True)
        rates = [(r, m) for r in (44100,48000,88200,96000) for m in range(3)]
        rates += [(r, 0) for r in (192000,384000,768000)]
        rates += [(192000*2**i, 3) for i in range(6)]
        jobs = [(exe,r,m,a,f) for f in (1,0) for a in (5,1,.1) for r,m in rates]
        with ThreadPoolExecutor(3) as pool, (WORK/'spectral.csv').open('w') as file:
            out = csv.writer(file,lineterminator='\n')
            out.writerow(['patch','peak_V','quality','rate_Hz','harmonic_Vrms','residual_Vrms',
                          'ratio_dB','largest_spur_Hz',*[f'h{i}_Vrms' for i in range(1,7)]])
            rows = list(pool.map(measure,jobs))
            for start in range(0,len(rows),len(rates)):
                group = rows[start:start+len(rates)]
                # Bound residual after ideal 20 kHz projection and subtraction.
                # A delay rotates bins without changing their norm.
                previous, fine = group[-2:]
                delta = np.linalg.norm(np.subtract(previous[8:],fine[8:]))/fine[4]
                floor = max(previous[5],fine[5])/fine[4]
                print(*fine[:2], 'harmonic change dB', db(delta), 'residual bound dB', db(floor))
                assert delta < 1e-4 and floor < 1e-6
                out.writerows(group)


if __name__ == '__main__':
    main()
