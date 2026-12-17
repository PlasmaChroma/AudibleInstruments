"""Draw the checked-in DC sweeps without additional plotting dependencies."""
from pathlib import Path
import numpy as np

folder = Path(__file__).resolve().parents[1] / 'reference'
svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 420" width="960" height="420">',
       '<rect width="960" height="420" fill="#fafafa"/>',
       '<g font-family="sans-serif" font-size="14" fill="#253347">',
       '<text x="30" y="34" font-size="20" font-weight="bold">Blades • Drive 1 at maximum gain</text>']
for index, (key, color) in enumerate([('clip', '#156aa0'), ('blend', '#af5900'), ('fold', '#008169')]):
    svg.append(f'<text x="{560+index*130}" y="34" fill="{color}">● {key.title()}</text>')
    data = np.loadtxt(folder / (key+'.csv'), delimiter=',', skiprows=1)
    for x, limit in [(265, 5), (725, .5)]:
        if index == 0:
            for tick in range(-2, 3):
                xx, yy = x+tick*100, 216-tick*72
                shade = '#84919c' if tick == 0 else '#dde3e9'
                svg.extend([f'<path d="M{xx} 72v288 M{x-200} {yy}h400" stroke="{shade}"/>',
                            f'<text x="{xx}" y="382" text-anchor="middle">{tick*limit/2:g}</text>',
                            f'<text x="{x-210}" y="{yy+5}" text-anchor="end">{tick*3}</text>'])
            svg.append(f'<text x="{x}" y="405" text-anchor="middle">J10 input (V)</text>')
        points = ' '.join(f'{x+a*200/limit:.2f},{216-b*24:.2f}'
                          for a,b in data[:, [0,-1]] if abs(a)<=limit)
        svg.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.3"/>')
svg.append('<text transform="translate(19 216) rotate(-90)" text-anchor="middle">IN_1 output (V)</text></g></svg>')
(folder / 'drive.svg').write_text('\n'.join(svg))
