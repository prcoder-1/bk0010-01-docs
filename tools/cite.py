#!/usr/bin/env python3
"""Кликабельные метки источников и записи реестра расхождений.

Запуск:  python3 tools/cite.py [--check]

Автор пишет метку как обычно — [З], [РСП § 9], [З; ВМ1], [✓ ПЗУ]. Скрипт:
  * превращает каждую известную метку вне кода в ссылку `[\\[З\\]][З]` на запись
    в гл. 24 и дописывает в конец файла блок определений ссылок;
  * ставит якоря `src-…` у записей гл. 24 и обновляет у них строку «Где использовано»;
  * ставит якоря `r-…` у записей реестра (гл. 25) и превращает ссылки
    «[гл. 25](…#s25), И11» и «[И11](…#s25)» в прямые ссылки на запись.
Повторный прогон ничего не меняет. С --check файлы не пишутся; код 1, если
что-то изменилось бы или найдены неизвестные метки и коды.
"""
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIB = 'ч11-справка/24-источники.md'
REG = 'ч11-справка/25-реестр-расхождений.md'
SKIP_DIRS = ('источники', 'tools')
SKIP_FILES = {'СООТВЕТСТВИЕ-НОМЕРОВ.md'}

# Пометки проверки ведут на методику (§24.2)
MARKS = {'✓ ПЗУ': 's24.2', '✓ ПО': 'chk-po', '✓ эмулятор': 'chk-emu'}
MARK_DEFAULT = 's24.2'

TR = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
              'a b v g d e e zh z i y k l m n o p r s t u f kh ts ch sh shch _ y _ e yu ya'.split()))


def slug(tag):
    s = ''.join(TR.get(c, c) for c in tag.lower()).replace('_', '')
    s = re.sub(r'[^a-z0-9]+', '-', s).strip('-')
    return s


def md_files():
    out = []
    for d, dirs, names in os.walk(ROOT):
        rel = os.path.relpath(d, ROOT)
        top = rel.split(os.sep)[0]
        if rel != '.' and (top.startswith(('.', '_')) or top in SKIP_DIRS):
            dirs[:] = []
            continue
        for n in names:
            p = os.path.normpath(os.path.join(rel, n))
            if n.endswith('.md') and p not in SKIP_FILES:
                out.append(p)
    return sorted(out)


def relpath(target, frm):
    r = os.path.relpath(target, os.path.dirname(frm) or '.')
    return '' if r == os.path.basename(frm) and target == frm else r


# --- защита кода, комментариев и готовых ссылок --------------------------------

PROTECT = re.compile(
    r'```.*?```'                                   # блок кода
    r'|<!--.*?-->'                                 # комментарий
    r'|`[^`\n]*`'                                  # код в строке
    r'|\[\\\[[^\]\n]*?\\\]\]\[[^\]\n]*\]'          # уже сделанная метка [\[З\]][З]
    r'|!?\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\([^)\s]*\)'  # ссылка, в тексте — вложенные []
    , re.S)
# заголовок записи гл. 24 — сама цель ссылки
ENTRY_HEAD = re.compile(r'^\* (?:<a id="[^"]*"></a>)*\*\*\[[^\]]+\]\*\*(?:, \*\*\[[^\]]+\]\*\*)*', re.M)


def protect(text, bib=False):
    saved = []

    def keep(m):
        saved.append(m.group(0))
        return f'\x00{len(saved) - 1}\x00'
    text = PROTECT.sub(keep, text)
    if bib:
        text = ENTRY_HEAD.sub(keep, text)
    return text, saved


def restore(text, saved):
    return re.sub(r'\x00(\d+)\x00', lambda m: saved[int(m.group(1))], text)


# --- библиография ---------------------------------------------------------------

ENTRY = re.compile(r'^\* ((?:<a id="[^"]*"></a>)*)((?:\*\*\[[^\]]+\]\*\*)(?:, \*\*\[[^\]]+\]\*\*)*)', re.M)


def bib_tags(text):
    tags = []
    for m in ENTRY.finditer(text):
        tags += re.findall(r'\*\*\[([^\]]+)\]\*\*', m.group(2))
    return tags


def head_of(part, known):
    if part in known:
        return part
    h = re.split(r'[ ,]', part, maxsplit=1)[0]
    return h if h in known else None


def label_of(part, known):
    """Метка-определение для части группы или None, если часть неизвестна."""
    if part.startswith('✓'):
        return part if part in MARKS else '✓'
    return head_of(part, known)


TAG = re.compile(r'(?<![\]!\\\w])\[([^\[\]\n\x00]+)\](?![(\[])')


