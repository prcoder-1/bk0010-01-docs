#!/usr/bin/env python3
"""Рисунки справочника: SVG по описаниям tools/рисунки/*.yaml → рисунки/<id>.svg.

Запуск:  python3 tools/рисунки/draw.py [--check] [id ...]

Виды (поле type):
  register — разрядная сетка регистра: строки (чтение / запись) и поля разрядов;
  memmap   — карта памяти: несколько колонок (режимы, страницы) с общей шкалой адресов;
  strip    — строки сегментов слева направо (кадр посылки, структура файла);
  wave     — последовательность импульсов (элементы сигнала);
  pixels   — байт видеопамяти и его точки в ч/б и цветном режимах;
  timing   — временная диаграмма: порядок событий на линиях магистрали;
  edge     — краевой разъём: ряды контактов с назначением, цвет по роли;
  din5     — лицевая сторона разъёма DIN-5 с номерами контактов.
Фон непрозрачный светлый — рисунок читается и в тёмной теме GitHub.
С --check ничего не пишет; код 1, если какой-либо SVG устарел.
"""
import glob
import os
import sys
from xml.sax.saxutils import escape

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'tools', 'рисунки')
OUT = os.path.join(ROOT, 'рисунки')

FONT = "DejaVu Sans, Liberation Sans, Arial, sans-serif"
MONO = "DejaVu Sans Mono, Liberation Mono, Consolas, monospace"
BG, INK, GRID, MUTED = '#ffffff', '#1f2328', '#57606a', '#8c959f'

# Заливка по роли блока; одна палитра на все рисунки
KIND = {
    'sys':    '#fff1c2',   # системная область, векторы
    'ram':    '#d8f0d8',   # ОЗУ пользователя
    'video':  '#d4e6fb',   # экранное ОЗУ
    'rom':    '#f6dcc8',   # ПЗУ
    'io':     '#e8dcf6',   # регистры, порты
    'const':  '#eceff2',   # константа, только чтение
    'unused': '#f6f8fa',   # не используется
    'flag':   '#fde2e1',   # флаги, сигналы
    'data':   '#d4e6fb',   # данные
    'ctl':    '#fff1c2',   # управление
}


class Svg:
    def __init__(self):
        self.items = []

    def rect(self, x, y, w, h, fill, stroke=GRID, sw=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        self.items.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                          f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def line(self, x1, y1, x2, y2, stroke=GRID, sw=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        self.items.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                          f'stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, s, size=12, anchor='middle', weight='normal', fill=INK, mono=False,
             italic=False):
        """Многострочный текст: строки через \\n, y — центр блока строк."""
        lines = str(s).split('\n')
        lh = size * 1.25
        y0 = y - lh * (len(lines) - 1) / 2 + size * 0.35
        fam = MONO if mono else FONT
        st = ' font-style="italic"' if italic else ''
        for i, l in enumerate(lines):
            self.items.append(
                f'<text x="{x:.1f}" y="{y0 + i * lh:.1f}" font-family="{fam}" font-size="{size}" '
                f'text-anchor="{anchor}" font-weight="{weight}" fill="{fill}"{st}>{escape(l)}</text>')

    def render(self, w, h, title, note_w=0):
        w = max(w, note_w)
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
                f'viewBox="0 0 {w:.0f} {h:.0f}" role="img">\n<title>{escape(title)}</title>\n'
                f'<rect width="100%" height="100%" fill="{BG}"/>\n')
        return head + '\n'.join(self.items) + '\n</svg>\n'


def text_w(s, size):
    return max(len(l) for l in str(s).split('\n')) * size * 0.6


# --- register -------------------------------------------------------------------

def bits_of(spec):
    s = str(spec)
    if '-' in s:
        a, b = (int(x) for x in s.split('-'))
        return max(a, b), min(a, b)
    return int(s), int(s)


