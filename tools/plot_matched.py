"""Render the fixed-cohort, archived-target comparison as a standalone SVG."""
import argparse
import csv
from pathlib import Path
from xml.etree import ElementTree as ET

from plot_oracle import INK, LINE, MUTED, scale


N = 2236
METRICS = (('exact', 'Exact edit'), ('locations', 'Edit locations'),
           ('count', 'Edit count'), ('semantic', 'Bounded semantic recovery'))
SERIES = (('original', 'Original experiment', '#205994', 'circle'),
          ('aod', 'AOD', '#AF4A0A', 'diamond'),
          ('no-peers', 'AOD without peer formulas', '#007664', 'square'))


def read_rates(path):
    data = {menu: {} for menu, *_ in SERIES}
    with path.open(encoding='utf-8', newline='') as f:
        for r in csv.DictReader(f):
            if r['scoring'] != 'archive' or r['menu'] not in data:
                continue
            rows, q = data[r['menu']], r['round']
            v = {key: int(r[key]) for key, _ in METRICS}
            if (q in rows or int(r['total']) != N or
                    not 0 <= v['exact'] <= v['locations'] <= v['count'] <= N or
                    not 0 <= v['semantic'] <= N):
                raise ValueError(f"Invalid archived rates for {r['menu']} {q}")
            rows[q] = v
    for menu, rows in data.items():
        if set(rows) != {f'Q{i}' for i in range(9)}:
            raise ValueError(f'Expected Q0 through Q8 for {menu}')
    return data


def plot(data):
    title = 'Repair recovery on the same submissions'
    subtitle = ('All four measures require the archived repair in the candidate menu. '
                'Semantic recovery also requires agreement within bounds.')
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='1180', height='976',
                     viewBox='0 0 1180 976', role='img', **{'aria-labelledby': 'title desc'})
    ET.SubElement(svg, 'title', id='title').text = title
    ET.SubElement(svg, 'desc', id='desc').text = subtitle + ' ' + ' '.join(
        f'{label}, {metric.lower()} out of {N:,} cases from Q0 through Q8. '
        + ', '.join(str(data[key][f'Q{i}'][field]) for i in range(9)) + '.'
        for key, label, *_ in SERIES for field, metric in METRICS)
    ET.SubElement(svg, 'rect', width='1180', height='976', fill='white')
    panel = ET.SubElement(svg, 'g', **{'font-family': 'Arial, Helvetica, sans-serif',
                                       'style': 'font-variant-numeric:tabular-nums'})

    def text(x, y, label, size=16, color=INK, weight='normal', anchor='start'):
        ET.SubElement(panel, 'text', x=str(x), y=str(y), fill=color,
                      **{'font-size': str(size), 'font-weight': weight,
                         'text-anchor': anchor}).text = label

    def rule(left, right, y, color=LINE, width=1):
        ET.SubElement(panel, 'line', x1=str(left), x2=str(right), y1=str(y), y2=str(y),
                      stroke=color, **{'stroke-width': str(width)})

    def marker(x, y, color, shape):
        g = ET.SubElement(panel, 'g', transform=f'translate({x} {y:.2f})', fill=color,
                          stroke='white', **{'stroke-width': '1.3'})
        if shape == 'circle':
            ET.SubElement(g, 'circle', r='5')
        elif shape == 'diamond':
            ET.SubElement(g, 'path', d='M0 -6 L6 0 0 6 -6 0Z')
        else:
            ET.SubElement(g, 'rect', x='-4.5', y='-4.5', width='9', height='9')
        return g

    text(42, 50, title, 33, weight='bold')
    text(1138, 48, f'{N:,} paired cases   /   Archived operator edits', 17, MUTED, 'bold', 'end')
    text(42, 85, 'Q0 uses each experiment’s starting pair. Later rounds allow up to eight '
         'follow-ups. Completed results carry forward.', 18, MUTED)
    for x, (_, label, color, shape) in zip((42, 335, 485), SERIES):
        rule(x, x + 40, 123, color, 3)
        marker(x + 20, 123, color, shape)
        text(x + 53, 129, label, 18, color, 'bold')
    rule(42, 1138, 151)

    edit_top = scale(max(100 * v['count'] / N for rows in data.values() for v in rows.values()))
    for j, (key, label) in enumerate(METRICS):
        x, y = 42 + 570 * (j % 2), 190 + 259 * (j // 2)
        text(x, y, label, 22, weight='bold')
        left, base = x + 55, y + 190
        top = 100 if key == 'semantic' else edit_top
        for tick in range(5):
            h = base - 39 * tick
            text(left - 11, h + 5, f'{top*tick/4:g}%', 15, MUTED, anchor='end')
            rule(left, left + 456, h)
        for i in range(9):
            text(left + i*57, base + 26, f'Q{i}', 15, MUTED, anchor='middle')
        for menu, name, color, shape in SERIES:
            values = [data[menu][f'Q{i}'][key] for i in range(9)]
            points = [(left + i*57, base - 156 * 100 * n / (N*top)) for i, n in enumerate(values)]
            ET.SubElement(panel, 'polyline', points=' '.join(f'{a},{b:.2f}' for a, b in points),
                          stroke=color, fill='none', **{'stroke-width': '3', 'stroke-linejoin': 'round'})
            for i, ((a, b), n) in enumerate(zip(points, values)):
                ET.SubElement(marker(a, b, color, shape), 'title').text = (
                    f'{name} · Q{i} · {n:,} of {N:,} ({100*n/N:.2f}%)')

    rule(42, 1138, 694)
    text(42, 727, 'Recovery at Q8', 18, weight='bold')
    for x, label in zip((525, 729, 933, 1138), ('Exact edit', 'Locations', 'Count', 'Semantic')):
        text(x, 727, label, 17, weight='bold', anchor='end')
    for i, (menu, name, color, shape) in enumerate(SERIES):
        y = 766 + 58 * i
        rule(42, 1138, y - 24)
        marker(49, y + 2, color, shape)
        text(67, y + 8, name, 17, color, 'bold')
        for j, (field, _) in enumerate(METRICS):
            n = data[menu]['Q8'][field]
            x = 525 + j*204
            text(x, y, f'{100*n/N:.2f}%', 18, weight='bold', anchor='end')
            text(x, y + 19, f'{n:,} cases', 15, MUTED, anchor='end')
    rule(42, 1138, 919)
    text(42, 951, subtitle, 16, MUTED)
    return ET.ElementTree(svg)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rates', type=Path)
    parser.add_argument('svg', type=Path)
    args = parser.parse_args()
    chart = plot(read_rates(args.rates))
    ET.indent(chart)
    chart.write(args.svg, encoding='utf-8', xml_declaration=True)
