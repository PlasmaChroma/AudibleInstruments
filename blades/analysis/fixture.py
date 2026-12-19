"""Test the V2164 in the manufacturer's fixture and independent bench."""
from pathlib import Path
import tempfile

import numpy as np

from board import ROOT, WORK, configure, onset, prepare, run, save


def fixture(model='core', cv=0, cf=10, mode=1e12, rail=15, temp=25,
            resistance=30000, comp=500, gbw=9e6, margin=1.5, params='', source='dc 0 ac 1'):
    cells = {'core': 'mode vp vn ssmcore', 'ideal': 'v2164 mincv=-.9',
             'trial': 'vca_trial'}
    return f"""
.temp {temp}
.options method=gear
.include spice/models/ssm-core.lib
.include spice/models/vca-trial.lib
.include spice/testbenches/converter.lib
Vpos vp 0 {rail}
Vneg vn 0 -{rail}
Cpos vp 0 .1u
Cneg vn 0 .1u
Rmode vp mode {mode}
Vctrl ctrl 0 {cv}
Vin raw 0 {source}
Rin raw input {resistance}
Rcomp input bypass {comp}
Ccomp bypass 0 560p
Xcell input sum ctrl {cells[model]} {params}
Rf sum out {resistance}
Cf sum out {cf}p
Xop 0 sum out vp vn converter gbw={gbw} margin={margin}
"""


def ac(path, **kwargs):
    f, a, b = run(path, fixture(**kwargs), 'ac dec 100 100 10Meg\nwrdata measure.dat v(out)')
    z = a+1j*b
    mag = abs(z)
    corners = np.flatnonzero(mag < mag[0]/np.sqrt(2))
    if not len(corners):
        raise ValueError('Missing corner')
    if len(corners) != len(f)-corners[0]:
        raise ValueError('Ambiguous -3 dB crossing')
    i = corners[0]
    corner = np.interp(mag[0]/np.sqrt(2), mag[i-1:i+1][::-1], f[i-1:i+1][::-1])
    phase = np.interp(20000, f, np.unwrap(np.angle(-z)))
    return (20*np.log10(mag[0]), corner, np.degrees(phase),
            20*np.log10(max(mag)/mag[0]))


def sine(path, vpp, freq=1000, step=.2, **kwargs):
    circuit = fixture(source=f'sin(0 {vpp/2} {freq})', **kwargs)
    stop = 4/freq
    t, out = run(path, circuit, f'tran {1/(freq*1000)} {stop} 0 {step}u\n'
                 'linearize v(out)\nwrdata measure.dat v(out)')
    np.testing.assert_allclose(t[-1], stop, atol=1e-9)
    y = out[-1001:-1]
    bins = abs(np.fft.rfft(y))*2/len(y)
    return 2*bins[1], np.ptp(y), 100*np.linalg.norm(bins[2:4])/bins[1], np.mean(y), 100*np.linalg.norm(bins[2:21])/bins[1]


# Divider fraction = thermal voltage * ln(10) / 0.66 at 25 C.
# At 1 pF, beta adjusts the AB nominal distortion and gm sets bandwidth.
FIT = 'ratio=.08965 beta=407 gm=.05'


def filter_deck(path, params=FIT):
    deck = configure(path, False, 0)
    deck += f"""
.include spice/models/ssm-core.lib
Vcc supply 0 12
Vee negative 0 -12
.global supply negative
.options reltol=1e-6 vntol=1n abstol=1p itl1=500
.nodeset v(xf.bandin)=0 v(xf.lowin)=0 v(xf.return)=0 v(xf.bandout)=0 v(xf.lowout)=0
.subckt boardcell input out ctrl
Rbias supply mode 680k
Xcore input out ctrl mode supply negative ssmcore {params}
.ends boardcell
"""
    for letter in 'ABD':
        line, = [s for s in deck.splitlines() if s.startswith('XIC16'+letter+' ')]
        deck = deck.replace(line, line.replace('v2164', 'boardcell'))
    return deck


def filter_cases(path, params=FIT):
    deck = filter_deck(path, params)
    for hz in (100, 440, 1000, 4000, 10000, 18000):
        yield [hz, *onset(path, deck, hz, (.035, .08))]


def ringing(path, threshold):
    # Independently check AC onset using a weak pulse in the IC16 deck.
    from validate import core
    deck = filter_deck(path)
    for dv in (-.003, .003):
        circuit = deck + f"""
.options method=gear
Vf freq 0 {core.voltage(18000*2*np.pi*core.RC)}
Vr res 0 {threshold+dv}
Vin input 0 pulse(0 1m 5u 10n 10n 3u 10)
Xf input freq res hp bp lp filter1
.nodeset v(hp)=0 v(bp)=0 v(lp)=0
"""
        rates = []
        for step in (.2, .1):
            t, y = run(path, circuit, f'tran .1u 2m 0 {step}u\nlinearize v(bp)\nwrdata measure.dat v(bp)')
            np.testing.assert_allclose(t[-1], .002, atol=1e-7)
            peaks = np.flatnonzero((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:]))+1
            peaks = peaks[t[peaks] > .00025]
            if not 24 <= len(peaks) <= 30:
                raise ValueError('Unexpected ringing period')
            rates.append(np.polyfit(t[peaks], np.log(y[peaks]-y[0]), 1)[0])
        np.testing.assert_allclose(*rates, rtol=.03)
        if not rates[1]*dv > 0:
            raise ValueError('Ringing disagrees with AC crossing')
        yield [threshold+dv, *rates]


