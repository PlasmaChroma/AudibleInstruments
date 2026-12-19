"""Read just the package, element and signal records in the pinned EAGLE 5 board."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from struct import unpack_from

ROOT = Path(__file__).resolve().parents[1]


def read_board():
    name = 'hardware_design/pcb/blades_v40.brd'
    data = (ROOT/name).read_bytes()
    if f'{sha256(data).hexdigest()}  {name}' not in (ROOT/'reference/sources.sha256').read_text():
        raise ValueError('Unexpected PCB revision')
    records = [data[i:i+24] for i in range(0, 24*unpack_from('<I', data, 4)[0], 24)]
    libraries, parts, values, pins = [], [None], {}, {}
    nets = defaultdict(list)

    def field(raw):
        return raw.split(b'\0')[0].decode('latin1')

    for i, r in enumerate(records):
        if r[0] == 0x19:
            libraries.append([])
        elif r[0] == 0x1e:
            size = unpack_from('<H', r, 2)[0]
            libraries[-1].append([field(p[19:]) for p in records[i+1:i+1+size]
                                  if p[0] in (0x2a, 0x2b)])
        elif r[0] == 0x2f:
            lib, package = unpack_from('<HH', records[i-1], 12)
            part = field(r[2:10])
            parts.append((part, libraries[lib-1][package-1]))
            values[part] = field(r[10:])
        elif r[0] == 0x1c:
            # Some names are string references. Use record numbers for identity.
            net = i
        elif r[0] == 0x3e:
            index, pad = unpack_from('<HH', r, 4)
            part, pads = parts[index]
            pin = part+'.'+pads[pad-1]
            assert pin not in pins
            pins[pin] = net
            nets[net].append(pin)
    assert (len(nets), len(pins)) == (225, 1078)
    return values, pins, nets


# Schematic functional pairs, including the unpopulated options and LED load.
PAIRS = {
    'R': """182:190 22:19 17:18 11:13 21:20 32:35 40:39 27:26 41:38 33:34
        36:37 24:25 61:55 66:64 58:56 50:60 65:67 51:59 89:91 80:81 88:90
        10:4 3:9 5:6 30:31 199:200 7:8 1:2
        114:121 110:113 122:123 115:117 132:126 136:133 142:141 138:137
        131:129 134:135 125:124 84:85 118:119 111:112 116:120 104:106
        98:99 96:97 173:174 153:154 102:103 105:107 94:95 100:101 92:93 108:109
        127:130 143:144 151:152 146:145 176:175 160:159 170:169 191:193
        86:87 156:158 161:162 147:149 196:195 177:181 183:189 166:163 165:172
        14:15 155:157 178:180 185:187 167:171 164:168 148:150 184:188""",
    'C': """22:20 10:9 21:18 12:13 6:5 79:80 77:74 62:65 81:78 75:76 63:64
        72:73 86:87 56:57 61:60 49:48 50:51 82:83 100:101 90:89 91:88""",
    'D': """1:2 5:6 4:3 14:16 15:12 11:18 17:13 21:22 24:23 41:42 44:43
        40:39 38:37 27:28 25:26 45:46 48:47 32:31 34:36 29:30 35:33
        49:52 50:51 55:56 59:60 57:58 53:54""",
    'IC': '2:1 4:5 6:7 14:15 16:17 12:13 18:21 19:20',
    'J': '10:16 3:9 4:8 11:15 5:7 1:2 12:14',
    'LED': '1:2',
}


def audit():
    values, pins, nets = read_board()
    for value, refs in {
        '10kB': 'R86 R87', '44.2k': 'R156 R158', '88.7k': 'R54',
        '30.0k': 'R147 R149 R62 R76 R77', '100.0k': 'R161 R162',
        '2k': 'R195 R196 R198 R139', '62.0k': 'R197 R72 R140 R79',
        '1.0k': 'R194', '30k': 'R34', '220p': 'C11', '1N4148': 'D11',
    }.items():
        assert all(values[x] == value for x in refs.split()), refs
    pairs = {}
    for kind, items in PAIRS.items():
        for item in items.split():
            a, b = [kind+x for x in item.split(':')]
            assert kind in ('J', 'LED') or values[a] == values[b], (a, b, values[a], values[b])
            pairs[a] = b
    assert len(pairs) == len(set(pairs.values())) == 143
    # Package sections reverse order. Preserve supplies and MODE pins.
    def mirror(part, pin):
        if not part.startswith('IC'):
            return pin
        n = int(pin)
        if part in ('IC4', 'IC12', 'IC16'):
            return str(n if n in (1, 8, 9, 16) else 17-n)
        if part == 'IC6':
            return str(n if n in (4, 8) else 8-n)
        return str(n if n in (4, 11) else 15-n)

    mapping = {}
    for terminal in pins:
        a, pin = terminal.split('.')
        if a not in pairs:
            continue
        if a == 'IC4' and int(pin) in (5, 6, 7, 10, 11, 12):
            continue  # shared routing cells
        if terminal == 'J10.P2':
            continue  # input normals
        mapping[terminal] = pairs[a]+'.'+mirror(a, pin)
    # Compare entire net partitions, including which terminals share a rail.
    left, right = defaultdict(set), defaultdict(set)
    for a, b in mapping.items():
        left[pins[a]].add(a)
        right[pins[b]].add(a)

    def partition(groups):
        return set(map(frozenset, groups.values()))

    diff = partition(left) ^ partition(right)
    assert not diff, diff
    assert len(mapping) == len(set(mapping.values())) == 388 and len(left) == 94
    for group in [
        'R86.P$3 R87.P$3 R54.1 IC10.2', 'R86.P$1 R87.P$1 R63.2 IC10.1',
        'R86.P$2 R156.1', 'R87.P$2 R158.1', 'R62.1 R196.3 R147.2 D32.C',
        'R196.1 R196.2 IC16.3 IC16.14', 'R195.1 R195.2 IC17.3 IC17.14',
        'R54.2 R62.2 SW1.P3', 'R63.1 SW1.P1', 'SW1.P2 IC20.9 R163.1',
        'R198.3 R191.1 IC18.1', 'R139.3 R193.1 IC21.14',
        'R198.1 R198.2 R76.1', 'R139.1 R139.2 R77.1',
        'R16.1 C11.1 IC3.2', 'R16.2 C11.2 IC3.1', 'R194.1 IC8.1 R68.2',
        'R76.2 R72.1 R197.1 IC9.2', 'R77.2 R79.1 R140.1 IC8.6',
        'R72.2 R197.2 IC9.1 R70.1 R46.1', 'R79.2 R140.2 IC8.7 R73.1',
        'R156.2 R147.1 R161.2 IC19.2', 'R158.2 R149.1 R162.2 IC20.13',
        'D11.A D17.C R65.2 IC6.3', 'J10.P2 R63.2', 'R194.2 J16.P2', 'J16.P3 R34.1', 'R199.2 C79.2 R7.1',
    ]:
        assert len({pins[p] for p in group.split()}) == 1, group
    print(len(pairs), 'pairs,', len(mapping), 'terminals,', len(left), 'nets per channel')


if __name__ == '__main__':
    audit()