def cite_text(text, known, unknown, fname):
    body, saved = protect(text, fname == BIB)
    used = set()

    def conv(m):
        if body[m.end():m.end() + 1] == ':' and (m.start() == 0 or body[m.start() - 1] == '\n'):
            return m.group(0)  # определение ссылки
        parts = [p.strip() for p in m.group(1).split(';')]
        labels = [label_of(p, known) for p in parts]
        if not all(labels):
            if any(labels):
                unknown[fname].add(m.group(1))
            return m.group(0)
        out = []
        for p, lab in zip(parts, labels):
            used.add(lab)
            out.append(f'[\\[{p}\\]][{lab}]')
        return '; '.join(out)
    body = TAG.sub(conv, body)
    text = restore(body, saved)
    # метки, уже превращённые в ссылки при прошлых прогонах
    for m in re.finditer(r'\[\\\[[^\]\n]*?\\\]\]\[([^\]\n]*)\]', text):
        used.add(m.group(1))
    return text, used


def defs_block(used, fname, known):
    if not used:
        return ''
    bib = relpath(BIB, fname)
    lines = []
    for lab in sorted(used, key=lambda x: (x.startswith('✓'), x)):
        if lab.startswith('✓'):
            anchor = MARKS.get(lab, MARK_DEFAULT)
        else:
            anchor = 'src-' + slug(lab)
        lines.append(f'[{lab}]: {bib}#{anchor}')
    return '<!-- cite -->\n' + '\n'.join(lines) + '\n<!-- /cite -->\n'


DEFS = re.compile(r'\n*<!-- cite -->\n.*?<!-- /cite -->\n?', re.S)


# --- где использовано -----------------------------------------------------------

SEC = re.compile(r'^<a id="s([\d.]+)"></a>$', re.M)
USES = re.compile(r'\[\\\[[^\]\n]*?\\\]\]\[([^\]\n]*)\]')


def usage(texts, homes):
    use = defaultdict(set)
    for f, t in texts.items():
        if f in (BIB,) or not SEC.search(t):
            continue
        pos = [(m.start(), m.group(1)) for m in SEC.finditer(t)]
        for m in USES.finditer(t):
            sec = None
            for p, s in pos:
                if p > m.start():
                    break
                sec = s
            if sec:
                use[m.group(1)].add('.'.join(sec.split('.')[:2]))
    return use


def nkey(s):
    return [int(x) for x in s.split('.')]


def used_line(secs, homes):
    def link(num, text):
        return f'[{text}]({relpath(homes[num], BIB)}#s{num})'
    by_ch = defaultdict(list)
    for s in sorted(secs, key=nkey):
        by_ch[s.split('.')[0]].append(s)
    chs = sorted(by_ch, key=int)
    if len(secs) > 12:
        return 'гл. ' + ', '.join(link(c, c) for c in chs)
    out = []
    for c in chs:
        ss = [s for s in by_ch[c] if s != c]
        if ss:
            out.append(', '.join(link(s, '§' + s) for s in ss))
        else:
            out.append(link(c, 'гл. ' + c))
    return '; '.join(out)


def update_bib(text, use, homes):
    lines = text.split('\n')
    out, i = [], 0
    while i < len(lines):
        m = ENTRY.match(lines[i])
        if not m:
            out.append(lines[i]); i += 1
            continue
        tags = re.findall(r'\*\*\[([^\]]+)\]\*\*', m.group(2))
        anchors = ''.join(f'<a id="src-{slug(t)}"></a>' for t in tags)
        out.append(f'* {anchors}{m.group(2)}' + lines[i][m.end():])
        i += 1
        # тело записи — до следующей записи, заголовка или текста без отступа
        body = []
        while i < len(lines) and not ENTRY.match(lines[i]) and \
                (lines[i] == '' or lines[i].startswith('  ')):
            body.append(lines[i]); i += 1
        while body and body[-1] == '':
            body.pop(); i -= 1
        body = [b for b in body if not b.startswith('  *Где использовано:*')]
        while body and body[-1] == '':
            body.pop()
        secs = set().union(*(use.get(t, set()) for t in tags))
        if secs:
            body += ['', '  *Где использовано:* ' + used_line(secs, homes)]
        out += body
    return '\n'.join(out)


# --- реестр ---------------------------------------------------------------------

CODE = r'~~[А-Я]\d+~~|[А-Я]\d+'
TR_CODE = dict(zip('АБВГДЕЖИКНПСТ', 'a b v g d e zh i k n p s t'.split()))


def rslug(code):
    code = code.strip('~')
    return 'r-' + TR_CODE[code[0]] + code[1:]


