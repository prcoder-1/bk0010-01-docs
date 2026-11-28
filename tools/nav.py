#!/usr/bin/env python3
"""Навигация справочника по tools/структура.yaml.

Запуск:  python3 tools/nav.py [--check]

Расставляет между маркерами (повторный прогон даёт тот же результат):
  * <!-- nav --> вверху файла и <!-- nav-end --> внизу — путь и ссылки «пред. / след.»;
  * <!-- toc --> под заголовком главы — содержание;
  * README частей — целиком (заголовок, вступление из yaml, оглавление);
  * <!-- map --> в корневом README — карта частей.
С --check ничего не пишет; код 1, если что-то изменилось бы.
"""
import os
import re
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOP = 'README.md'


def rd(p):
    with open(os.path.join(ROOT, p), encoding='utf-8') as f:
        return f.read()


def rel(target, frm):
    r = os.path.relpath(target, os.path.dirname(frm) or '.')
    return r


# --- модель ---------------------------------------------------------------------

class Doc:
    def __init__(self, path, num, short, part, chapter, is_chapter):
        self.path, self.num, self.short = path, num, short
        self.part, self.chapter, self.is_chapter = part, chapter, is_chapter

    def label(self):
        return f'{self.num}. {self.short}'


def chapter_dir(part, ch):
    d = ch.get('dir')
    if d is None:
        return None
    return part['dir'] if d == '.' else f"{part['dir']}/{d}"


def section_nums(path):
    """Номера разделов N.N файла (по якорям), по порядку."""
    nums = re.findall(r'^<a id="s(\d+\.\d+)"></a>$', rd(path), re.M)
    return nums


def build(st):
    docs = []
    for part in st['parts']:
        part['readme'] = f"{part['dir']}/README.md"
        part['own'] = False  # README части — это вводная главы
        for ch in part['chapters']:
            d = chapter_dir(part, ch)
            if d is None:
                ch['path'] = f"{part['dir']}/{ch['file']}"
                docs.append(Doc(ch['path'], str(ch['num']), ch['short'], part, ch, True))
                continue
            ch['path'] = f'{d}/README.md'
            if d == part['dir']:
                part['own'] = True
            docs.append(Doc(ch['path'], str(ch['num']), ch['short'], part, ch, True))
            for f in ch['files']:
                p = f'{d}/{f["file"]}'
                nums = section_nums(p)
                num = nums[0] if len(nums) == 1 else f'{nums[0]}–{nums[-1]}'
                docs.append(Doc(p, num, f['short'], part, ch, False))
    return docs


# --- текст ----------------------------------------------------------------------

def plain(title):
    t = re.sub(r'\s*\[\\\[[^\]\n]*?\\\]\]\[[^\]\n]*\]', '', title)   # метки источников
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    return t.strip()


HEAD = re.compile(r'^(#{1,6}) (\d+(?:\.\d+)*)\. (.*)$')


def headings(path):
    """[(номер, заголовок)] нумерованных заголовков вне кода."""
    out, code = [], False
    for l in rd(path).split('\n'):
        if l.startswith('```'):
            code = not code
            continue
        m = None if code else HEAD.match(l)
        if m:
            out.append((m.group(2), plain(m.group(3))))
    return out


def toc_lines(path, base, from_file, depth_from):
    """Пункты содержания: разделы глубины depth_from и на уровень глубже."""
    out = []
    for num, title in headings(path):
        d = num.count('.')
        if d < depth_from or d > depth_from + 1:
            continue
        link = (rel(path, from_file) if path != from_file else '') + f'#s{num}'
        out.append('  ' * (d - depth_from) + f'* [{num}. {title}]({link})')
    return out


def block(name, body):
    return f'<!-- {name} -->\n{body}\n<!-- /{name} -->'


def put_block(text, name, body, where):
    """Заменить блок name или вставить по функции where(text) -> позиция."""
    new = block(name, body) if body else ''
    pat = re.compile(rf'<!-- {name} -->\n.*?<!-- /{name} -->\n*', re.S)
    if pat.search(text):
        return pat.sub(lambda m: new + '\n\n' if new else '', text, count=1)
    if not body:
        return text
    i = where(text)
    return text[:i] + new + '\n\n' + text[i:]


def after_h1(text):
    m = re.search(r'^# .*\n\n?', text, re.M)
    return m.end() if m else 0


# --- навигация ------------------------------------------------------------------

def crumbs(doc):
    part = doc.part
    p = f"{part['num']}. {part['title']}"
    home = f'[Справочник]({rel(TOP, doc.path)})'
    if doc.path == part['readme']:
        return f'{home} › **{p}**'
    out = f'{home} › [{p}]({rel(part["readme"], doc.path)})'
    ch = doc.chapter
    if not doc.is_chapter and ch['path'] != part['readme']:
        out += f' › [{ch["num"]}. {ch["short"]}]({rel(ch["path"], doc.path)})'
    return out


def link(doc, frm, arrow):
    t = doc.label()
    t = f'← {t}' if arrow == 'prev' else f'{t} →'
    return f'[{t}]({rel(doc.path, frm)})'


def nav_top(doc, prev, nxt):
    parts = [crumbs(doc)]
    if prev:
        parts.append(link(prev, doc.path, 'prev'))
    if nxt:
        parts.append(link(nxt, doc.path, 'next'))
    return ' · '.join(parts)


