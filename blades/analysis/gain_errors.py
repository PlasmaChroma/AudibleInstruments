"""Split High holdout misses into channel, normal and MAIN contributions."""
import csv
import tempfile
from pathlib import Path

import numpy as np

import rack_audit as audit
from validate import ROOT, WORK, db, spice


def responses(path, params, name, source):
    inputs = ['dc 0 ac 0']*2
    inputs[source] = 'dc 0 ac 1'
    deck = audit.circuit(path, name, audit.CV, inputs, True, params=params)
    data = spice(path, deck, 'ac lin 100 100 10000\nwrdata measure.dat v(a) v(b) v(main)')
    yield data[1::2]+1j*data[2::2]
    for rate in (48000,96000):
        yield audit.impulse(params,name,rate,'high',source)


def compare(path, writer):
    for patch, p in enumerate(audit.holdout_params()):
        ref, *rack = responses(path,p,'cascade',0)
        ext, *direct = responses(path,p,'external',1)
        # With IN 2 patched the transfer from OUT 2 to MAIN gives its
        # complex weight. Subtract it to recover the other contribution.
        b = ext[2]/ext[1]*ref[1]
        a = ref[2]-b
        cancellation = db((abs(a)+abs(b))/abs(ref[2]))
        for rate, y, z in zip((48000,96000),rack,direct):
            error = db(y/ref)
            original = db(audit.impulse(p,'cascade',rate,'high',tenths=1)/ref)
            longer = db(audit.impulse(p,'cascade',rate,'high',tenths=6)/y)
            smaller = db(audit.impulse(p,'cascade',rate,'high',peak=1e-6)/y)
            assert np.max(abs(longer[1:])) < .00001 and np.max(abs(smaller[1:])) < .001
            direct_error = db(z[1]/ext[1])
            normal_error = error[1]-direct_error
            rb = z[2]/z[1]*y[1]
            ra = y[2]-rb
            for index, out in enumerate(('out2','main'),1):
                misses = (abs(error[index]) > .25) | (abs(original[index]) > .25)
                for j in np.flatnonzero(misses & (abs(ref[index]) > .01)):
                    writer.writerow([patch,rate,out,100*(j+1),abs(ref[index,j]),error[index,j],
                                     error[0,j],normal_error[j],direct_error[j],error[1,j],
                                     cancellation[j],np.angle((rb[j]/ra[j])/(b[j]/a[j]),deg=True),
                                     longer[index,j],smaller[index,j],original[index,j]])


if __name__ == '__main__':
    audit.build()
    with tempfile.TemporaryDirectory(dir=WORK) as tmp, (WORK/'gain-errors.csv').open('w') as f:
        path = Path(tmp)
        (path/'spice').symlink_to(ROOT/'spice')
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow('patch,rate,output,hz,ref,error_db,out1_db,normal_db,direct2_db,out2_db,main_cancellation_db,relative_phase_deg,longer_db,smaller_db,original_db'.split(','))
        compare(path,writer)