def update_reg(text):
    out, zone = [], None
    codes = set()
    for l in text.split('\n'):
        if l.startswith('## '):
            zone = 'open' if l.startswith('## Открытые') else 'rec'
        m = re.match(rf'^\| (?:<a id="[^"]*"></a>|\[)?({CODE})(?:\]\(#[^)]*\))? \|', l)
        if m and zone == 'rec':
            c = m.group(1)
            codes.add(c.strip('~'))
            l = f'| <a id="{rslug(c)}"></a>{c} |' + l[m.end():]
        elif m and zone == 'open':
            c = m.group(1)
            l = f'| [{c}](#{rslug(c)}) |' + l[m.end():]
        out.append(l)
    return '\n'.join(out), codes


REG_LIST = re.compile(
    r'\[гл\. 25\]\(([^)#\s]*)#s25\), (уточняет запись |запись )?'
    rf'((?:{CODE})(?:(?:, | и )(?:{CODE}))*)')
REG_ONE = re.compile(rf'\[({CODE})\]\(([^)#\s]*)#s25\)')


def link_reg(text, codes, bad, fname):
    def one(code, path, txt=None):
        if code.strip('~') not in codes:
            bad[fname].add(code)
        return f'[{txt or code}]({path}#{rslug(code)})'

    def lst(m):
        path, pre, seq = m.group(1), m.group(2) or '', m.group(3)
        items = re.split(r'(, | и )', seq)
        res = []
        for k, it in enumerate(items):
            if k % 2:
                res.append(it)
            elif k == 0:
                res.append(one(it, path, ('запись реестра ' if pre else 'реестр, ') + it))
            else:
                res.append(one(it, path))
        return (pre.replace('запись ', '') if pre else '') + ''.join(res)
    saved = []

    def keep(m):
        saved.append(m.group(0))
        return f'\x00{len(saved) - 1}\x00'
    body = CODE_ONLY.sub(keep, text)
    body = REG_LIST.sub(lst, body)
    body = REG_ONE.sub(lambda m: one(m.group(1), m.group(2)), body)
    return restore(body, saved)


CODE_ONLY = re.compile(r'```.*?```|<!--.*?-->|`[^`\n]*`', re.S)


# --- главное --------------------------------------------------------------------

def main():
    check = '--check' in sys.argv
    files = md_files()
    texts = {f: open(os.path.join(ROOT, f), encoding='utf-8').read() for f in files}
    orig = dict(texts)

    known = set(bib_tags(texts[BIB]))
    clash = defaultdict(set)
    for t in known:
        clash[slug(t)].add(t)
        clash['~' + t.lower()].add(t)  # метки ссылок сравниваются без учёта регистра
    problems = [f'совпадают якоря или метки: {sorted(v)}' for v in clash.values() if len(v) > 1]

    texts[REG], codes = update_reg(texts[REG])

    unknown, bad = defaultdict(set), defaultdict(set)
    for f in files:
        t = DEFS.sub('\n', texts[f]).rstrip('\n') + '\n'
        t = link_reg(t, codes, bad, f)
        t, used = cite_text(t, known, unknown, f)
        block = defs_block(used, f, known)
        texts[f] = t + ('\n' + block if block else '')

    homes = {}
    for f, t in texts.items():
        for m in SEC.finditer(t):
            homes.setdefault(m.group(1), f)
    use = usage(texts, homes)
    texts[BIB] = update_bib(texts[BIB], use, homes)
    alpha = ' · '.join(f'[\\[{x}\\]](#src-{slug(x)})' for x in sorted(known, key=lambda s: (s[0].isascii(), s.lower())))
    texts[BIB] = re.sub(r'<!-- tags -->\n.*?<!-- /tags -->',
                        lambda m: f'<!-- tags -->\n**Все метки по алфавиту:** {alpha}\n<!-- /tags -->',
                        texts[BIB], flags=re.S)

    for f, s in sorted(unknown.items()):
        problems.append(f'{f}: группы с неизвестной меткой: {sorted(s)}')
    for f, s in sorted(bad.items()):
        problems.append(f'{f}: нет такой записи реестра: {sorted(s)}')
    unused = sorted(t for t in known if t not in use)
    if unused:
        problems.append(f'метки без употреблений: {unused}')

    changed = [f for f in files if texts[f] != orig[f]]
    if not check:
        for f in changed:
            with open(os.path.join(ROOT, f), 'w', encoding='utf-8') as fh:
                fh.write(texts[f])
    print(('изменились бы' if check else 'изменено') + f' файлов: {len(changed)}')
    for p in problems:
        print('  ' + p)
    sys.exit(1 if problems or (check and changed) else 0)


if __name__ == '__main__':
    main()
