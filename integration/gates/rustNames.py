#!/usr/bin/env python3
"""Check migrated Rust names or convert remaining first-party snake_case tokens to PascalCase.

Usage: rustNames.py <root>... --check
       rustNames.py <root>... [--declare=<root>] [--write] [--report=FILE]

Every snake_case identifier token is renamed unless its position shows it is declared
elsewhere: a method call whose name no first-party function declares, a path rooted in a
foreign crate or type, a name imported from a foreign path, a function implementing a
foreign trait, an attribute, or a macro name. Serialized structs keep their wire keys by
an explicit per-field rename. Module files are renamed with their declarations.
"""

import json
import os
import re
import sys

SNAKE = re.compile(r'^_*[a-z][a-z0-9]*(?:_+[a-z0-9]+)+_*$')
KEYWORDS = {'macro_rules'}
FORMAT_MACROS = {
    'format',
    'print',
    'println',
    'eprint',
    'eprintln',
    'write',
    'writeln',
    'panic',
    'assert',
    'assert_eq',
    'assert_ne',
    'debug_assert',
    'debug_assert_eq',
    'debug_assert_ne',
    'format_args',
    'unreachable',
    'todo',
    'unimplemented',
    'bail',
    'anyhow',
    'ensure',
    'info',
    'warn',
    'error',
    'debug',
    'trace',
}
# Fields of foreign struct literals, which no position distinguishes from first-party ones.
FOREIGN = set(json.loads(os.environ.get('CAMEL_FOREIGN', '[]')))
SERDE_PATH_KEYS = {'default', 'with', 'serialize_with', 'deserialize_with', 'skip_serializing_if'}


def Pascal(name):
    lead = len(name) - len(name.lstrip('_'))
    core = name.strip('_')
    trail = len(name) - lead - len(core)
    parts = [part for part in core.split('_') if part]
    out = ''.join(part[0].upper() + part[1:] for part in parts)
    return '_' * lead + out + '_' * trail


