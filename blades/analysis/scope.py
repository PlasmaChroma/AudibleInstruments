"""Digitize Ryood's 640x406 V2164 scope plots. See spice/README.md."""

import numpy as np
from PIL import Image

from board import WORK, save


def fit(path, limit):
    # C2 is cyan. Exclude the trace markers at both plot edges.
    rgb = np.asarray(Image.open(path).convert('RGB'))
    if rgb.shape != (406, 640, 3):
        raise ValueError('Expected the w640-h406 version')
    r, g, b = rgb[81:388, 76:470].transpose(2, 0, 1)
    y, x = np.nonzero((r < 70) & (g > 100) & (b > 140))
    cols = np.unique(x)
    if len(cols) < 385:
        raise ValueError('Incomplete trace')
    # 5 V per 31.1 pixels vertically. Four 2 kHz cycles across 424 pixels.
    v = np.array([172 - 81 - np.median(y[x == c]) for c in cols])*5/31.1
    phase = 2*np.pi*cols/106
    matrix = np.column_stack([np.cos(phase), np.sin(phase), np.ones_like(phase)])
    keep = abs(v) < limit
    a, b, offset = np.linalg.lstsq(matrix[keep], v[keep], rcond=None)[0]
    error = matrix[keep] @ [a, b, offset] - v[keep]
    return 2*np.hypot(a,b), np.ptp(v), np.sqrt(np.mean(error**2))


def traces():
    for i, (vpp, cv) in enumerate([(1,-.8), (1,-.9), (2,-.6), (2,-.7)]):
        path = WORK/'vendor/scope'/f'vscope{i}.png'
        sine, span, residual = fit(path, 9)
        np.testing.assert_allclose(sine, fit(path, 7)[0], rtol=.02)
        gain = 20*np.log10(sine/vpp)
        yield [vpp, cv, span, sine, residual, gain, -cv/.033]


if __name__ == '__main__':
    save('scope', 'input_Vpp,cv_V,visible_Vpp,fit_Vpp,rms_residual_V,fit_dB,law_dB', list(traces()))
