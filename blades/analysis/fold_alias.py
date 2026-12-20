"""Test wavefolder integration in isolated engine builds. No plugin edits."""
import csv
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from validate import ROOT, WORK, db


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Engine changed: '+old)
    return text.replace(old,new)


def baseline():
    # Reproduce the interval-average baseline even after production changes.
    return subprocess.check_output(['git','show','9e82e3b:src/Blades/engine.hpp'],
                                   cwd=ROOT,text=True)


def triangle(engine):
    engine = replace(engine,'struct CurveData {','''struct CurveData {
    double clip2[last+1] = {}, fold2[last+1] = {};''')
    engine = replace(engine,'junction[i] = charge(b.clip);','''junction[i] = charge(b.clip);
            double h = b.input-a.input;
            clip2[i] = clip2[i-1]+h*(clip[i-1]+h*(2*a.clip+b.clip)/6.);
            fold2[i] = fold2[i-1]+h*(fold[i-1]+h*(2*a.fold+b.fold)/6.);''')
    # Integral of each linear table interval is quadratic. Integrate once
    # more to get the two complementary linear weights on that interval.
    engine = replace(engine,'struct Drive {','''struct Drive {
    double second = 0., carry = 0.;''')
    engine = replace(engine,'bool integral) const {','bool integral, double* twice = nullptr) const {')
    engine = replace(engine,'if (integral)', '''if (twice) {
            double base = clipWeight*areas.clip[i]+foldWeight*areas.fold[i];
            double first = base + .5*dx*(start+y);
            double extra = std::abs(x)-mag;
            double value = clipWeight*areas.clip2[i]+foldWeight*areas.fold2[i]
                + dx*(base+dx*(2*start+y)/6.) + extra*(first+.5*extra*y);
            *twice = x < 0. ? -value : value;
        }
        if (integral)''')
    engine = replace(engine,'area = shape(previous, true);','area = shape(previous, true, &second);')
    start = engine.index('double prior = area;')
    end = engine.index('\n\t}',start)
    engine = engine[:start]+'''double prior = area, twice = second, d = x-old;
        area = shape(x,true,&second);
        double left, right;
        if (std::abs(d) < 1e-4*(1.+std::abs(old))) {
            left = .5*shape(old+d/3.,false);
            right = .5*shape(x-d/3.,false);
        } else {
            double inv = 1./d;
            double mid = (second-twice)*inv;
            left = (mid-prior)*inv;
            right = (area-mid)*inv;
        }
        double result = carry + left;
        carry = right;
        return result;''' + engine[end:]
    # The linearized kernel changes from [1,1]/2 to [1,4,1]/6.
    engine = replace(engine,'std::sqrt(variance)', 'std::sqrt(std::max(.25,variance-1./12.))')
    engine = replace(engine,'.25 - variance','1./3. - variance')
    return replace(engine,'1. / driveAlpha - .5 - driveLead','1. / driveAlpha - driveLead')


def lead(engine):
    # A negative allpass delay is unstable. For a small shortfall use
    # first-order extrapolation of the existing normal tap only.
    engine = replace(engine,'double tapAllpass = 0.', 'double advance = 0., tapAllpass = 0.')
    engine = replace(engine,'double samples = std::max(0., rate * 7.90e-6 - driveDelay);',
                     """double samples = std::max(0., rate * 7.90e-6 - driveDelay);
        advance = std::max(0., driveDelay - rate * 7.90e-6);""")
    return replace(engine,'(1. - series)*inverterLag*(previousTap - tap)',
                   '(inverterLag - series*(inverterLag + advance))*(previousTap - tap)')


def build(path, name, timing=False):
    src = ROOT.parent/'src/Blades'
    engine = (src/'engine.hpp').read_text() if name == 'production' else baseline()
    if name == 'lead':
        engine = lead(triangle(engine))
    elif name == 'triangle':
        engine = triangle(engine)
    elif name == 'point':
        engine = replace(engine,'drive.average(x)','drive.process(x)')
    engine = replace(engine,'struct Engine {','static double* capture = nullptr;\nstruct Engine {')
    if not timing:
        engine = replace(engine,'return filters[i].process(driven[i] + driveLead * delta);',
                         '''if (i == 0 && capture) *capture++ = driven[i] + driveLead * delta;
        return filters[i].process(driven[i] + driveLead * delta);''')
    (path/'engine.hpp').write_text(engine)
    subprocess.run(['g++','-O3','-std=c++11','-march=nehalem',*(['-funsafe-math-optimizations'] if timing else []),
                    '-I'+str(path),'-I'+str(src),
                    ROOT/'tests/fold_alias.cpp','-o',path/name],check=True)


