"""Compare the compiled Rack callback with asymmetric two-channel Blades decks."""
from concurrent.futures import ProcessPoolExecutor
import csv
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from validate import ROOT, WORK, core, db, model_library, spice

REPO = ROOT.parent
AUDIT = WORK/'audit'
SDK = REPO.parent/'Rack-SDK'
RATES = (44100, 48000, 88200, 96000, 192000)
QUALITIES = ('high', 'balanced', 'economy')
# Physical travel in Rack parameter order. The first two are normalized log knobs.
PATCHES = {
    'noon': [.5]*10 + [0]*4 + [.5, 0, 0],
    'cascade': [.71,.62, .32,.57, .38,.51, .12,.28, .15,.73, -.6,.83, .7,-.45, .89,.72,0],
    'linked': [.64,.5, .61,.41, .47,.31, .32,.67, .48,.23, .72,-.45, -.6,.75, .68,-.6,1],
    'external': [.59,.78, .21,.6, .58,.43, .75,.36, .82,.41, -.8,.5, .53,-.79, .36,.8,0],
    'fold': [.83,.69, .4,.3, .69,.52, .93,.84, .1,.64, 0,0,0,0, .59,0,0],
}
# Jack voltages from V/oct 1 through routing. NaN represents an absent cable.
CV = [.17,-.21, .28,-.32, .31,-.36, 1.8,np.nan, -.3,.42, .52]


def build():
    AUDIT.mkdir(parents=True, exist_ok=True)
    subprocess.run(['g++', '-std=c++11', '-O3', '-I'+str(SDK/'include'), '-I'+str(SDK/'dep/include'),
                    ROOT/'tests/rack_probe.cpp', './plugin.so', '-L'+str(SDK), '-lRack',
                    '-o', AUDIT/'rack-probe'], check=True, cwd=REPO)


def render(params, ports, rate, quality):
    values = np.array(params, dtype=float)
    values[:2] = np.log2(8.) + values[:2]*np.log2(18000./8.)
    raw = subprocess.check_output([AUDIT/'rack-probe', str(rate), quality], cwd=REPO,
        input=values.tobytes()+ports.tobytes(),
        env=dict(os.environ, LD_LIBRARY_PATH=str(SDK)))
    result = np.frombuffer(raw, dtype=float).reshape(len(ports), 3)
    assert np.isfinite(result).all() and abs(result).max() < 30
    return result


def controls(p, cv):
    # The control subcircuits already include 5k control-pin loads. Isolate
    # the filter pins with unity buffers to avoid double-counting the loads.
    trim = 2500*(.3/(.66*np.log10(2))-1)
    s = '.include spice/subcircuits/shift.lib\n.include spice/subcircuits/control.lib\n'
    for i in range(2):
        prev = 'pre0' if i else '0'
        s += f'''Vvo{i} vo{i} 0 {cv[i]}
Vfm{i} fm{i} 0 {cv[2+i]}
Vrc{i} rc{i} 0 {cv[4+i]*p[12+i]}
Xt{i} neg vo{i} fm{i} {prev} pre{i} fc{i} tuning knob={p[i]} amount={p[10+i]} trim={trim} second={i} link={i*p[16]}
Xr{i} neg rc{i} res{i} resonance knob={p[2+i]}
'''
    return s


# Index, SPICE voltage source, modulation in volts, Hz. Attenuverters
# precede the equivalent inputs in control.lib and mix.lib.
MOVING = [(2,'Vvo0',.27,200), (5,'Vfm1',.41,300), (6,'Vrc0',.31,700),
          (8,'Vdrive0',.6,1100), (11,'Vmode1',.48,1300), (12,'Vrt',.53,1700)]