def transfer_rows(path):
    for label, model, params in [('instant', 'ideal', ''), ('trial', 'trial', ''),
                                 ('figure23', 'core', ''), ('adjusted', 'core', FIT)]:
        for cv in (-.66, 0., .66):
            for cf in (2.5, 10, 100):
                values = ac(path, model=model, params=params, cv=cv, cf=cf)
                if label == 'adjusted' and cf == 10:
                    np.testing.assert_allclose(values[0], -cv/.033, atol=.1)
                    if not cv:
                        np.testing.assert_allclose(values[1], 500000, rtol=.01)
                yield [label, cv, cf, *values]


def checked_sine(path, *args, **kwargs):
    fine = sine(path, *args, step=.2, **kwargs)
    coarse = sine(path, *args, step=.4, **kwargs)
    np.testing.assert_allclose(coarse, fine, rtol=.005, atol=.0001)
    return fine


def distortion_rows(path):
    # Equal 30k resistors. Note 1 changes the stimulus for non-unity gain.
    for label, mode, targets in [('AB', 1e12, (.3, .16, .3)), ('A', 7500, (.15, .02, .15))]:
        for cv, target in zip((-.66, 0., .66), targets):
            dbu = cv/.066
            vpp = 2*np.sqrt(2)*.775*10**(dbu/20)
            values = checked_sine(path, vpp, cf=100, cv=cv, mode=mode, params=FIT)
            if label == 'AB' and not cv:
                np.testing.assert_allclose(values[2], target, atol=.002)
            yield [label, cv, dbu, target, *values]
    # Separate headroom test. Datasheet criterion includes noise.
    for dbu in (18, 20, 22, 23):
        values = checked_sine(path, 2*np.sqrt(2)*.775*10**(dbu/20), cf=100, params=FIT)
        yield ['headroom', 0., dbu, '', *values]


def scope_rows(path):
    data = np.loadtxt(ROOT/'reference/scope.csv', skiprows=1, delimiter=',')
    for vpp, cv, span, _, _, gain, _ in data:
        # 3 MHz converter proxy. The actual fixture uses a TL072.
        kw = dict(cv=cv, rail=12, cf=100, resistance=33000, comp=560,
                  gbw=3e6, mode=6800, params=FIT)
        small = ac(path, **kw)[0]
        values = checked_sine(path, vpp, freq=2000, **kw)
        yield [vpp, cv, gain, small, span, values[1], values[3]]


def ambiguity(path):
    # Repeat the bandwidth fit at three assumed collector capacitances.
    # Hold the divider and beta fixed so only gm can compensate.
    for cap in (.2, 1., 5.):
        low, high = .02, .1
        for _ in range(12):
            gm = (low + high)/2
            params = f'ratio=.08965 beta=407 gm={gm} cap={cap}p'
            gain, corner, lag, _ = ac(path, params=params)
            if corner > 500000:
                high = gm
            else:
                low = gm
        np.testing.assert_allclose(corner, 500000, rtol=.0002)
        thd = checked_sine(path, 2*np.sqrt(2)*.775, cf=100, params=params)[2]
        np.testing.assert_allclose(thd, .16, atol=.002)
        for hz, crossing, onset_v in filter_cases(path, params):
            yield [cap, gm, gain, corner, lag, thd, hz, crossing, onset_v]


def swing(path):
    # Quantify how much apparent headroom is set by the I/V stage.
    for margin in (2., 1.5, 1.1, .1):
        for model in ('ideal', 'core', 'trial'):
            params = FIT if model == 'core' else ''
            values = checked_sine(path, 2*np.sqrt(2)*.775*10**1.1, cf=100, model=model,
                                  margin=margin, params=params)
            yield [15-margin, model, *values]


def thermal(path):
    for temp in (10, 25, 45):
        for cv in (-.66, .66):
            gain = ac(path, params=FIT, temp=temp, cv=cv)[0]
            yield [temp, cv, gain, -cv/.033*298.15/(temp+273.15)]


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        path = Path(tmp)
        prepare(path, False)
        save('fixture-ac', 'model,cv_V,cf_pF,gain_dB,corner_Hz,phase_deg_20kHz,peaking_dB',
             list(transfer_rows(path)))
        save('fixture-thd', 'mode,cv_V,input_dBu,target_percent,fundamental_Vpp,span_Vpp,thd23_percent,mean_V,thd2_20_percent',
             list(distortion_rows(path)))
        save('fixture-scope', 'input_Vpp,cv_V,observed_dB,small_signal_dB,observed_span_V,model_span_V,offset_V',
             list(scope_rows(path)))
        filters = list(filter_cases(path))
        save('fixture-filter', 'nominal_Hz,crossing_Hz,onset_V', filters)
        save('fixture-ring', 'res_V,coarse_per_s,fine_per_s', list(ringing(path, filters[-1][-1])))

        save('fixture-ambiguity', 'cap_pF,gm_S,gain_dB,corner_Hz,phase_deg,thd23_percent,nominal_Hz,crossing_Hz,onset_V',
             list(ambiguity(path)))
        save('fixture-swing', 'swing_Vpk,model,fundamental_Vpp,span_Vpp,thd23_percent,mean_V,thd2_20_percent',
             list(swing(path)))
        save('fixture-thermal', 'temp_C,cv_V,gain_dB,ideal_PTAT_slope_gain_dB', list(thermal(path)))