def measure(exe,rate,mode,amp,hz,fold=1,route=0,cutoff=18000):
    raw = subprocess.check_output([exe,*map(str,(rate,mode,amp,hz,fold,route,0,cutoff))])
    data = np.frombuffer(raw,dtype=float)
    assert np.isfinite(data).all() and abs(data).max() < 100
    for y in (data[:rate//10],data[rate//10:]):
        bins = np.fft.rfft(y)[1:2001]*np.sqrt(2)/len(y)
        mask = np.arange(1,2001) % (hz//10) == 0
        h = abs(bins[mask])
        yield db(np.linalg.norm(bins[~mask])/np.linalg.norm(h)),h


def rack_test(path,name):
    import rack_audit as audit
    src = ROOT.parent/'src'
    engine = (src/'Blades/engine.hpp').read_text() if name == 'production' else baseline()
    if name == 'lead':
        engine = lead(triangle(engine))
    elif name == 'triangle':
        engine = triangle(engine)
    (path/'engine.hpp').write_text(engine)
    module = (src/'Blades.cpp').read_text().split('struct BladesWidget')[0]
    module = replace(module,'"Blades/engine.hpp"','"engine.hpp"')
    probe = (ROOT/'tests/rack_probe.cpp').read_text()
    probe = replace(probe,'#include "../../src/plugin.hpp"',module)
    probe = replace(probe,'modelBlades->createModule()','new Blades')
    (path/'module.cpp').write_text(probe)
    sdk = audit.SDK
    subprocess.run(['g++','-O3','-std=c++11','-march=nehalem','-funsafe-math-optimizations',
                    '-I'+str(src),'-I'+str(src/'Blades'),'-I'+str(sdk/'include'),'-I'+str(sdk/'dep/include'),
                    path/'module.cpp','-L'+str(sdk),'-lRack','-o',path/'rack-probe'],check=True)
    audit.AUDIT = path
    audit.QUALITIES = ('high',)
    audit.holdout(path)
    with (path/'gains.csv').open('w') as f:
        audit.gains(path,csv.writer(f))
    with (path/'gains.csv').open() as f:
        errors = [abs(float(r[9])) for r in csv.reader(f) if r[5]=='1']
    with (path/'holdout.csv').open() as f:
        holdout = [abs(float(r['error_db'])) for r in csv.DictReader(f)]
    assert len(errors)==8000 and len(holdout)==9600
    print(name,len(errors),sum(e<=.25 for e in errors),max(errors))
    audit.notch(path)
    with (path/'routing.csv').open() as f:
        for r in csv.DictReader(f):
            if float(r['route'])==.5 and int(r['rate']) in (48000,96000):
                print(r)
    return [name,sum(e<=.25 for e in errors),max(errors),sum(e<=.25 for e in holdout),
            max(holdout),*[r[-1] for r in depth(name)]]


def depth(name):
    import rack_audit as audit
    p=audit.PATCHES['fold'].copy()
    p[14]=.5
    with (ROOT/'reference/board-depth.csv').open() as f:
        for row in csv.DictReader(f):
            rate=int(row['rate'])
            peak=float(row['peak'])
            frame=audit.ports('fold',rate//10)
            frame[:,0]=peak*np.sin(2*np.pi*8200*np.arange(len(frame))/rate)
            y=audit.render(p,frame,rate,'high')[-rate//100:,1]
            tone=abs(np.fft.rfft(y)[82])*np.sqrt(2)/len(y)
            yield [name,rate,peak,db(tone/float(row['spice_tone']))]


def spectra(path):
    names = ('stock','point','triangle','lead')
    for name in names:
        build(path,name)
    with (WORK/'fold-alias.csv').open('w') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('host,quality,peak_V,hz,fold,variant,drive_dB,main_dB,harmonic_error_dB,fundamental_error_dB'.split(','))
        for amp in (.1,.5,1,2,5):
            for hz,fold in [(970,1),(3070,1),(5090,1),(7970,1),(3070,.5)]:
                (_,ref),_ = measure(path/'stock',3072000,3,amp,hz,fold)
                for rate,mode in [(44100,0),(48000,0),(88200,0),(96000,0),(48000,1),(48000,2)]:
                    for name in names:
                        if mode and name=='lead':
                            continue
                        (main,h),(drive,_) = measure(path/name,rate,mode,amp,hz,fold)
                        error = db(np.linalg.norm(h-ref)/np.linalg.norm(ref))
                        writer.writerow([rate,('high','balanced','economy')[mode],amp,hz,fold,name,
                                         drive,main,error,db(h[0]/ref[0])])
                f.flush()


def benchmark(path):
    names = ('stock','triangle','lead')
    for name in names:
        build(path,name,True)
    cpu = min(os.sched_getaffinity(0))
    with (WORK/'fold-timing.csv').open('w') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('cpu,rate,cutoff,peak_V,fold,batch,variant,median_ns'.split(','))
        for rate in (48000,96000):
            for cutoff,amp,fold in [(18000,1,1),(18000,5,1),(379,1,.5)]:
                for i in range(6):
                    for name in (names if i%2==0 else names[::-1]):
                        raw = subprocess.check_output(['taskset','-c',str(cpu),path/name,
                            *map(str,(rate,0,amp,3070,fold,0,11,cutoff))])
                        writer.writerow([cpu,rate,cutoff,amp,fold,i,name,np.median(np.fromstring(raw,sep=' '))])


if __name__ == '__main__':
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as folder:
        path = Path(folder)
        spectra(path)
        benchmark(path)
        (path/'spice').symlink_to(ROOT/'spice')
        with (WORK/'fold-routing.csv').open('w') as f:
            writer = csv.writer(f,lineterminator='\n')
            writer.writerow(['variant','matched_pass','matched_max_dB','holdout_pass','holdout_max_dB',
                             *[f'tone_{v}V_{r}_dB' for v in (.001,.1,1,5) for r in (48000,96000)]])
            for name in ('stock','triangle','lead'):
                writer.writerow(rack_test(path,name))