def circuit(path, name, cv, sources, match, moving=False, params=None):
    p = PATCHES[name] if params is None else params
    deck = model_library()
    offsets = [0.,0.]
    if match:
        # Translate only zero-CV cutoff bias. Leave the response to all
        # external controls and both physical input normals under test.
        zero = deck + controls(p, np.zeros(11))
        bias = spice(path, zero, 'op\nwrdata measure.dat v(fc0) v(fc1)')[1:]
        for i in range(2):
            k = p[i] if not (i and p[16]) else p[0]+p[1]-.5
            hz = 8*(18000/8)**k
            offsets[i] = core.voltage(hz*2*np.pi*core.RC)-bias[i]
    deck += controls(p, cv)
    deck += f'''Vraw raw 0 {sources[0]}
Vaux aux 0 {sources[1]}
Vrt rt 0 {p[15]*cv[10]}
Xroute raw a b pos neg rt normal main routing knob={p[14]}
'''
    for i, out in enumerate(('a','b')):
        audio = 'raw' if not i else 'aux' if name == 'external' else 'normal'
        jack = int(np.isfinite(cv[6+i]))
        fold = (81**p[6+i]-1)/80
        deck += f'''Vdrive{i} dc{i} 0 {cv[6+i] if jack else 0}
Vmode{i} mc{i} 0 {cv[8+i]}
Bfc{i} f{i} 0 V={{v(fc{i})+({offsets[i]})}}
Bres{i} r{i} 0 V={{v(res{i})}}
Xd{i} {audio} dc{i} pos neg drive{i} drive1 drive={p[4+i]} fold={fold} jack={jack}
Xf{i} drive{i} f{i} r{i} hp{i} bp{i} lp{i} filter1
Xm{i} hp{i} bp{i} lp{i} pos neg mc{i} {out} morph knob={p[8+i]}
'''
    if moving:
        lines = deck.splitlines()
        for port, source, depth, hz in MOVING:
            index, = [i for i,line in enumerate(lines) if line.startswith(source+' ')]
            start, dc = lines[index].rsplit(' ',1)
            scale = {6:p[12],12:p[15]}.get(port,1.)
            lines[index] = f'{start} sin({dc} {depth*scale} {hz})'
        deck = '\n'.join(lines)+'\n'
    return deck


def voltages(name):
    return CV if name in ('cascade','linked','external') else [0]*6+[np.nan]*2+[0]*3


def ports(name, n):
    return np.tile([0.,0. if name == 'external' else np.nan]+voltages(name), (n,1))


