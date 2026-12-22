"""Plot the nine oracle recovery rounds as a standalone, dependency-free SVG."""
import argparse
import csv
from pathlib import Path
from xml.etree import ElementTree as ET


METRICS = (
    ('exact', 'Exact edits', '#1D599A'),
    ('locations', 'Edit locations', '#71479F'),
    ('count', 'Edit count', '#A2510B'),
    ('semantic', 'Semantic recovery', '#007558'),
)
INK, MUTED, LINE = '#173443', '#516773', '#D8E3E7'


def read_rates(path):
    with path.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    if [r['round'] for r in rows] != [f'Q{i}' for i in range(9)]:
        raise ValueError('Expected one row for each round, Q0 to Q8, in order')
    total = int(rows[0]['total'])
    counts = {key: [int(r[key]) for r in rows] for key, _, _ in METRICS}
    for i, row in enumerate(rows):
        if (int(row['total']) != total or total <= 0
                or not 0 <= counts['exact'][i] <= counts['locations'][i] <= counts['count'][i] <= total
                or not 0 <= counts['semantic'][i] <= total):
            raise ValueError(f'Invalid totals or recovery counts in Q{i}')
    return total, counts


def scale(peak):
    """A zero baseline and four equal intervals with readable tick labels."""
    return next(n for n in (1, 2, 4, 8, 12, 16, 20, 24, 32, 40, 60, 80, 100) if n >= peak)


def plot(total, counts):
    rates = {k: [100 * n / total for n in values] for k, values in counts.items()}
    # Exact recovery implies locations, which implies count. Keep these axes aligned.
    edit_top = scale(max(rates['count']))
    semantic_top = scale(max(rates['semantic']))
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='1180', height='976',
                     viewBox='0 0 1180 976', role='img', **{'aria-labelledby': 'title desc'})
    ET.SubElement(svg, 'title', id='title').text = 'Alloy repair recovery with oracle answers'
    ET.SubElement(svg, 'desc', id='desc').text = ' '.join(
        f'{label} from Q0 through Q8, out of {total:,} submissions. '
        + ', '.join(f'{n:,}' for n in counts[key]) + '.'
        for key, label, _ in METRICS)
    ET.SubElement(svg, 'rect', width='1180', height='976', fill='white')
    panel = ET.SubElement(svg, 'g', **{'font-family': 'Arial, Helvetica, sans-serif',
                                       'style': 'font-variant-numeric:tabular-nums'})

    def text(x, y, value, size=16, color=INK, weight='normal', align='start'):
        ET.SubElement(panel, 'text', x=str(x), y=str(y), fill=color,
                      **{'font-size': str(size), 'font-weight': weight,
                         'text-anchor': align}).text = value

    def rule(x1, x2, y):
        ET.SubElement(panel, 'line', x1=str(x1), x2=str(x2), y1=str(y), y2=str(y), stroke=LINE)

    text(42, 51, 'Alloy repair recovery with oracle answers', 33, INK, 'bold')
    text(1138, 49, f'ACGN v3.8   /   {total:,} incorrect submissions', 17, MUTED, 'bold', 'end')
    text(42, 86, 'Q0 uses the starting pair. Each later round allows one more follow-up. '
         'When questions end, the last result carries forward.', 18, MUTED)
    rule(42, 1138, 110)

    for index, (key, label, color) in enumerate(METRICS):
        x = 42 + 570 * (index % 2)
        y = 150 + 242 * (index // 2)
        values = rates[key]
        top = semantic_top if key == 'semantic' else edit_top
        text(x, y, label, 22, color, 'bold')
        change = values[-1] - values[0]
        text(x + 526, y, f'Q8   {values[-1]:.2f}%    ({change:+.2f} pp)', 17, INK, 'bold', 'end')
        left, baseline = x + 55, y + 178
        for tick in range(5):
            level = baseline - tick * 36
            text(left - 10, level + 5, f'{top * tick / 4:g}%', 15, MUTED, align='end')
            rule(left, left + 456, level)
        points = [(left + i * 57, baseline - 144 * v / top) for i, v in enumerate(values)]
        ET.SubElement(panel, 'polyline', points=' '.join(f'{a},{b:.2f}' for a, b in points),
                      stroke=color, fill='none', **{'stroke-width': '3.5', 'stroke-linejoin': 'round'})
        for i, (a, b) in enumerate(points):
            text(a, baseline + 25, f'Q{i}', 15, MUTED, align='middle')
            marker = ET.SubElement(panel, 'circle', cx=str(a), cy=f'{b:.2f}', r='5',
                                   fill=color, stroke='white', **{'stroke-width': '1.5'})
            ET.SubElement(marker, 'title').text = f'Q{i} · {label} · {counts[key][i]:,} ({values[i]:.2f}%)'

    scales = ('All charts use the same scale.' if edit_top == semantic_top else
              'The three edit charts share a scale. Semantic recovery uses a separate scale.')
    text(42, 634, scales + ' Changes from Q0 to Q8 are in percentage points (pp).', 16, MUTED)
    rule(42, 1138, 656)
    text(42, 688, 'Rate and cases', 17, INK, 'bold')
    for i in range(9):
        text(266 + 108 * i, 688, f'Q{i}', 17, INK, 'bold', 'end')
    for j, (key, label, color) in enumerate(METRICS):
        y = 723 + j * 55
        rule(42, 1138, y - 23)
        text(42, y + 9, label, 16, color, 'bold')
        for i, value in enumerate(rates[key]):
            x = 266 + 108 * i
            text(x, y, f'{value:.2f}%', 17, INK, 'bold', 'end')
            text(x, y + 19, f'{counts[key][i]:,}', 15, MUTED, align='end')
    rule(42, 1138, 921)
    text(42, 952, 'Edits are scored against the primary v3.8 target. '
         'Semantic recovery requires all surviving formulas to agree with the oracle within bounds.', 16, MUTED)
    return ET.ElementTree(svg)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rates', type=Path, help='Input rates.csv with Q0 through Q8 counts')
    parser.add_argument('svg', type=Path, help='Destination SVG file')
    args = parser.parse_args()
    chart = plot(*read_rates(args.rates))
    ET.indent(chart)
    chart.write(args.svg, encoding='utf-8', xml_declaration=True)
