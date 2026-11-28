#!/usr/bin/env python3
"""Миграция справочника на структуру tools/структура.yaml по плану tools/миграция.yaml.

  python3 tools/migrate.py OUT        — копия рабочего дерева в OUT, миграция в ней, отчёт OUT/_отчёт.txt
  python3 tools/migrate.py --apply    — миграция прямо в репозитории (старые файлы удаляются)

Номер раздела в новом дереве определяется только положением раздела в плане;
подразделы сохраняют порядок и получают номера по месту. Ссылки §, ссылки на файлы
и диапазоны «§A–B» переписываются по получившейся таблице, она же пишется
в tools/нумерация.tsv и СООТВЕТСТВИЕ-НОМЕРОВ.md.
"""
import os
import re
import shutil
import subprocess
import sys

import yaml

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUMHEAD = re.compile(r'^(#{1,6}) (\d+(?:\.\d+)*)\. (.*)$')
HEADING = re.compile(r'^(#{1,6}) (.*)$')
ANCHOR = re.compile(r'^<a id="s[\d.]+"></a>$')
LINK = re.compile(r'\[([^\]\[]*)\]\(([^)\s]*?)(?:#([^)\s]+))?\)')
TOK = re.compile(r'\[([^\]\[]*)\]\(\x00([SFP]):([^\x00]*)\x00\)')
NTOK = re.compile(r'\x00N:([\d.]+)\x00')
RANGE = re.compile(r'\[(§?)[\d.]+\]\(\x00S:([\d.]+)\x00\)([–-])\[[\d.]+\]\(\x00S:([\d.]+)\x00\)')
DROP_PAREN = re.compile(r'\[([^\]\[]+)\]\(([^)\s#]+)\) \((\[§[^\]\[]*\]\([^)\s]+\))\)')
DROP_COMMA = re.compile(r'\[([^\]\[]+)\]\(([^)\s#]+)\), (?=\[§)')
OLD_DIRS = {'периферия': 'ч08-периферия/README.md', 'ДОС': 'ч10-ДОС/21-обзор-и-форматы.md',
            'схемотехника': 'ч06-схемотехника/README.md'}


def load(p):
    return yaml.safe_load(open(os.path.join(SRC, 'tools', p), encoding='utf-8'))


def old_files(root):
    out = [f for f in os.listdir(root) if re.match(r'\d\d-.*\.md$', f)]
    for d in OLD_DIRS:
        out += [d + '/' + f for f in os.listdir(os.path.join(root, d)) if f.endswith('.md')]
    return sorted(out)


class Sec:
    def __init__(s, num, file, level, title):
        s.num, s.file, s.level, s.title = num, file, level, title
        s.body, s.kids = [], []


def is_pathtext(text, path):
    t = text.strip('`').rstrip('/')
    p = path.rstrip('/')
    return t == p or os.path.basename(t) == os.path.basename(p)