def gains(path, writer):
    for name, params in PATCHES.items():
        for source in ([0,1] if name == 'external' else [0]):
            inputs = ['dc 0 ac 0']*2
            inputs[source] = 'dc 0 ac 1'
            for match in (True,False):
                deck = circuit(path, name, voltages(name), inputs, match)
                values = spice(path, deck, 'ac lin 100 100 10000\nwrdata measure.dat v(a) v(b) v(main)')
                ref = values[1::2]+1j*values[2::2]
                for rate in RATES if match else (48000,):
                    f = ports(name,rate//10)
                    f[0,source] = .0001
                    for q in QUALITIES if match else ('high',):
                        y = render(params, f, rate, q)
                        spec = np.fft.rfft(y,axis=0).T[:,10:1001:10]/.0001
                        smaller = f.copy()
                        smaller[0,source] *= .1
                        check = np.fft.rfft(render(params, smaller, rate, q),axis=0).T[:,10:1001:10]/.00001
                        for i, output in enumerate(('out1','out2','main')):
                            for j, hz in enumerate(values[0]):
                                if abs(ref[i,j]) > .01:
                                    ratio = spec[i,j]/ref[i,j]
                                    writer.writerow([name,source+1,output,rate,q,int(match),round(hz),
                                                     abs(ref[i,j]),abs(spec[i,j]),db(ratio),np.angle(ratio,deg=True),
                                                     db(check[i,j]/spec[i,j])])


def transient(label):
    moving = label == 'moving'
    name = 'linked' if moving else label
    cv = voltages(name)
    peak = {'noon':.1,'cascade':2.,'linked':1.,'external':2.,'fold':5.}[name]
    with tempfile.TemporaryDirectory(dir=AUDIT) as folder:
        path = Path(folder)
        (path/'spice').symlink_to(ROOT/'spice')
        deck = circuit(path,name,cv,[f'sin(0 {peak} 500)', 'sin(0 1.5 1500)'],True,moving)
        def measure(step):
            data = spice(path,deck,f'tran 1u 20m 0 {step}u\nlinearize v(a) v(b) v(main)\nwrdata measure.dat v(a) v(b) v(main)')
            np.testing.assert_allclose(data[0,-1],.02)
            return data[1:,-10001:-1].T
        a,b = measure(1.),measure(.5)
    def metrics(y):
        # Coherent 10 ms window, AC RMS through 20 kHz and fundamental.
        bins = abs(np.fft.rfft(y,axis=0))*np.sqrt(2)/len(y)
        return np.linalg.norm(bins[1:201],axis=0),bins[5],y.mean(axis=0),bins[1:201]
    ref,carrier,bias,spectrum = metrics(b)
    delta = db(metrics(a)[0]/ref)
    rows=[]
    for rate in RATES:
        t=np.arange(rate//10)/rate
        f=ports(name,len(t))
        f[:,0]=peak*np.sin(2*np.pi*500*t)
        if moving:
            for port, _, depth, hz in MOVING:
                f[:,port] += depth*np.sin(2*np.pi*hz*t)
        if name=='external':
            f[:,1]=1.5*np.sin(2*np.pi*1500*t)
        for quality in QUALITIES:
            y=render(PATCHES[name],f,rate,quality)
            rms,tone,dc,bins=metrics(y[-rate//100:])
            for i,out in enumerate(('out1','out2','main')):
                rows.append([label,peak,rate,quality,out,delta[i],ref[i],rms[i],db(rms[i]/ref[i]),
                             db(tone[i]/carrier[i]) if carrier[i]>.001 else '',dc[i]-bias[i],
                             np.linalg.norm(bins[:,i]-spectrum[:,i])/ref[i]])
    if abs(delta).max() > .01:
        raise ValueError(f'{label} timestep sensitivity {delta}')
    return rows


def notch(path):
    # A high-gain fold patch can put a notch in the normal feed to channel 2.
    # Sweep the raw / filtered blend separately from the main gain statistics.
    name = 'fold'
    rows = []
    for route in (.48, .49, .5, .51, .52, .55, .59):
        params = PATCHES[name].copy()
        params[14] = route
        deck = circuit(path, name, voltages(name), ['dc 0 ac 1','dc 0 ac 0'], True, params=params)
        freq, re, im = spice(path, deck, 'ac lin 801 6000 10000\nwrdata measure.dat v(b)')
        ref = abs(re+1j*im)
        for rate in RATES:
            f = ports(name, rate//5)
            f[0,0] = .00001
            y = render(params, f, rate, 'high')[:,1]
            spec = abs(np.fft.rfft(y))[1200:2001]/.00001
            worst = np.argmax(abs(db(spec/ref)))
            rows.append([route, rate, freq[ref.argmin()], min(ref), freq[spec.argmin()],
                         min(spec), freq[worst], ref[worst], spec[worst], db(spec[worst]/ref[worst])])
    with (AUDIT/'routing.csv').open('w',newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('route,rate,ref_min_hz,ref_min_gain,rack_min_hz,rack_min_gain,worst_hz,ref_gain,rack_gain,error_db'.split(','))
        writer.writerows(rows)


def depth_test(amp):
    params = PATCHES['fold'].copy()
    params[14] = .5
    with tempfile.TemporaryDirectory(dir=AUDIT) as folder:
        path = Path(folder)
        (path/'spice').symlink_to(ROOT/'spice')
        deck = circuit(path, 'fold', voltages('fold'), [f'sin(0 {amp} 8200)','dc 0'], True, params=params)
        def measure(step):
            t,y = spice(path,deck,f'tran 1u 20m 0 {step}u\nlinearize v(b)\nwrdata measure.dat v(b)')
            np.testing.assert_allclose(t[-1],.02)
            return y[-10001:-1]
        a,b = measure(.5),measure(.25)
    def levels(y):
        bins = abs(np.fft.rfft(y))*np.sqrt(2)/len(y)
        return np.array([np.linalg.norm(bins[1:201]),bins[82]])
    r = levels(b)
    delta = db(levels(a)/r)
    if abs(delta).max() > .01:
        raise ValueError(f'8.2 kHz at {amp} V timestep sensitivity {delta}')
    rows = []
    for rate in (48000,96000):
        f = ports('fold',rate//10)
        f[:,0] = amp*np.sin(2*np.pi*8200*np.arange(len(f))/rate)
        actual = levels(render(params,f,rate,'high')[-rate//100:,1])
        rows.append([amp,rate,*delta,*r,*actual,*db(actual/r)])
    return rows


def depth_sweep():
    with ProcessPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(depth_test,[.001,.1,1.,5.]))
    with (AUDIT/'depth.csv').open('w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n')
        writer.writerow('peak,rate,step_rms_db,step_tone_db,spice_rms,spice_tone,rack_rms,rack_tone,rms_db,tone_db'.split(','))
        for batch in batches:
            writer.writerows(batch)



def holdout_params():
    # Chosen after fixing the routing coefficients. Test independent, unequal
    # controls across both sides of the raw-to-series transition.
    rng = np.random.default_rng(8132)
    for _ in range(24):
        yield [*rng.uniform(.4, .86, 2), *rng.uniform(.2, .72, 2),
               *rng.uniform(.27, .62, 2), *rng.random(4), *rng.uniform(-.6, .6, 4),
               rng.uniform(.45, 1.), rng.uniform(-.45, .45), 0]


def impulse(params, name, rate, quality, source=0, tenths=3, peak=1e-5):
    # Patch 20 still rings at 100 ms. Keep the same 100 Hz grid.
    frame = ports(name, rate*tenths//10)
    frame[0,source] = peak
    y = render(params, frame, rate, quality)
    return np.fft.rfft(y,axis=0).T[:,10*tenths:1001*tenths:10*tenths]/peak


def holdout(path):
    errors = {q: [] for q in QUALITIES}
    with (AUDIT/'holdout.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['patch', 'rate', 'quality', 'output', 'hz', 'reference', 'rack', 'error_db'])
        for index, params in enumerate(holdout_params()):
            deck = circuit(path, 'cascade', voltages('cascade'), ['dc 0 ac 1', 'dc 0 ac 0'],
                           True, params=params)
            ac = spice(path, deck, 'ac lin 100 100 10000\nwrdata measure.dat v(b) v(main)')
            ref = ac[1::2]+1j*ac[2::2]
            for rate in (48000, 96000):
                for quality in QUALITIES:
                    spec = impulse(params, 'cascade', rate, quality)[1:]
                    for i, output in enumerate(('out2', 'main')):
                        for j, hz in enumerate(ac[0]):
                            if abs(ref[i, j]) <= .01:
                                continue
                            err = db(spec[i, j]/ref[i, j])
                            errors[quality].append(abs(err))
                            writer.writerow([index, rate, quality, output, round(hz),
                                             abs(ref[i, j]), abs(spec[i, j]), err])
    for q, err in errors.items():
        print(q, 'holdout gains within 0.25 dB', sum(e <= .25 for e in err), '/', len(err),
              'median, 95th percentile and max (dB)', np.round(np.percentile(err, [50, 95, 100]), 3))


if __name__ == '__main__':
    build()
    with tempfile.TemporaryDirectory(dir=AUDIT) as folder:
        path = Path(folder)
        (path/'spice').symlink_to(ROOT/'spice')
        with (AUDIT/'gains.csv').open('w',newline='') as f:
            writer = csv.writer(f,lineterminator="\n")
            writer.writerow('patch,input,output,rate,quality,matched,hz,reference,rack,error_db,phase_deg,amplitude_check_db'.split(','))
            gains(path,writer)
        notch(path)
        holdout(path)
    with ProcessPoolExecutor(max_workers=4) as pool:
        batches = list(pool.map(transient,[*PATCHES,'moving']))
    with (AUDIT/'transient.csv').open('w',newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('patch,peak,rate,quality,output,step_db,reference,rack,error_db,fundamental_db,bias_v,spectral_error_ratio'.split(','))
        for batch in batches:
            writer.writerows(batch)
    depth_sweep()
    print('Wrote Rack comparisons to', AUDIT)