def nav_end(doc, prev, nxt):
    parts = []
    if prev:
        parts.append(link(prev, doc.path, 'prev'))
    up = doc.part['readme'] if doc.path != doc.part['readme'] else TOP
    upt = f"{doc.part['num']}. {doc.part['title']}" if up != TOP else 'Справочник'
    parts.append(f'[↑ {upt}]({rel(up, doc.path)})')
    if nxt:
        parts.append(link(nxt, doc.path, 'next'))
    return '---\n\n' + ' · '.join(parts)


def set_nav(text, top, end):
    text = re.sub(r'\A<!-- nav -->\n.*?<!-- /nav -->\n*', '', text, flags=re.S)
    text = top and block('nav', top) + '\n\n' + text.lstrip('\n') or text
    text = re.sub(r'\n*<!-- nav-end -->\n.*?<!-- /nav-end -->\n?', '\n', text, flags=re.S)
    if end:
        b = '\n\n' + block('nav-end', end) + '\n'
        i = text.find('<!-- cite -->')
        if i < 0:
            text = text.rstrip('\n') + b
        else:
            text = text[:i].rstrip('\n') + b + '\n' + text[i:]
    return text


# --- оглавления -----------------------------------------------------------------

def chapter_toc(doc, docs):
    ch = doc.chapter
    if doc.is_chapter and ch.get('dir') is not None:
        items = []
        for d in docs:
            if d.chapter is ch and not d.is_chapter:
                items += toc_lines(d.path, None, doc.path, 1)
        items = [i for i in items if not i.startswith('  ')]
    else:
        depth = 1 if doc.is_chapter else doc.num.split('–')[0].count('.') + 1
        if not doc.is_chapter and '–' in doc.num:
            depth = 1
        items = toc_lines(doc.path, None, doc.path, depth)
    if len([i for i in items if not i.startswith(' ')]) < 3 and len(items) < 4:
        return ''
    return '**Содержание**\n\n' + '\n'.join(items)


def part_readme(part, st):
    num, title = part['num'], part['title']
    lines = [f'# Часть {num}. {title}', '']
    if part.get('intro'):
        lines += [part['intro'].strip(), '']
    for ch in part['chapters']:
        p = ch['path']
        r = rel(p, part['readme'])
        lines.append(f"### [{ch['num']}. {ch['title']}]({r})")
        lines.append('')
        if ch.get('desc'):
            lines += [ch['desc'].strip(), '']
        if ch.get('dir') is None:
            secs = [(n, t, p) for n, t in headings(p) if n.count('.') == 1]
        else:
            d = chapter_dir(part, ch)
            secs = []
            for f in ch['files']:
                fp = f'{d}/{f["file"]}'
                secs += [(n, t, fp) for n, t in headings(fp) if n.count('.') == 1]
        if secs:
            lines.append(' · '.join(f'[{n}. {t}]({rel(fp, part["readme"])}#s{n})'
                                    for n, t, fp in secs))
            lines.append('')
    return '\n'.join(lines).rstrip('\n') + '\n'


def root_map(st):
    rows = ['| Часть | Главы |', '| --- | --- |']
    for part in st['parts']:
        chs = ' · '.join(f"[{c['num']}. {c['short']}]({c['path']})" for c in part['chapters'])
        rows.append(f"| [{part['num']}. {part['title']}]({part['readme']}) | {chs} |")
    return '\n'.join(rows)


# --- главное --------------------------------------------------------------------

def main():
    check = '--check' in sys.argv
    st = yaml.safe_load(rd('tools/структура.yaml'))
    docs = build(st)
    new = {}

    for i, d in enumerate(docs):
        prev = docs[i - 1] if i else None
        nxt = docs[i + 1] if i + 1 < len(docs) else None
        t = rd(d.path)
        t = put_block(t, 'toc', chapter_toc(d, docs), after_h1)
        new[d.path] = set_nav(t, nav_top(d, prev, nxt), nav_end(d, prev, nxt))

    for part in st['parts']:
        if part['own']:
            continue
        first = next(d for d in docs if d.part is part)
        prev = docs[docs.index(first) - 1] if docs.index(first) else None
        top = f"[Справочник]({rel(TOP, part['readme'])})"
        nxt = f"[{first.label()} →]({rel(first.path, part['readme'])})"
        body = part_readme(part, st)
        old = rd(part['readme']) if os.path.exists(os.path.join(ROOT, part['readme'])) else ''
        cite = old[old.find('<!-- cite -->'):] if '<!-- cite -->' in old else ''
        t = body + ('\n' + cite if cite else '')
        new[part['readme']] = set_nav(t, f'{top} · {nxt}', None)

    for pg in st.get('pages', []):
        p = pg['file']
        t = rd(p)
        new[p] = set_nav(t, f"[Справочник]({TOP}) › **{pg['title']}**", None)

    t = rd(TOP)
    if '<!-- map -->' in t:
        new[TOP] = put_block(t, 'map', root_map(st), lambda s: 0)

    changed = []
    for p, t in new.items():
        full = os.path.join(ROOT, p)
        old = open(full, encoding='utf-8').read() if os.path.exists(full) else None
        if t != old:
            changed.append(p)
            if not check:
                with open(full, 'w', encoding='utf-8') as f:
                    f.write(t)
    print(('изменились бы' if check else 'изменено') + f' файлов: {len(changed)}')
    for p in changed if check else []:
        print('  ' + p)
    sys.exit(1 if check and changed else 0)


if __name__ == '__main__':
    main()