class Migration:
    def __init__(s, root):
        s.root = root
        s.plan = load('миграция.yaml')
        s.struct = load('структура.yaml')
        s.old = old_files(root)
        s.secs, s.top, s.pre = {}, {}, {}
        s.MAP, s.NEWFILE, s.INFO, s.out = {}, {}, {}, {}
        s.report, s.orphans = [], []

    # ---------- разбор старого корпуса ----------

    def tokenize(s, l, f):
        if f == '13-периферия.md':
            l = re.sub(r'^\| (13\.\d+) \|', lambda m: '| \x00N:%s\x00 |' % m.group(1), l)
        l = DROP_PAREN.sub(lambda m: m.group(3) if is_pathtext(m.group(1), m.group(2)) else m.group(0), l)
        l = DROP_COMMA.sub(lambda m: '' if is_pathtext(m.group(1), m.group(2)) else m.group(0), l)

        def rep(m):
            text, path, frag = m.groups()
            if path.startswith(('http:', 'https:', 'mailto:')):
                return m.group(0)
            if frag and re.fullmatch(r's[\d.]+', frag):
                return '[%s](\x00S:%s\x00)' % (text, frag[1:])
            ab = os.path.normpath(os.path.join(os.path.dirname(f), path)) if path else f
            if ab in s.old or ab.rstrip('/') in OLD_DIRS:
                return '[%s](\x00F:%s\x00)' % (text, ab)
            return '[%s](\x00P:%s%s\x00)' % (text, ab, '#' + frag if frag else '')
        return LINK.sub(rep, l)

    def parse(s, f, links_only=False):
        lines = open(os.path.join(s.root, f), encoding='utf-8').read().split('\n')
        pre, top, stack, code = [], [], [], False
        for i, l in enumerate(lines):
            cur = stack[-1].body if stack else pre
            if l.startswith('```'):
                code = not code
                cur.append(l)
                continue
            if not code and not links_only:
                if ANCHOR.match(l):
                    num = l[len('<a id="s'):-len('"></a>')]
                    nxt = next((x for x in lines[i + 1:] if x.strip()), '')
                    m = NUMHEAD.match(nxt)
                    if not (m and m.group(2) == num):
                        s.orphans.append(num)
                        cur.append('\x00A:%s\x00' % num)
                    continue
                m = NUMHEAD.match(l)
                if m:
                    x = Sec(m.group(2), f, len(m.group(1)), m.group(3))
                    while stack and not x.num.startswith(stack[-1].num + '.'):
                        stack.pop()
                    stub = [f, x.num] in s.plan.get('drop_stubs', [])
                    if not stub:
                        (stack[-1].kids if stack else top).append(x)
                        assert x.num not in s.secs, 'раздел %s дважды' % x.num
                        s.secs[x.num] = x
                    else:
                        s.report.append('заглушка выброшена: %s §%s' % (f, x.num))
                    stack.append(x)
                    continue
            cur.append(s.tokenize(l, f) if not code else l)
        s.pre[f], s.top[f] = pre, top

    def root_of(s, f):
        r = [x for x in s.top[f] if '.' not in x.num]
        assert len(r) == 1, 'у %s нет корня главы' % f
        return r[0]

    # ---------- сборка нового дерева ----------

    def files_in_order(s):
        out = []
        for part in s.struct['parts']:
            for ch in part['chapters']:
                n = ch['num']
                if 'file' in ch:
                    out.append(dict(path=part['dir'] + '/' + ch['file'], ch=n, kind='chapter',
                                    title=ch['title'], short=ch['short']))
                else:
                    d = part['dir'] + ('' if ch['dir'] == '.' else '/' + ch['dir'])
                    out.append(dict(path=d + '/README.md', ch=n, kind='chapter',
                                    title=ch['title'], short=ch['short']))
                    for fl in ch['files']:
                        out.append(dict(path=d + '/' + fl['file'], ch=n, kind='section',
                                        title=fl.get('title'), short=fl['short']))
        for p in s.struct['pages']:
            out.append(dict(path=p['file'], ch=None, kind='page', title=p['title'], short=p['title']))
        return out

    @staticmethod
    def shift(lines, d):
        out, code = [], False
        for l in lines:
            if l.startswith('```'):
                code = not code
            m = None if code else HEADING.match(l)
            if m and d:
                lv = max(1, min(6, len(m.group(1)) + d))
                l = '#' * lv + ' ' + m.group(2)
            out.append(l)
        return out

    @staticmethod
    def trim(lines):
        a, b = 0, len(lines)
        while a < b and lines[a].strip() == '':
            a += 1
        while b > a and lines[b - 1].strip() == '':
            b -= 1
        return lines[a:b]

    @staticmethod
    def split(lines, level):
        """Текст до первого ненумерованного заголовка уровня level и куски по таким заголовкам."""
        head, chunks, code = [], [], False
        for l in lines:
            if l.startswith('```'):
                code = not code
            m = None if code else HEADING.match(l)
            if m and len(m.group(1)) == level:
                chunks.append((m.group(2), []))
                continue
            (chunks[-1][1] if chunks else head).append(l)
        return head, chunks

    def put(s, old, new, path):
        assert old not in s.MAP, 'раздел %s использован дважды' % old
        s.MAP[old] = new
        if not isinstance(new, tuple):
            s.NEWFILE.setdefault(new, path)

    def emit(s, x, num, off, path, out, insert=None, promote=False, append=()):
        s.put(x.num, num, path)
        lvl = num.count('.') + 1 - off
        out += ['', '<a id="s%s"></a>' % num, '', '#' * lvl + ' %s. %s' % (num, x.title)]
        body = list(x.body)
        if insert:
            m = s.secs[insert['section']]
            assert not m.kids
            idx = next(i for i, l in enumerate(body) if l.startswith(insert['before']))
            block = ['#' * (x.level + 1) + ' ' + m.title, ''] + s.shift(s.trim(m.body), x.level + 1 - m.level) + ['']
            body[idx:idx] = block
            s.put(m.num, num, path)
        chunks = []
        if promote:
            body, chunks = s.split(body, x.level + 1)
        body = s.trim(s.shift(body, lvl - x.level))
        if body:
            out += [''] + body
        k = 0
        for title, lines in chunks:
            k += 1
            cn = '%s.%d' % (num, k)
            out += ['', '<a id="s%s"></a>' % cn, '', '#' * (lvl + 1) + ' %s. %s' % (cn, title)]
            b = s.trim(s.shift(lines, lvl + 1 - (x.level + 1)))
            if b:
                out += [''] + b
        for kid in x.kids:
            k += 1
            s.emit(kid, '%s.%d' % (num, k), off, path, out)
        for a in append:
            k += 1
            s.emit(s.secs[a], '%s.%d' % (num, k), off, path, out)

    def build(s):
        for f in s.old:
            s.parse(f)
        s.links_only = {}
        for f in s.plan.get('links_only', []):
            s.parse_links(f)
        for d in ('источники',):
            for n in sorted(os.listdir(os.path.join(s.root, d))):
                if n.endswith('.md'):
                    s.parse_links(d + '/' + n)
        cnt = {}
        for fi in s.files_in_order():
            path, ch = fi['path'], fi['ch']
            s.INFO[path] = fi
            spec = s.plan['files'][path]
            out = []
            promote_of = [it['promote_of'] for it in spec.get('items', []) if isinstance(it, dict) and 'promote_of' in it]
            if fi['kind'] == 'page':
                out += ['# ' + fi['title']]
                for it in spec['items']:
                    x = s.secs[it['unnumbered']]
                    assert not x.kids
                    out += ['', '<a id="%s"></a>' % it['anchor'], '', '## ' + x.title, '']
                    out += s.trim(s.shift(x.body, 2 - x.level))
                    s.put(x.num, ('page', path, it['anchor'], it['name']), path)
                s.out[path] = out
                continue
            if fi['kind'] == 'chapter':
                off = 0
                s.NEWFILE[str(ch)] = path
                out += ['<a id="s%d"></a>' % ch, '', '# %d. %s' % (ch, fi['title'])]
                intro = spec.get('intro')
                if intro and 'root' in intro:
                    r = s.root_of(intro['root'])
                    if r.num not in s.MAP:
                        s.put(r.num, str(ch), path)
                    body = s.shift(r.body, 1 - r.level)
                elif intro and 'section' in intro:
                    x = s.secs[intro['section']]
                    s.put(x.num, str(ch), path)
                    b = s.split(x.body, x.level + 1)[0] if x.num in promote_of else x.body
                    body = s.shift(b, 1 - x.level)
                elif 'intro_text' in spec:
                    body = [spec['intro_text']]
                else:
                    body = []
                body = s.trim(body)
                if body:
                    out += [''] + body
            else:
                off = 0 if fi['title'] else 1
                if fi['title']:
                    out += ['# ' + fi['title']]
                    if spec.get('preamble'):
                        p = s.trim(s.pre[spec['preamble']])
                        assert p and p[0].startswith('# ')
                        p = s.trim(p[1:])
                        if p:
                            out += [''] + p
            for it in spec.get('items', []):
                if isinstance(it, str):
                    it = {'section': it}
                if 'all' in it:
                    for kid in s.root_of(it['all']).kids:
                        cnt[ch] = cnt.get(ch, 0) + 1
                        s.emit(kid, '%d.%d' % (ch, cnt[ch]), off, path, out)
                elif 'promote_of' in it:
                    x = s.secs[it['promote_of']]
                    for title, lines in s.split(x.body, x.level + 1)[1]:
                        cnt[ch] = cnt.get(ch, 0) + 1
                        num = '%d.%d' % (ch, cnt[ch])
                        lvl = 2 - off
                        out += ['', '<a id="s%s"></a>' % num, '', '#' * lvl + ' %s. %s' % (num, title)]
                        b = s.trim(s.shift(lines, lvl - (x.level + 1)))
                        if b:
                            out += [''] + b
                        s.NEWFILE.setdefault(num, path)
                else:
                    cnt[ch] = cnt.get(ch, 0) + 1
                    s.emit(s.secs[it['section']], '%d.%d' % (ch, cnt[ch]), off, path, out,
                           insert=it.get('insert'), promote=it.get('promote', False),
                           append=it.get('append', ()))
            s.out[path] = out
        for x in s.orphans:
            p = max((k for k in s.MAP if x.startswith(k + '.') and not isinstance(s.MAP[k], tuple)), key=len)
            s.MAP[x] = s.MAP[p] + x[len(p):]
            s.NEWFILE[s.MAP[x]] = s.NEWFILE[s.MAP[p]]
            s.report.append('якорь без заголовка: s%s → s%s' % (x, s.MAP[x]))
        missing = sorted(set(s.secs) - set(s.MAP), key=numkey)
        assert not missing, 'разделы без места в новом дереве: %s' % missing

    def parse_links(s, f):
        lines = open(os.path.join(s.root, f), encoding='utf-8').read().split('\n')
        out, code = [], False
        for l in lines:
            if l.startswith('```'):
                code = not code
                out.append(l)
                continue
            out.append(l if code else s.tokenize(l, f))
        s.links_only[f] = out

    # ---------- разрешение ссылок ----------

    def newpath_of_old(s, ab):
        ab = ab.rstrip('/')
        if ab in OLD_DIRS:
            return OLD_DIRS[ab]
        first = s.top[ab][0]
        v = s.MAP[first.num]
        return v[1] if isinstance(v, tuple) else s.NEWFILE[v]

    def readable(s, path, before):
        fi = s.INFO.get(path)
        if not fi:
            return None
        if fi['kind'] == 'chapter':
            pre = '' if re.search(r'глав\w*\s*$', before) else 'гл. '
            return '%s%d «%s»' % (pre, fi['ch'], fi['short'])
        if fi['kind'] == 'page':
            return '«%s»' % fi['title']
        nums = [n for n, p in s.NEWFILE.items() if p == path and n.count('.') == 1]
        if len(nums) == 1 and not fi['title']:
            return '§%s «%s»' % (nums[0], fi['short'])
        return '«%s»' % fi['short']

    def expand_range(s, m, where):
        a, b = m.group(2), m.group(4)
        pa, pb = a.rpartition('.'), b.rpartition('.')
        if pa[0] != pb[0] or not pa[0] or int(pa[2]) > int(pb[2]):
            s.report.append('диапазон не разобран: %s: %s' % (where, m.group(0)))
            return m.group(0)
        olds = ['%s.%d' % (pa[0], k) for k in range(int(pa[2]), int(pb[2]) + 1)]
        news = [s.MAP[o] for o in olds]
        if any(isinstance(n, tuple) for n in news):
            return m.group(0)
        par = {n.rpartition('.')[0] for n in news}
        idx = [int(n.rpartition('.')[2]) for n in news]
        if len(par) == 1 and idx == list(range(idx[0], idx[0] + len(idx))):
            return m.group(0)
        inv = dict(zip(news, olds))
        srt = sorted(news, key=numkey)
        runs = []
        for n in srt:
            p, _, k = n.rpartition('.')
            if runs and runs[-1][-1].rpartition('.')[0] == p and int(runs[-1][-1].rpartition('.')[2]) + 1 == int(k):
                runs[-1].append(n)
            else:
                runs.append([n])
        parts = []
        for i, r in enumerate(runs):
            t1 = ('§' if i == 0 else '') + inv[r[0]]
            x = '[%s](\x00S:%s\x00)' % (t1, inv[r[0]])
            if len(r) > 1:
                x += '–[%s](\x00S:%s\x00)' % (inv[r[-1]], inv[r[-1]])
            parts.append(x)
        s.report.append('диапазон развёрнут: %s: %s → %s' % (where, ' '.join(olds[:1] + olds[-1:]), ', '.join(srt)))
        return ', '.join(parts)

    def resolve(s, lines, path):
        d = os.path.dirname(path) or '.'

        def rel(t):
            return os.path.relpath(t, d)
        out, code = [], False
        for i, l in enumerate(lines):
            if l.startswith('```'):
                code = not code
            if code or '\x00' not in l:
                out.append(l)
                continue
            where = '%s:%d' % (path, i + 1)
            if l.startswith('\x00A:'):
                out.append('<a id="s%s"></a>' % s.MAP[l[3:-1]])
                continue
            l = RANGE.sub(lambda m: s.expand_range(m, where), l)
            l = NTOK.sub(lambda m: s.MAP[m.group(1)], l)

            def rep(m):
                text, kind, val = m.groups()
                before = m.string[:m.start()]
                if kind == 'S':
                    new = s.MAP[val]
                    if isinstance(new, tuple):
                        _, p, anc, name = new
                        href = ('' if p == path else rel(p)) + '#' + anc
                        if text in ('§' + val, val):
                            text = name
                        return '[%s](%s)' % (text, href)
                    p = s.NEWFILE[new]
                    href = ('' if p == path else rel(p)) + '#s' + new
                    chap = '.' not in new
                    if text == '§' + val:
                        text = (new if re.search(r'глав\w*\s*$', before) else 'гл. ' + new) if chap else '§' + new
                    elif text == val:
                        text = new
                    elif re.search(r'\d+\.\d+', text):
                        s.report.append('текст ссылки с номером: %s: [%s] → §%s' % (where, text, new))
                    return '[%s](%s)' % (text, href)
                if kind == 'F':
                    p = s.newpath_of_old(val)
                    if is_pathtext(text, os.path.basename(val)) or is_pathtext(text, val):
                        r = s.readable(p, before)
                        if r:
                            text = r
                    return '[%s](%s)' % (text, rel(p))
                pth, _, frag = val.partition('#')
                return '[%s](%s%s)' % (text, rel(pth), '#' + frag if frag else '')
            out.append(TOK.sub(rep, l))
        return out

    # ---------- отчёт ----------

    PROSE = re.compile(r'[Гг]лав[а-яё]*\s+\d+|[Чч]аст[ьи]\s+[IVX]+|`(?:периферия|ДОС|схемотехника)/|'
                       r'\b\d\d-[а-яёА-ЯЁA-Za-z-]+\.md\b|Продолжение главы|§21\.5')

    def prose_report(s, path, lines):
        code = False
        for i, l in enumerate(lines):
            if l.startswith('```'):
                code = not code
            if code:
                continue
            bare = LINK.sub(lambda m: '⟨%s⟩' % m.group(1), l)
            for m in s.PROSE.finditer(bare):
                s.report.append('проза: %s:%d: …%s…' % (path, i + 1, bare[max(0, m.start() - 50):m.end() + 30]))

    def apply_prose(s, files):
        """Все замены ищутся в исходном тексте файла и применяются разом."""
        by = {}
        for path, a, b in s.plan.get('prose') or []:
            by.setdefault(path, []).append((a, b))
        for path, reps in by.items():
            t = '\n'.join(files[path])
            spans = []
            for a, b in reps:
                n = t.count(a)
                if n != 1:
                    raise SystemExit('правка прозы в %s: «%s» встречается %d раз' % (path, a, n))
                i = t.index(a)
                spans.append((i, i + len(a), b))
            spans.sort()
            out, pos = [], 0
            for i, j, b in spans:
                assert i >= pos, 'правки прозы перекрываются в %s' % path
                out += [t[pos:i], b]
                pos = j
            files[path] = (''.join(out) + t[pos:]).split('\n')

    def write(s, dest):
        files = {}
        for path, lines in s.out.items():
            files[path] = s.resolve(lines, path)
        for f, lines in s.links_only.items():
            files[f] = s.resolve(lines, f)
        s.apply_prose(files)
        for path, lines in files.items():
            s.prose_report(path, lines)
        for f in s.old:
            os.remove(os.path.join(dest, f))
        for d in OLD_DIRS:
            if os.path.isdir(os.path.join(dest, d)) and not os.listdir(os.path.join(dest, d)):
                os.rmdir(os.path.join(dest, d))
        for path, lines in files.items():
            full = os.path.join(dest, path)
            os.makedirs(os.path.dirname(full) or '.', exist_ok=True)
            text = '\n'.join(lines).rstrip('\n') + '\n'
            open(full, 'w', encoding='utf-8').write(text)
        s.write_map(dest)

    def write_map(s, dest):
        rows = []
        for old in sorted(s.MAP, key=numkey):
            if old in s.orphans:
                continue
            new = s.MAP[old]
            if isinstance(new, tuple):
                rows.append((old, '—', s.secs[old].file, new[1] + '#' + new[2]))
            else:
                rows.append((old, new, s.secs[old].file, s.NEWFILE[new]))
        with open(os.path.join(dest, 'tools', 'нумерация.tsv'), 'w', encoding='utf-8') as fo:
            fo.write('# старый §\tновый §\tстарый файл\tновый файл\n')
            for r in rows:
                fo.write('\t'.join(r) + '\n')
        md = ['# Соответствие старой и новой нумерации', '',
              'В ноябре 2026 г. справочник перестроен: главы собраны в части (каталоги `ч01`…`ч11`),',
              'разделы перенумерованы. Здесь — куда переехал каждый раздел прежней нумерации.',
              'Машиночитаемая таблица — [tools/нумерация.tsv](tools/нумерация.tsv).', '']
        cur = None
        for old, new, of, nf in rows:
            ch = old.split('.')[0]
            if ch != cur:
                cur = ch
                md += ['', '## Бывшая глава %s' % ch, '', '| Было | Стало | Прежний файл |', '| --- | --- | --- |']
            if new == '—':
                v = s.MAP[old]
                tgt = '[%s](%s#%s)' % (v[3].strip('«»'), v[1], v[2])
            else:
                tgt = '[%s](%s#s%s)' % (('гл. ' + new) if '.' not in new else '§' + new, nf, new)
            md.append('| %s | %s | `%s` |' % (('гл. ' + old) if '.' not in old else old, tgt, of))
        open(os.path.join(dest, 'СООТВЕТСТВИЕ-НОМЕРОВ.md'), 'w', encoding='utf-8').write('\n'.join(md) + '\n')


