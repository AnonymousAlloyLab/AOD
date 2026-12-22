"""Render the three matched v3.8 recovery curves as a static SVG."""
import argparse
from xml.etree import ElementTree as ET

from pathlib import Path
from plot_oracle import INK, LINE, MUTED, scale
from plot_mutations import N, PANELS, difference, load

ROOT = Path(__file__).resolve().parents[1]/'results'
SERIES = (('Original AOD', '#995020', 'circle'), ('Local mutations', '#495D9B', 'square'),
          ('Expanded mutations', '#007661', 'diamond'))


def plot(aod, mutations, studio):
    title = 'How the repair menu changes recovery'
    labels = ['Q0 uses the starting pair. Each later round allows one more follow-up. '
              'Completed results carry forward.',
              'Edit scores use the primary v3.8 target. Semantic recovery requires all '
              'survivors to agree with the oracle within bounds.']
    data = (aod, mutations, studio)
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='1180', height='1034',
                     viewBox='0 0 1180 1034', role='img', **{'aria-labelledby': 'title desc'})
    ET.SubElement(svg, 'title', id='title').text = title
    ET.SubElement(svg, 'desc', id='desc').text = ' '.join(labels) + ' ' + ' '.join(
        f'{name}, {label.lower()} out of {N:,} submissions from Q0 through Q8. '
        + ', '.join(f'{n:,}' for n in counts[field]) + '.'
        for counts, (name, _, _) in zip(data, SERIES) for field, label in PANELS)
    ET.SubElement(svg, 'rect', width='1180', height='1034', fill='white')
    graph = ET.SubElement(svg, 'g', **{'font-family': 'Arial, Helvetica, sans-serif',
                                       'style': 'font-variant-numeric:tabular-nums'})

    def text(x, y, label, size=16, color=INK, weight='normal', anchor='start'):
        ET.SubElement(graph, 'text', x=str(x), y=str(y), fill=color,
                      **{'font-size': str(size), 'font-weight': weight, 'text-anchor': anchor}).text = label

    def rule(x1, x2, y, color=LINE, width=1):
        ET.SubElement(graph, 'line', x1=str(x1), x2=str(x2), y1=str(y), y2=str(y),
                      stroke=color, **{'stroke-width': str(width)})

    def marker(x, y, color, shape):
        g = ET.SubElement(graph, 'g', transform=f'translate({x} {y:.2f})', fill=color,
                          stroke='white', **{'stroke-width': '1.4'})
        if shape == 'circle':
            ET.SubElement(g, 'circle', r='5.4')
        elif shape == 'square':
            ET.SubElement(g, 'rect', x='-4.9', y='-4.9', width='9.8', height='9.8')
        else:
            ET.SubElement(g, 'path', d='M0 -6.3 L6.3 0 0 6.3 -6.3 0Z')
        return g

    text(42, 50, title, 33, weight='bold')
    text(1138, 48, f'ACGN v3.8   /   {N:,} incorrect submissions', 17, MUTED, 'bold', 'end')
    text(42, 85, labels[0], 18, MUTED)
    for x, (name, color, shape) in zip((42, 240, 465), SERIES):
        rule(x, x + 40, 123, color, 3)
        marker(x + 20, 123, color, shape)
        text(x + 53, 129, name, 18, color, 'bold')
    text(1138, 129, 'Edit charts share a scale. Semantics uses 0–100%.',
         16, MUTED, anchor='end')
    rule(42, 1138, 151)

    peak = 100 * max(max(c['count']) for c in data) / N
    edit_top = min(limit for limit in (3, 6, 10, scale(peak)) if limit >= peak)
    for j, (field, label) in enumerate(PANELS):
        x, y = 42 + 570 * (j % 2), 190 + 259 * (j // 2)
        text(x, y, label, 22, weight='bold')
        left, base = x + 55, y + 190
        top = 100 if field == 'semantic' else edit_top
        for tick in range(5):
            level = base - 39 * tick
            text(left - 11, level + 5, f'{top*tick/4:g}%', 15, MUTED, anchor='end')
            rule(left, left + 456, level)
        for i in range(9):
            text(left + 57*i, base + 26, f'Q{i}', 15, MUTED, anchor='middle')
        for counts, (name, color, shape) in zip(data, SERIES):
            values = counts[field]
            points = [(left + 57*i, base - 156 * 100 * n / (N*top)) for i, n in enumerate(values)]
            ET.SubElement(graph, 'polyline', points=' '.join(f'{a},{b:.2f}' for a, b in points),
                          fill='none', stroke=color, **{'stroke-width': '3.2', 'stroke-linejoin': 'round'})
            for i, ((a, b), n) in enumerate(zip(points, values)):
                ET.SubElement(marker(a, b, color, shape), 'title').text = (
                    f'{name} · {label} · Q{i} · {n:,} of {N:,} ({100*n/N:.2f}%)')

    rule(42, 1138, 694)
    text(42, 727, 'Recovery at Q8', 18, weight='bold')
    columns = (525, 729, 933, 1138)
    for x, label in zip(columns, ('Exact edit', 'Locations', 'Count', 'Semantic')):
        text(x, 727, label, 17, weight='bold', anchor='end')
    for j, (counts, (name, color, shape)) in enumerate(zip(data, SERIES)):
        y = 766 + 58 * j
        rule(42, 1138, y - 24)
        marker(49, y + 2, color, shape)
        text(67, y + 8, name, 17, color, 'bold')
        for x, (field, _) in zip(columns, PANELS):
            n = counts[field][-1]
            text(x, y, f'{100*n/N:.2f}%', 18, weight='bold', anchor='end')
            text(x, y + 19, f'{n:,} case' if n == 1 else f'{n:,} cases', 15, MUTED, anchor='end')
    rule(42, 1138, 916)
    text(42, 940, 'Expanded − local', 17, weight='bold')
    text(42, 959, 'Change in percentage points (pp)', 15, MUTED)
    for x, (field, _) in zip(columns, PANELS):
        delta = studio[field][-1] - mutations[field][-1]
        text(x, 940, difference(delta), 18, weight='bold', anchor='end')
        count = f'{delta:+,}'.replace('-', '−') if delta else '0'
        text(x, 959, count + (' case' if abs(delta) == 1 else ' cases'), 15, MUTED, anchor='end')
    rule(42, 1138, 977)
    text(42, 1009, labels[1], 16, MUTED)
    return ET.ElementTree(svg)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', type=Path, default=ROOT/'studio-v38')
    args = parser.parse_args()
    tree = plot(load(ROOT/'oracle-v38/rates.csv'),load(ROOT/'mutations-v38/rates.csv'),
                load(args.folder/'rates.csv'))
    ET.indent(tree)
    tree.write(args.folder/'curves.svg', encoding='utf-8', xml_declaration=True)