def register(fig):
    cw, ch = fig.get('cell', 50), fig.get('row_height', 58)
    nbits = fig.get('bits', 16)
    rows = fig['rows']
    lab_w = max(text_w(r['name'], 13) for r in rows) + 24
    pad, top = 14, 30 + (24 if fig.get('caption') else 0)
    w = pad * 2 + lab_w + nbits * cw
    svg = Svg()
    y = pad
    if fig.get('caption'):
        svg.text(pad, y + 8, fig['caption'], 15, 'start', 'bold')
        y += 24
    x0 = pad + lab_w
    # номера разрядов; группы по три — как читаются восьмеричные цифры
    for b in range(nbits):
        x = x0 + (nbits - 1 - b) * cw
        svg.text(x + cw / 2, y + 9, f'{b:02d}', 11, mono=True, fill=GRID)
    y += 22
    for r in rows:
        svg.text(pad + lab_w - 12, y + ch / 2, r['name'], 13, 'end', 'bold')
        used = set()
        for f in r.get('fields', []):
            hi, lo = bits_of(f['bits'])
            used.update(range(lo, hi + 1))
            x = x0 + (nbits - 1 - hi) * cw
            fw = (hi - lo + 1) * cw
            svg.rect(x, y, fw, ch, KIND[f.get('kind', 'ctl')])
            svg.text(x + fw / 2, y + ch / 2, f['text'], f.get('size', 10.5))
        for b in range(nbits):
            if b not in used:
                x = x0 + (nbits - 1 - b) * cw
                svg.rect(x, y, cw, ch, KIND['unused'])
                svg.text(x + cw / 2, y + ch / 2, '—', 11, fill=MUTED)
        # граница восьмеричных цифр — чуть толще
        inside = set()
        for f in r.get('fields', []):
            hi, lo = bits_of(f['bits'])
            inside.update(range(lo + 1, hi + 1))   # граница между b-1 и b лежит внутри поля
        for b in range(3, nbits, 3):
            if b in inside:
                continue
            x = x0 + (nbits - b) * cw
            svg.line(x, y, x, y + ch, INK, 1.6)
        svg.rect(x0, y, nbits * cw, ch, 'none', INK, 1.6)
        y += ch + 10
    h = y + pad - 10
    if fig.get('note'):
        svg.text(pad, y + 6, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 20
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- memmap ---------------------------------------------------------------------

def oct_(s):
    return int(str(s), 8)


def memmap(fig):
    cols = fig['columns']
    top_addr = oct_(fig.get('top', '200000'))
    unit = fig.get('px_per_k', 6.0)
    minh = fig.get('min_height', 24)
    colw = fig.get('col_width', 250)
    sizew = 54 if fig.get('sizes', True) else 0
    # общие границы всех колонок — чтобы одинаковые адреса стояли на одной высоте
    bounds = {top_addr}
    for c in cols:
        for b in c['blocks']:
            bounds.add(oct_(b['from']))
    bounds = sorted(bounds)
    ypos, y = {}, 0.0
    for a, b in zip(bounds, bounds[1:]):
        ypos[a] = y
        y += max(minh, (b - a) / 1024 * unit)
    ypos[bounds[-1]] = y
    total = y

    pad = 14
    addr_w = 62
    head = 40 + (26 if fig.get('caption') else 0)
    svg = Svg()
    yc = pad
    if fig.get('caption'):
        svg.text(pad, yc + 8, fig['caption'], 15, 'start', 'bold')
    y0 = pad + head
    x0 = pad + addr_w
    for a in bounds:
        if a in fig.get('hide_addr', []):
            continue
        yy = y0 + ypos[a]
        # верхняя граница подписывается последним адресом области
        label = f'{a - 1:06o}' if a == top_addr else f'{a:06o}'
        svg.text(x0 - 8, yy, label, 11, 'end', mono=True, fill=GRID)
        svg.line(x0 - 4, yy, x0, yy, GRID)
    for i, c in enumerate(cols):
        cx = x0 + i * (colw + sizew + 22)
        svg.text(cx + colw / 2, y0 - 16, c['name'], 13, weight='bold')
        blocks = c['blocks']
        for j, b in enumerate(blocks):
            a = oct_(b['from'])
            e = oct_(blocks[j + 1]['from']) if j + 1 < len(blocks) else top_addr
            ya, ye = y0 + ypos[a], y0 + ypos[e]
            svg.rect(cx, ya, colw, ye - ya, KIND[b.get('kind', 'ram')],
                     INK if not b.get('dim') else MUTED, 1.2, '4 3' if b.get('dim') else None)
            svg.text(cx + colw / 2, (ya + ye) / 2, b['text'], b.get('size', 11.5),
                     fill=INK if not b.get('dim') else GRID)
            size = b.get('size_label')
            if not fig.get('sizes', True):
                size = ''
            elif size is None:
                k = (e - a) / 1024
                size = (f'{k:g}' if k >= 1 else f'{k:g}').replace('.', ',') + ' К'
            svg.text(cx + colw + 8, (ya + ye) / 2, size, 11, 'start', fill=GRID)
    w = x0 + len(cols) * (colw + sizew + 22) - 22 + pad
    h = y0 + total + pad + 4
    if fig.get('note'):
        svg.text(pad, h + 4, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 22
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- strip ----------------------------------------------------------------------

def strip(fig):
    unit, rh, pad = fig.get('unit', 60), fig.get('row_height', 46), 14
    rows = fig['rows']
    lab_w = max([text_w(r.get('name', ''), 13) for r in rows] + [0]) + (24 if any(r.get('name') for r in rows) else 0)
    sub = any(sg.get('sub') for r in rows for sg in r['segs'])
    w = pad * 2 + lab_w + max(sum(sg.get('w', 1) for sg in r['segs']) for r in rows) * unit
    svg, y = Svg(), pad
    for r in rows:
        if r.get('name'):
            svg.text(pad + lab_w - 12, y + rh / 2, r['name'], 13, 'end', 'bold')
        x = pad + lab_w
        for sg in r['segs']:
            sw = sg.get('w', 1) * unit
            svg.rect(x, y, sw, rh, KIND[sg.get('kind', 'data')], INK, 1.2, '4 3' if sg.get('dim') else None)
            svg.text(x + sw / 2, y + rh / 2, sg['text'], sg.get('size', 11))
            if sg.get('sub'):
                svg.text(x + sw / 2, y + rh + 16, sg['sub'], 10, fill=GRID)
            x += sw
        y += rh + (34 if sub else 12)
    h = y + pad - (34 if sub else 12) + (24 if sub else 0)
    if fig.get('note'):
        svg.text(pad, h, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 18
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- wave -----------------------------------------------------------------------

def wave(fig):
    unit, amp, pad, gap = fig.get('unit', 22), 26, 14, fig.get('gap', 30)
    els = fig['elements']
    slots = [max(e['w'] * unit, text_w(e['text'], 11) + 8) for e in els]
    w = pad * 2 + sum(slots) + gap * (len(els) - 1)
    mid = pad + amp + 4
    svg, x = Svg(), pad
    for e, sl in zip(els, slots):
        half = e['w'] * unit / 2
        xs = x + (sl - 2 * half) / 2
        pts = [(xs, mid), (xs, mid - amp), (xs + half, mid - amp), (xs + half, mid + amp),
               (xs + 2 * half, mid + amp), (xs + 2 * half, mid)]
        for (a, b), (c, d) in zip(pts, pts[1:]):
            svg.line(a, b, c, d, INK, 2)
        svg.line(xs, mid + amp + 10, xs + 2 * half, mid + amp + 10, GRID, 1)
        for xx in (xs, xs + 2 * half):
            svg.line(xx, mid + amp + 6, xx, mid + amp + 14, GRID, 1)
        svg.text(x + sl / 2, mid + amp + 28, e['text'], 11)
        if e.get('sub'):
            svg.text(x + sl / 2, mid + amp + 44, e['sub'], 10, fill=GRID)
        x += sl + gap
    h = mid + amp + (60 if any(e.get('sub') for e in els) else 46)
    if fig.get('note'):
        svg.text(pad, h + 4, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 22
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- pixels ---------------------------------------------------------------------

COLORS = ['#000000', '#1f4fff', '#18b818', '#e02020']   # чёрный, синий, зелёный, красный


def pixels(fig):
    v = oct_(fig['value'])
    cw, pad, lab_w = 46, 14, 150
    svg = Svg()
    x0, y = pad + lab_w, pad
    svg.text(pad + lab_w - 12, y + 10, 'разряд', 12, 'end', fill=GRID)
    for b in range(8):
        svg.text(x0 + b * cw + cw / 2, y + 10, f'{b}', 11, mono=True, fill=GRID)
    y += 24
    svg.text(pad + lab_w - 12, y + 16, f'байт {fig["value"]}', 12, 'end', 'bold')
    for b in range(8):
        svg.rect(x0 + b * cw, y, cw, 32, KIND['data'], INK, 1)
        svg.text(x0 + b * cw + cw / 2, y + 16, (v >> b) & 1, 13, mono=True)
    y += 44
    svg.text(pad + lab_w - 12, y + 16, 'ч/б режим', 12, 'end')
    for b in range(8):
        svg.rect(x0 + b * cw, y, cw, 32, '#ffffff' if (v >> b) & 1 else '#000000', INK, 1)
    y += 44
    svg.text(pad + lab_w - 12, y + 16, 'цветной режим', 12, 'end')
    for i in range(4):
        svg.rect(x0 + 2 * i * cw, y, 2 * cw, 32, COLORS[(v >> 2 * i) & 3], INK, 1)
    y += 32
    h = y + pad
    if fig.get('note'):
        svg.text(pad, y + 18, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 22
    return svg.render(x0 + 8 * cw + pad, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)




# --- timing ---------------------------------------------------------------------

def timing(fig):
    """Шаги 1…n — моменты событий; levels — уровень линии на отрезках между ними."""
    n, step, row, amp = fig['steps'], fig.get('step', 64), 46, 12
    lab = max(text_w(s['name'], 12) for s in fig['signals']) + 24
    pad, top = 14, 34
    w = pad * 2 + lab + step * (n + 1)
    svg = Svg()
    X = lambda t: pad + lab + step * t
    for t in range(1, n + 1):
        svg.line(X(t), top - 8, X(t), top + row * len(fig['signals']), MUTED, 1, '3,3')
        svg.text(X(t), top - 14, str(t), 11, fill=GRID)
    for k, s in enumerate(fig['signals']):
        y = top + row * k + row / 2
        svg.text(pad, y + 4, s['name'], 12, 'start', mono=True)
        if 'levels' in s:
            ys = [y - amp if c == 'H' else y + amp for c in s['levels']]
            for i, yy in enumerate(ys):
                svg.line(X(i), yy, X(i + 1), yy, INK, 2)
                if i and ys[i - 1] != yy:
                    svg.line(X(i), ys[i - 1], X(i), yy, INK, 2)
        else:
            busy = sorted(s['segs'])
            t = 0
            for a, b, txt in busy + [[n + 1, n + 1, '']]:
                if a > t:
                    svg.line(X(t), y, X(a), y, MUTED, 2)
                if b > a:
                    d = 5
                    pts = [(X(a), y), (X(a) + d, y - amp), (X(b) - d, y - amp), (X(b), y),
                           (X(b) - d, y + amp), (X(a) + d, y + amp), (X(a), y)]
                    svg.items.append('<polygon points="%s" fill="%s" stroke="%s" stroke-width="1.5"/>' % (
                        ' '.join(f'{px:.1f},{py:.1f}' for px, py in pts), KIND['data'], INK))
                    svg.text((X(a) + X(b)) / 2, y + 4, txt, 11)
                t = b
    h = top + row * len(fig['signals']) + 10
    if fig.get('note'):
        svg.text(pad, h + 6, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 24
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- edge -----------------------------------------------------------------------

def edge(fig):
    """pins: «роль:текст», «/» — перенос строки; пустая строка — контакт свободен."""
    cw, ch, pad, lab = fig.get('cell', 36), 38, 14, 28
    n = max(len(r['pins']) for r in fig['rows'])
    top = pad + 18
    w = pad * 2 + lab + cw * n
    svg = Svg()
    for i in range(n):
        svg.text(pad + lab + cw * i + cw / 2, top - 6, str(i + 1), 10, fill=GRID)
    for k, r in enumerate(fig['rows']):
        y = top + ch * k
        svg.text(pad + lab / 2, y + ch / 2 + 5, r['name'], 13, weight='bold')
        for i, p in enumerate(r['pins']):
            kind, _, txt = p.partition(':') if p else ('unused', '', '')
            x = pad + lab + cw * i
            svg.rect(x, y, cw, ch, KIND[kind])
            ls = txt.split('/')
            for j, t in enumerate(ls):
                size = 10 if text_w(t, 10) <= cw - 8 else 8
                svg.text(x + cw / 2, y + ch / 2 + 4 + (j - (len(ls) - 1) / 2) * 12, t, size)
    y = top + ch * len(fig['rows']) + 14
    x = pad + lab
    for kind, txt in fig.get('legend', []):
        tw = text_w(txt, 11) + 30
        if x + tw > w - pad:
            x, y = pad + lab, y + 20
        svg.rect(x, y, 14, 14, KIND[kind])
        svg.text(x + 20, y + 11, txt, 11, 'start')
        x += tw + 12
    h = y + 24
    if fig.get('note'):
        svg.text(pad, h + 6, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 24
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


# --- din5 -----------------------------------------------------------------------

def din5(fig):
    """order — номера контактов слева направо по дуге; средний — верхний."""
    import math
    R, r, pad = 64, 12, 20
    views = fig['views']
    cell = 2 * R + 60
    w, h = pad * 2 + cell * len(views), pad + 2 * R + 70
    svg = Svg()
    for k, v in enumerate(views):
        cx, cy = pad + cell * k + cell / 2, pad + R + 4
        svg.items.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{R}" fill="{KIND["unused"]}" '
                         f'stroke="{INK}" stroke-width="2"/>')
        for j, num in enumerate(v['order']):
            a = math.radians(180 - 45 * j)
            px, py = cx + 0.62 * R * math.cos(a), cy - 0.62 * R * math.sin(a) + 12
            fill = KIND[v.get('kinds', {}).get(num, 'io')]
            svg.items.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{fill}" '
                             f'stroke="{INK}" stroke-width="1.5"/>')
            svg.text(px, py + 5, str(num), 13, weight='bold')
        svg.text(cx, cy + R + 28, v['name'], 12)
    if fig.get('note'):
        svg.text(pad, h + 2, fig['note'], 11, 'start', fill=GRID, italic=True)
        h += 22
    return svg.render(w, h, fig.get('title', fig['id']), text_w(fig.get('note', ''), 11) + 28)


KINDS = {'register': register, 'memmap': memmap, 'strip': strip, 'wave': wave, 'pixels': pixels, 'timing': timing,
         'edge': edge, 'din5': din5}


def main():
    check = '--check' in sys.argv
    want = [a for a in sys.argv[1:] if not a.startswith('--')]
    stale = []
    for src in sorted(glob.glob(os.path.join(SRC, '*.yaml'))):
        for fig in yaml.safe_load(open(src, encoding='utf-8')) or []:
            if want and fig['id'] not in want:
                continue
            out = os.path.join(OUT, fig['id'] + '.svg')
            svg = KINDS[fig['type']](fig)
            old = open(out, encoding='utf-8').read() if os.path.exists(out) else None
            if svg != old:
                stale.append(fig['id'])
                if not check:
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    with open(out, 'w', encoding='utf-8') as f:
                        f.write(svg)
    print(('устарели' if check else 'записаны') + f': {len(stale)}' + (' — ' + ', '.join(stale) if stale else ''))
    sys.exit(1 if check and stale else 0)


if __name__ == '__main__':
    main()