def numkey(n):
    return [int(x) for x in n.split('.')]


def rewrite_make_sources(path, MAP, dest):
    t = open(path, encoding='utf-8').read()

    def rep(m):
        v = MAP.get(m.group(1))
        return '§' + v if isinstance(v, str) else m.group(0)
    t = re.sub(r'§(\d+(?:\.\d+)*)', rep, t)
    t = t.replace("'21-реестр-расхождений.md'", "'ч11-справка/25-реестр-расхождений.md'")
    t = t.replace('#s21.5', '#s25')
    a = "'[§%s](%s#s%s)' % (m.group(1), ANCH[m.group(1)], m.group(1))"
    b = "'[%s%s](%s#s%s)' % ('§' if '.' in m.group(1) else 'гл. ', m.group(1), ANCH[m.group(1)], m.group(1))"
    assert a in t
    t = t.replace(a, b)
    t = t.replace('../21-источники-и-соглашения.md#s21.1', '../ч11-справка/24-источники.md#s24.1')
    open(dest, 'w', encoding='utf-8').write(t)


def main():
    apply = '--apply' in sys.argv
    if apply:
        dest = SRC
    else:
        dest = os.path.abspath(sys.argv[1])
        if os.path.exists(dest):
            shutil.rmtree(dest)
        shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns('.git'))
    mg = Migration(dest)
    mg.build()
    mg.write(dest)
    ms = os.environ.get('MAKE_SOURCES', '')  # генератор источников/ из архива narod
    if ms:
        rewrite_make_sources(ms, mg.MAP, ms if apply else os.path.join(dest, '_make_sources.py'))
    rep = os.path.join(dest, 'tools' if apply else '.', '_отчёт-миграции.txt')
    open(rep, 'w', encoding='utf-8').write('\n'.join(mg.report) + '\n')
    print('разделов: %d, новых файлов: %d, строк отчёта: %d → %s' % (len(mg.MAP), len(mg.out), len(mg.report), rep))


if __name__ == '__main__':
    main()