def lex(text):
    """Yield (kind, start, end). Kinds: ws, comment, str, char, life, ident, num, punct."""
    i, n = 0, len(text)
    out = []
    while i < n:
        c = text[i]
        if c.isspace():
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            out.append(('ws', i, j))
        elif text.startswith('//', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            out.append(('comment', i, j))
        elif text.startswith('/*', i):
            depth, j = 1, i + 2
            while j < n and depth:
                if text.startswith('/*', j):
                    depth += 1
                    j += 2
                elif text.startswith('*/', j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            out.append(('comment', i, j))
        elif c == '"' or (c in 'bc' and text.startswith('"', i + 1)):
            j = i + (2 if c != '"' else 1)
            while j < n and text[j] != '"':
                j += 2 if text[j] == '\\' else 1
            j += 1
            out.append(('str', i, j))
        elif m := re.compile(r'(?:b|c)?r(#*)"').match(text, i):
            close = '"' + m.group(1)
            j = text.find(close, m.end())
            j = n if j < 0 else j + len(close)
            out.append(('rawstr', i, j))
        elif c == "'" or (c == 'b' and text.startswith("'", i + 1)):
            k = i + (2 if c == 'b' else 1)
            m = re.compile(r"(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F_]+\}|.)|[^\\'])'").match(text, k)
            if m:
                out.append(('char', i, m.end()))
                j = m.end()
            else:
                m = re.compile(r'[A-Za-z_][A-Za-z0-9_]*').match(text, k)
                j = m.end() if m else k
                out.append(('life', i, j))
        elif c.isalpha() or c == '_':
            m = re.compile(r'(?:r#)?[A-Za-z_][A-Za-z0-9_]*').match(text, i)
            j = m.end()
            out.append(('ident', i, j))
        elif c.isdigit():
            m = re.compile(r'[0-9][0-9A-Za-z_]*(?:\.[0-9][0-9A-Za-z_]*)?').match(text, i)
            j = m.end()
            out.append(('num', i, j))
        else:
            j = i + 1
            out.append(('punct', i, j))
        i = j
    return out


class File:
    def __init__(self, path):
        self.path = path
        self.text = open(path, encoding='utf-8').read()
        self.tokens = lex(self.text)
        # Significant tokens only (no whitespace or comments), with their index in tokens.
        self.sig = [k for k, t in enumerate(self.tokens) if t[0] not in ('ws', 'comment')]

    def tok(self, s):
        """Text of the s-th significant token, or '' out of range."""
        if 0 <= s < len(self.sig):
            kind, a, b = self.tokens[self.sig[s]]
            return self.text[a:b]
        return ''

    def kind(self, s):
        return self.tokens[self.sig[s]][0] if 0 <= s < len(self.sig) else ''

    def joined(self, s, a, b):
        """True when significant tokens s and s+1 spell the two-character punctuation a+b."""
        return (
            self.tok(s) == a and self.tok(s + 1) == b and self.tokens[self.sig[s]][2] == self.tokens[self.sig[s + 1]][1]
        )


def collect(files):
    """First-party declarations: traits, types, functions outside foreign impls, fields, modules, macros."""
    traits, types, functions, fields, modules, macros, tests = set(), set(), set(), set(), set(), set(), set()
    for f in files:
        for s in range(len(f.sig)):
            word = f.tok(s)
            if f.kind(s) != 'ident':
                continue
            if word == 'trait' and f.kind(s + 1) == 'ident':
                traits.add(f.tok(s + 1))
                types.add(f.tok(s + 1))
            elif word in ('struct', 'enum', 'union', 'type') and f.kind(s + 1) == 'ident':
                types.add(f.tok(s + 1))
            elif word == 'mod' and f.kind(s + 1) == 'ident':
                modules.add(f.tok(s + 1))
            elif word == 'macro_rules' and f.tok(s + 1) == '!':
                macros.add(f.tok(s + 2))
    for f in files:
        f.foreign = foreignRanges(f, traits)
        f.attrs = attributeRanges(f)
        depthStruct = structBodies(f)
        for s in range(len(f.sig)):
            if f.kind(s) != 'ident' or inside(f.attrs, s):
                continue
            word = f.tok(s)
            if word == 'fn' and f.kind(s + 1) == 'ident' and not inside(f.foreign, s):
                functions.add(f.tok(s + 1))
                start = s
                while f.tok(start - 1) in ('async', 'pub', 'unsafe', 'const'):
                    start -= 1
                if re.search(r'\btest\b', attributesBefore(f, start)):
                    tests.add(f.tok(s + 1))
            elif (
                inside(depthStruct, s)
                and f.tok(s + 1) == ':'
                and not f.joined(s + 1, ':', ':')
                and not f.joined(s - 1, ':', ':')
            ):
                fields.add(word)
    return {
        'traits': traits,
        'types': types,
        'functions': functions,
        'fields': fields,
        'modules': modules,
        'macros': macros,
        'tests': tests,
    }


def inside(ranges, s):
    return any(a <= s < b for a, b in ranges)


def matching(f, s, opener, closer):
    """Index just past the token closing the bracket opened at significant index s."""
    depth = 0
    for k in range(s, len(f.sig)):
        if f.kind(k) != 'punct':
            continue
        word = f.tok(k)
        if word == opener:
            depth += 1
        elif word == closer:
            depth -= 1
            if depth == 0:
                return k + 1
    return len(f.sig)


def foreignRanges(f, traits):
    """Bodies of `impl Trait for Type` blocks whose trait is not first-party."""
    ranges = []
    for s in range(len(f.sig)):
        if f.tok(s) != 'impl' or f.kind(s) != 'ident':
            continue
        angle, k, sawFor, last = 0, s + 1, False, ''
        while k < len(f.sig):
            word = f.tok(k)
            if word == '<':
                angle += 1
            elif word == '>' and not f.joined(k - 1, '-', '>'):
                angle -= 1
            elif word == '{' or word == ';':
                break
            elif word == 'for' and angle <= 0:
                sawFor = True
                break
            elif f.kind(k) == 'ident' and angle <= 0 and word not in ('dyn', 'unsafe', 'const'):
                last = word
            k += 1
        if not sawFor or last in traits:
            continue
        while k < len(f.sig) and f.tok(k) != '{':
            k += 1
        ranges.append((k, matching(f, k, '{', '}')))
    return ranges


def attributeRanges(f):
    ranges = []
    for s in range(len(f.sig)):
        if f.tok(s) == 'cfg' and f.tok(s + 1) == '!' and f.tok(s + 2) == '(':
            ranges.append((s, matching(f, s + 2, '(', ')')))
        if f.tok(s) == '#':
            k = s + 1
            if f.tok(k) == '!':
                k += 1
            if f.tok(k) == '[':
                ranges.append((s, matching(f, k, '[', ']')))
    return ranges


def structBodies(f):
    """Brace bodies of struct declarations and of enum declarations (variants with named fields)."""
    ranges = []
    for s in range(len(f.sig)):
        if f.kind(s) == 'ident' and f.tok(s) in ('struct', 'enum', 'union') and f.kind(s + 1) == 'ident':
            k = s + 2
            while k < len(f.sig) and f.tok(k) not in ('{', ';', '('):
                k += 1
            if f.tok(k) == '{':
                ranges.append((k, matching(f, k, '{', '}')))
    return ranges


def imports(f, firstRoots, modules):
    """Names a file imports from foreign paths, and the token ranges of those use statements."""
    names, ranges, local = set(), [], set()
    s = 0
    while s < len(f.sig):
        if f.tok(s) == 'use' and f.kind(s) == 'ident' and not inside(f.attrs, s):
            end = s
            while end < len(f.sig) and f.tok(end) != ';':
                end += 1
            root = f.tok(s + 1)
            if root == ':':
                root = f.tok(s + 3)
            leaves = set()
            for k in range(s + 1, end):
                if f.kind(k) == 'ident' and f.tok(k + 1) in (',', '}', ';') and f.tok(k - 1) != 'as':
                    leaves.add(f.tok(k))
                if f.kind(k) == 'ident' and f.tok(k - 1) == 'as':
                    leaves.add(f.tok(k))
            if root not in firstRoots and root not in modules:
                ranges.append((s, end))
                names |= leaves
            else:
                local |= leaves
            s = end
        s += 1
    return names, ranges, local


def isForeign(f, decl, firstRoots):
    """Tells whether the first segment of a path leads outside the first-party code."""
    foreignNames, _, localNames = imports(f, firstRoots, decl['modules'])
    own = firstRoots | set(decl['types']) | set(decl['modules']) | localNames
    return lambda root: root not in own or root in foreignNames - firstRoots


def foreignFields(f, outside):
    """Field names in `path::Variant { field: … }` where the path starts outside the first-party code."""
    found = set()
    for s in range(len(f.sig)):
        if f.tok(s) != '{' or not f.joined(s - 3, ':', ':') or not outside(pathRoot(f, s - 1)):
            continue
        depth = 0
        for k in range(s, matching(f, s, '{', '}')):
            if depth == 1 and f.tok(k - 1) in ('{', ',') and f.tok(k + 1) == ':' and not f.joined(k + 1, ':', ':'):
                found.add(k)
            depth += (f.tok(k) in ('{', '(', '[')) - (f.tok(k) in ('}', ')', ']'))
    return found


def plan(f, decl, firstRoots, report):
    """Return {token index: new text} for one file."""
    foreignNames, useRanges, _ = imports(f, firstRoots, decl['modules'])
    edits = {}
    macroFormat = formatStrings(f)
    outside = isForeign(f, decl, firstRoots)
    ofForeign = foreignFields(f, outside)
    for s in range(len(f.sig)):
        kind = f.kind(s)
        index = f.sig[s]
        if kind in ('str', 'rawstr'):
            if index in macroFormat:
                new = renameFormat(f.tok(s))
                if new != f.tok(s):
                    edits[index] = new
            elif (
                kind == 'str'
                and (m := re.fullmatch(r'"((?:[a-z_][a-z0-9_]*::)*)([a-z_][a-z0-9_]*)"', f.tok(s)))
                and m.group(2) in decl['tests']
            ):
                # A test re-executing itself names the test function to the harness.
                edits[index] = (
                    '"'
                    + '::'.join(
                        Pascal(part) if SNAKE.match(part) else part for part in (m.group(1) + m.group(2)).split('::')
                    )
                    + '"'
                )
            continue
        if kind != 'ident':
            continue
        word = f.tok(s)
        raw = word.startswith('r#')
        bare = word[2:] if raw else word
        if not SNAKE.match(bare) or bare in KEYWORDS or bare in FOREIGN:
            continue
        if f.tok(s + 1) == '!' and not f.joined(s + 1, '!', '=') and bare not in decl['macros']:
            continue
        if inside(useRanges, s) or s in ofForeign:
            continue
        if inside(f.attrs, s):
            continue
        before, after = f.tok(s - 1), f.tok(s + 1)
        afterPath = f.joined(s - 2, ':', ':')
        beforePath = f.joined(s + 1, ':', ':')
        if before == 'fn' and inside(f.foreign, s):
            continue
        if before == '.' and not f.joined(s - 2, '.', '.'):
            call = after == '(' or beforePath
            if call and bare not in decl['functions']:
                report['method'].add(bare)
                continue
            if not call and bare not in decl['fields'] and bare not in decl['functions']:
                report['field'].add(bare)
                continue
        elif afterPath or beforePath:
            root = pathRoot(f, s)
            if outside(root):
                report['path'].add(root + '::…' + bare)
                continue
            if afterPath and bare not in decl['functions'] and bare not in decl['modules']:
                report['assoc'].add(bare)
                continue
        elif bare in foreignNames:
            continue
        edits[index] = ('r#' if raw else '') + Pascal(bare)
    return edits


def pathRoot(f, s):
    """Leftmost segment of the path containing significant token s."""
    k = s
    while f.joined(k - 2, ':', ':'):
        prev = k - 3
        if f.tok(prev) == '>':
            depth = 0
            while prev >= 0:
                if f.tok(prev) == '>':
                    depth += 1
                elif f.tok(prev) == '<':
                    depth -= 1
                    if depth == 0:
                        break
                prev -= 1
            if f.joined(prev - 2, ':', ':'):
                prev -= 3
            elif f.kind(prev - 1) == 'ident':
                prev -= 1
            else:
                return '<'
        if f.kind(prev) != 'ident':
            return f.tok(prev)
        k = prev
    return f.tok(k)


def formatStrings(f):
    """Token indexes of the first string literal in each formatting macro call."""
    found = set()
    for s in range(len(f.sig)):
        if (
            f.kind(s) == 'ident'
            and f.tok(s + 1) == '!'
            and f.tok(s) in FORMAT_MACROS
            and f.tok(s + 2) in ('(', '[', '{')
        ):
            end = matching(f, s + 2, f.tok(s + 2), {'(': ')', '[': ']', '{': '}'}[f.tok(s + 2)])
            for k in range(s + 3, end):
                if f.kind(k) in ('str', 'rawstr'):
                    found.add(f.sig[k])
    return found


def renameFormat(literal):
    def replace(match):
        name = match.group(1)
        return '{' + (Pascal(name) if SNAKE.match(name) else name) + match.group(2) + '}'

    return re.sub(r'(?<!\{)\{([A-Za-z_][A-Za-z0-9_]*)((?::[^{}]*)?)\}(?!\})', replace, literal)


def serdeRenames(f, edits):
    """Explicit wire names for serialized fields to preserve existing contracts.

    Returns {token index: text to insert before that token}.
    """
    inserts = {}
    for s in range(len(f.sig)):
        if not (f.kind(s) == 'ident' and f.tok(s) == 'struct' and f.kind(s + 1) == 'ident'):
            continue
        header = attributesBefore(f, s)
        if not re.search(r'\b(Serialize|Deserialize)\b', header):
            continue
        rule = re.search(r'rename_all\s*=\s*"([^"]+)"', header)
        k = s + 2
        while k < len(f.sig) and f.tok(k) not in ('{', ';', '('):
            k += 1
        if f.tok(k) != '{':
            continue
        end = matching(f, k, '{', '}')
        depth = 0
        for m in range(k, end):
            word = f.tok(m)
            if word in ('{', '(', '[', '<'):
                depth += 1
            elif word in ('}', ')', ']') or (word == '>' and not f.joined(m - 1, '-', '>')):
                depth -= 1
            elif (
                depth == 1
                and f.kind(m) == 'ident'
                and f.tok(m + 1) == ':'
                and not f.joined(m + 1, ':', ':')
                and f.sig[m] in edits
            ):
                own = attributesBefore(f, m)
                if 'rename =' in own or 'rename=' in own or 'flatten' in own:
                    continue
                wire = applyRule(word, rule.group(1) if rule else None)
                start = m
                while f.tok(start - 1) in ('pub', ')') or f.tok(start - 1) == 'crate':
                    if f.tok(start - 1) == ')':
                        start -= 1
                        while f.tok(start) != '(':
                            start -= 1
                    start -= 1
                inserts[f.sig[start]] = f'#[serde(rename = "{wire}")]\n'
    return inserts


def applyRule(name, rule):
    parts = name.strip('_').split('_')
    if rule in (None, 'snake_case'):
        return name
    if rule == 'kebab-case':
        return '-'.join(parts)
    if rule == 'SCREAMING_SNAKE_CASE':
        return name.upper()
    if rule == 'camelCase':
        return parts[0] + ''.join(part.capitalize() for part in parts[1:])
    if rule == 'PascalCase':
        return ''.join(part.capitalize() for part in parts)
    if rule == 'lowercase':
        return name
    raise SystemExit(f'Unsupported serde rule {rule}')


def attributesBefore(f, s):
    """Source text of the attributes directly preceding the item or field at significant index s."""
    k = s - 1
    while f.tok(k) in ('pub', ')', 'crate', '(', 'super', 'in', 'self'):
        k -= 1
    texts = []
    while f.tok(k) == ']':
        depth, start = 0, k
        while start >= 0:
            if f.tok(start) == ']':
                depth += 1
            elif f.tok(start) == '[':
                depth -= 1
                if depth == 0:
                    break
            start -= 1
        if f.tok(start - 1) != '#':
            break
        a = f.tokens[f.sig[start - 1]][1]
        b = f.tokens[f.sig[k]][2]
        texts.append(f.text[a:b])
        k = start - 2
    return '\n'.join(texts)


def serdePaths(f, decl):
    """Rename function paths named inside serde attribute strings."""
    edits = {}
    for a, b in f.attrs:
        for s in range(a, b):
            if f.kind(s) == 'str' and f.tok(s - 1) == '=' and f.tok(s - 2) in SERDE_PATH_KEYS:
                literal = f.tok(s)
                new = re.sub(
                    r'[A-Za-z_][A-Za-z0-9_]*',
                    lambda m: (
                        Pascal(m.group(0))
                        if SNAKE.match(m.group(0))
                        and (m.group(0) in decl['functions'] or m.group(0) in decl['modules'])
                        else m.group(0)
                    ),
                    literal,
                )
                if new != literal:
                    edits[f.sig[s]] = new
            if f.kind(s) == 'str' and f.tok(s - 1) == '=' and f.tok(s - 2) == 'path':
                literal = f.tok(s)
                new = re.sub(r'[a-z0-9]+(?:_[a-z0-9]+)+(?=\.rs|/)', lambda m: Pascal(m.group(0)), literal)
                if new != literal:
                    edits[f.sig[s]] = new
    return edits


def render(f, edits, inserts):
    out = []
    for index, (kind, a, b) in enumerate(f.tokens):
        if index in inserts:
            lineStart = f.text.rfind('\n', 0, a) + 1
            indent = f.text[lineStart:a] if f.text[lineStart:a].strip() == '' else ''
            out.append(inserts[index] + indent)
        out.append(edits.get(index, f.text[a:b]))
    return ''.join(out)


def Declared(File):
    """Yield (token index, name) for the names that functions, constants, bindings, fields and parameters declare."""
    for Index in range(len(File.sig) - 1):
        if File.kind(Index) != 'ident':
            continue
        Word, Next = File.tok(Index), File.tok(Index + 1)
        if Word == 'fn' and File.kind(Index + 1) == 'ident' and Next != 'main' and not inside(File.foreign, Index):
            yield Index + 1, Next
        elif Word in {'let', 'for', 'const', 'static'}:
            Name = Index + 2 if Next == 'mut' else Index + 1
            if File.kind(Name) == 'ident' and File.tok(Name) not in {'fn', 'unsafe', 'async'}:
                yield Name, File.tok(Name)
        elif Next == ':' and File.tok(Index + 2) != ':' and Index:
            if File.tok(Index - 1) in {'{', ',', '(', '|', 'pub', ')', 'mut', ']'}:
                yield Index, Word


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    write = '--write' in sys.argv
    Rewrites = {}
    paths = []
    for root in args:
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ('target', 'vendor', 'node_modules', '.git')]
            paths += [os.path.join(base, n) for n in names if n.endswith('.rs')]
    skip = json.loads(os.environ.get('CAMEL_SKIP', '[]'))
    files = [File(p) for p in sorted(paths) if not any(p.endswith(x) for x in skip)]
    # Declarations of first-party crates that are renamed elsewhere (generated bindings, exported artifacts).
    declared = []
    for a in sys.argv[1:]:
        if a.startswith('--declare='):
            for base, dirs, names in os.walk(a.split('=', 1)[1]):
                dirs[:] = [d for d in dirs if d not in ('target', 'node_modules', '.git')]
                declared += [File(os.path.join(base, n)) for n in sorted(names) if n.endswith('.rs')]
    decl = collect(files + declared)
    firstRoots = {'crate', 'self', 'super', 'Self'} | set(json.loads(os.environ.get('CAMEL_CRATES', '[]')))
    report = {'method': set(), 'field': set(), 'path': set(), 'assoc': set()}
    changed = 0
    renames = []
    findings = []
    for f in files:
        if '--check' in sys.argv:
            Stem = os.path.basename(f.path)[:-3]
            if Stem not in ('build', 'lib', 'main', 'mod') and not re.fullmatch(r'[A-Z][A-Za-z0-9]*', Stem):
                findings.append(f'{f.path}: Rust source file must use PascalCase')
            Protocol = 'bindings/rust/src/' in f.path.replace(os.sep, '/')
            for Index in range(len(f.sig) - 2):
                if f.tok(Index) == 'mod' and f.tok(Index + 2) in {';', '{'}:
                    Module = f.tok(Index + 1)
                    if not re.fullmatch(r'[A-Z][A-Za-z0-9]*', Module):
                        findings.append(f'{f.path}: module must use PascalCase: {Module}')
                if Protocol and f.tok(Index) == 'pub' and f.tok(Index + 1) in {'fn', 'const'}:
                    Export = f.tok(Index + 2)
                    if not re.fullmatch(r'[A-Z][A-Za-z0-9]*', Export) or len(Export) > 1 and Export.isupper():
                        findings.append(f'{f.path}: public Protocol symbol must use PascalCase: {Export}')
            ofForeign = foreignFields(f, isForeign(f, decl, firstRoots))
            for Index, Name in Declared(f):
                if Name in {'self', 'crate'} or SNAKE.match(Name) or Index in ofForeign:
                    continue
                Constant = (
                    sum(map(str.isalpha, Name)) > 1
                    and Name.isupper()
                    and f.tok(Index - 1) in {'const', 'static', 'mut'}
                )
                if Name[0].islower() or Constant:
                    Line = f.text.count('\n', 0, f.tokens[f.sig[Index]][1]) + 1
                    findings.append(f'{f.path}:{Line}: {Name}')
        edits = plan(f, decl, firstRoots, report)
        inserts = serdeRenames(f, edits)
        edits.update(serdePaths(f, decl))
        new = render(f, edits, inserts)
        target = f.path
        base = os.path.basename(f.path)[:-3]
        directory = os.path.dirname(f.path)
        if SNAKE.match(base):
            target = os.path.join(directory, Pascal(base) + '.rs')
        if new != f.text or target != f.path:
            changed += 1
            for index in sorted(edits):
                kind, a, b = f.tokens[index]
                if kind == 'ident':
                    findings.append(f'{f.path}:{f.text.count(chr(10), 0, a) + 1}: {f.text[a:b]}')
            if write:
                Rewrites[f.path] = new
            if target != f.path:
                renames.append((f.path, target))
    directories = set()
    for root in args:
        for base, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ('target', 'vendor', 'node_modules', '.git')]
            for d in dirs:
                if SNAKE.match(d) and any(n.endswith('.rs') for _, _, ns in os.walk(os.path.join(base, d)) for n in ns):
                    directories.add(os.path.join(base, d))
    if write:
        DirectoryRenames = [(d, os.path.join(os.path.dirname(d), Pascal(os.path.basename(d)))) for d in directories]
        Destinations = set()
        for Old, New in [*renames, *DirectoryRenames]:
            Key = os.path.abspath(New).casefold()
            Siblings = os.listdir(os.path.dirname(New))
            if Key in Destinations or any(Name.casefold() == os.path.basename(New).casefold() for Name in Siblings):
                raise SystemExit(f'{Old}: rename target already in use: {New}')
            Destinations.add(Key)
        for Source, Body in Rewrites.items():
            with open(Source, 'w', encoding='utf-8') as Output:
                Output.write(Body)
        for old, new in renames:
            os.rename(old, new)
        for d in sorted(directories, key=len, reverse=True):
            os.rename(d, os.path.join(os.path.dirname(d), Pascal(os.path.basename(d))))
    summary = {k: sorted(v) for k, v in report.items()}
    summary['files'] = changed
    summary['fileRenames'] = len(renames)
    summary['directoryRenames'] = sorted(directories)
    if '--check' in sys.argv:
        allowed = set(json.loads(os.environ.get('CAMEL_FOREIGN', '[]')))
        findings = [line for line in findings if line.rsplit(': ', 1)[1] not in allowed]
        for line in findings[:40]:
            print(line)
        findings += [f'{old}: file name' for old, _ in renames]
        if findings:
            raise SystemExit(f'{len(findings)} first-party Rust naming violations')
        print(f'Checked {len(files)} Rust files for PascalCase source paths, modules and declared names.')
        return
    out = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--report=')]
    if out:
        json.dump(summary, open(out[0], 'w'), indent=1)
    print(
        f'{len(files)} files, {changed} changed, {len(renames)} file renames, {len(directories)} directory renames; '
        f'kept: {len(report["method"])} method names, {len(report["field"])} fields, '
        f'{len(report["path"])} foreign paths, {len(report["assoc"])} foreign associated names'
    )


if __name__ == '__main__':
    main()
