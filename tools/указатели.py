#!/usr/bin/env python3
"""Указатели главы 26 по tools/указатели.yaml и таблицам EMT из глав 11, 15, 16.

Запуск:  python3 tools/указатели.py [--check]   (до nav.py: тот строит содержание)

Пишет разделы 26.2 и далее между маркерами <!-- index --> … <!-- /index -->.
С --check ничего не пишет; код 1, если блок устарел.
"""
import glob
import os
import re
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = 'ч11-справка/26-указатели.md'
BLOCK = re.compile(r'<!-- index -->\n.*?<!-- /index -->\n', re.S)


def homes():
    """Номер раздела → файл, где стоит его якорь."""
    h = {}
    for f in sorted(glob.glob(os.path.join(ROOT, 'ч*', '**', '*.md'), recursive=True)):
        for n in re.findall(r'<a id="s([\d.]+)"></a>', open(f, encoding='utf-8').read()):
            h.setdefault(n, os.path.relpath(f, ROOT))
    return h


def link(num, H):
    if not isinstance(num, str):
        sys.exit(f'указатели: номер раздела {num} — в кавычки (YAML читает 2.10 как 2.1)')
    if num not in H:
        sys.exit(f'указатели: нет раздела {num}')
    path = os.path.relpath(H[num], os.path.dirname(OUT))
    return f'[§{num}]({path}#s{num})'


def relink(text, H):
    return re.sub(r'(?<!\[)§(\d+(?:\.\d+)*)', lambda m: link(m.group(1), H), text)


def links(nums, H):
    return ', '.join(link(n, H) for n in nums)


def section_lines(num, H, start=None, stop=None):
    """Строки раздела num (до следующего якоря того же или верхнего уровня)."""
    lines = open(os.path.join(ROOT, H[num]), encoding='utf-8').read().split('\n')
    i = lines.index(f'<a id="s{num}"></a>')
    out = []
    for l in lines[i + 1:]:
        m = re.match(r'<a id="s([\d.]+)"></a>', l)
        if m and not m.group(1).startswith(num + '.'):
            break
        out.append(l)
    if start:
        out = out[next(k for k, l in enumerate(out) if l.startswith(start)):]
        if stop:
            out = out[:next((k for k, l in enumerate(out) if k and l.startswith(stop)), len(out))]
    return out


def cells(l):
    return [c.strip() for c in l.strip().strip('|').split('|')]


def plain(s):
    s = re.sub(r'\[\\\[([^\]]*)\\\]\]\[[^\]]*\]', '', s)        # метки источников
    s = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', s)
    s = s.replace('**', '').replace('⚠', '').strip()
    return re.split(r'(?<=[^.])\. |; ', s)[0].rstrip('.').strip()


def emt_bk10(H):
    t = {}
    for l in section_lines('11.4', H):
        m = re.match(r'\| \**(\d+)\** \| `\d+`', l)
        if m:
            c = cells(l)
            t[int(m.group(1), 8)] = plain(c[2])
    return t


def emt_bk11(H):
    t = {}
    for l in section_lines('15.7', H, '### Коды `EMT`', '### '):
        if not (l.startswith('|') and re.search(r'`\d+`', l)):
            continue
        c = cells(l)
        for code, req in zip(c[0::2], c[1::2]):
            if not code:
                continue
            nums = [int(x, 8) for x in re.findall(r'\d+', code)]
            strike = '~~' in req
            req = plain(req.replace('~~', ''))
            if len(nums) == 2:
                for n in range(nums[0], nums[1] + 1, 2):
                    t[n] = 'резерв для совместимости с БК-0010'
            elif req and req != '—':
                t[nums[0]] = req + (' — в ПЗУ не реализован' if strike else '')
    return t


def emt_bos(H):
    t = {}
    for l in section_lines('16.7', H, '### Полная таблица', '### '):
        m = re.match(r'\| (\d+) \| `', l)
        if m:
            c = cells(l)
            req, what = plain(c[3]), plain(c[4]).rstrip(' —').removesuffix(' — так в')
            t[int(m.group(1), 8)] = f'{req} — {what}' if req != '—' else what
    return t


def build():
    cfg = yaml.safe_load(open(os.path.join(ROOT, 'tools', 'указатели.yaml'), encoding='utf-8'))
    H = homes()
    o = ['<!-- index -->', '']

    r = cfg['registers']
    o += ['<a id="s26.2"></a>', '', '## 26.2. Адреса регистров ввода-вывода', '', r['intro'], '']
    for g in r['groups']:
        o += [f'**{g["name"]}**', '', '| Адрес | Что это | Где |', '| --- | --- | --- |']
        for addr, text, refs in g['rows']:
            a = ' … '.join(f'`{x}`' for x in str(addr).split('…'))
            o.append(f'| {a} | {text} | {links(refs, H)} |')
        o.append('')

    m = cfg['maps']
    o += ['<a id="s26.3"></a>', '', '## 26.3. Карты памяти и служебные ячейки', '', m['intro'], '',
          '| Что | Где |', '| --- | --- |']
    o += [f'| {t} | {links(refs, H)} |' for t, refs in m['rows']] + ['']

    c = cfg['calls']
    o += ['<a id="s26.4"></a>', '', '## 26.4. Системные вызовы', '', c['intro'], '',
          '| Система | Как вызывается | Перечень |', '| --- | --- | --- |']
    o += [f'| {s} | {how} | {links(refs, H)} |' for s, how, refs in c['rows']] + ['']

    e = cfg['emt']
    b10, b11, bos = emt_bk10(H), emt_bk11(H), emt_bos(H)
    o += ['<a id="s26.5"></a>', '', '## 26.5. `EMT` по машинам', '', e['intro'], '',
          f'| `EMT` | БК-0010(-01), {link("11.4", H)} | БК-0011, {link("15.7", H)} | БК-0011М, {link("16.7", H)} |',
          '| :-: | --- | --- | --- |']
    for n in sorted(set(b10) | set(b11) | set(bos)):
        o.append(f'| {n:o} | {b10.get(n, "")} | {b11.get(n, "")} | {bos.get(n, "")} |')
    o += ['', '<!-- /index -->', '']
    return relink('\n'.join(o), H)


def main():
    path = os.path.join(ROOT, OUT)
    text = open(path, encoding='utf-8').read()
    block = build()
    if BLOCK.search(text):
        new = BLOCK.sub(lambda _: block, text)
    else:
        new = text.replace('<!-- nav-end -->', block + '\n<!-- nav-end -->', 1)
    if '--check' in sys.argv:
        print('указатели устарели' if new != text else 'указатели в порядке')
        sys.exit(1 if new != text else 0)
    if new != text:
        open(path, 'w', encoding='utf-8').write(new)
    print('указатели: записаны' if new != text else 'указатели: без изменений')


if __name__ == '__main__':
    main()
