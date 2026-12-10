#!/usr/bin/env python3
"""Check that retired wire names are absent, or rewrite them to their camelCase successors.

Usage: wireNames.py check <map.json> <root>...
       wireNames.py build <protocol-schema> <root>... > map.json
       wireNames.py apply <map.json> <root>... [--write]

The map (integration/retiredNames.json) lists each retired name with the name that replaced it.

`build` collects the names: non-camelCase enum values of the Protocol schema, versioned identifiers
(`name-with-dashes@N`) and their base names, error codes with underscores, configuration kinds and
route segments. `apply` rewrites exact quoted literals (enum values, base names, kinds), and any
occurrence of codes, versioned identifiers and route segments.
"""

import json
import os
import re
import subprocess
import sys

TEXT = (
    '.rs',
    '.ts',
    '.tsx',
    '.mjs',
    '.js',
    '.py',
    '.json',
    '.sql',
    '.ftl',
    '.md',
    '.toml',
    '.yaml',
    '.yml',
    '.html',
    '.css',
)
SKIP_NAMES = {'package-lock.json', 'Cargo.lock', 'validators.js', 'validators.d.ts'}
FILE_ENDINGS = (
    '.rs',
    '.json',
    '.py',
    '.sql',
    '.md',
    '.log',
    '.mjs',
    '.ts',
    '.js',
    '.toml',
    '.lock',
    '.txt',
    '.html',
    '.css',
    '.ftl',
    '.sqlite3',
    '.key',
    '.pending',
    '.tmp',
    '.bundle',
)
KINDS = [
    'research-scopes',
    'search-instances',
    'search-recipes',
    'capability-bindings',
    'memory-spaces',
    'memory-archives',
]
SEGMENTS = ['model-selections', 'recover-candidates', 'workflow-nodes']
PARAMETERS = {
    '{session}': '{sessionId}',
    '{job}': '{jobId}',
    '{trigger}': '{triggerId}',
    '{fire}': '{fireId}',
    '{taskId}': '{cronId}',
}


def camel(name):
    parts = [part for part in re.split(r'[-_]', name) if part]
    return parts[0] + ''.join(part[0].upper() + part[1:] for part in parts[1:])


def files(roots):
    for root in roots:
        listed = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard'], cwd=root, text=True).split(
            '\n'
        )
        for name in listed:
            path = os.path.join(root, name)
            if not name or name.startswith('vendor/') or '/vendor/' in name or os.path.basename(name) in SKIP_NAMES:
                continue
            if not name.endswith(TEXT) or not os.path.isfile(path) or os.path.islink(path):
                continue
            yield path


def build(schemaPath, roots):
    schema = json.load(open(schemaPath))['$defs']
    values = set()

    def walk(node):
        if isinstance(node, dict):
            if isinstance(node.get('enum'), list):
                values.update(v for v in node['enum'] if isinstance(v, str))
            if isinstance(node.get('const'), str):
                values.add(node['const'])
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(schema)
    enums = sorted(v for v in values if re.fullmatch(r'[a-z0-9]+(?:[_-][a-z0-9]+)+', v))
    versioned, codes = set(), set()
    for path in files(roots):
        text = open(path, encoding='utf-8', errors='ignore').read()
        versioned.update(
            re.findall(r"""(?<![A-Za-z0-9_./-])([a-z][a-z0-9]*(?:-[a-z0-9]+)+@[0-9]+)(?![A-Za-z0-9.])""", text)
        )
        if path.endswith(('.rs', '.ts', '.tsx', '.mjs', '.py', '.json', '.ftl')):
            for code in re.findall(r"""["'`]([a-z]+(?:\.[a-z0-9_]+)+)["'`]""", text):
                if '_' in code and not code.endswith(FILE_ENDINGS):
                    codes.add(code)
    bases = sorted({v.split('@')[0] for v in versioned})
    table = {
        'literal': {v: camel(v) for v in enums + bases + KINDS},
        'versioned': {v: camel(v.split('@')[0]) + '@' + v.split('@')[1] for v in sorted(versioned)},
        'code': {c: '.'.join(camel(part) for part in c.split('.')) for c in sorted(codes)},
        'segment': {s: camel(s) for s in SEGMENTS},
        'parameter': PARAMETERS,
    }
    json.dump(table, sys.stdout, indent=1, ensure_ascii=False)


def apply(mapPath, roots, write, exclude):
    table = json.load(open(mapPath))
    literal = re.compile(
        r"""(["'`])(""" + '|'.join(re.escape(k) for k in sorted(table['literal'], key=len, reverse=True)) + r""")\1"""
    )
    anywhere = {**table['versioned'], **table['code']}
    whole = re.compile(
        r'(?<![A-Za-z0-9_.-])('
        + '|'.join(re.escape(k) for k in sorted(anywhere, key=len, reverse=True))
        + r')(?![A-Za-z0-9_-]|\.[a-z])'
    )
    segment = re.compile(r'(?<=/)(' + '|'.join(re.escape(k) for k in table['segment']) + r')(?![A-Za-z0-9-])')
    parameter = re.compile('|'.join(re.escape(k) for k in table['parameter']))
    changed, counts = 0, {'literal': 0, 'anywhere': 0, 'segment': 0, 'parameter': 0}
    for path in files(roots):
        if any(part in path for part in exclude):
            continue
        text = open(path, encoding='utf-8', errors='ignore').read()

        def replaceLiteral(m):
            before = text[max(0, m.start() - 14) : m.start()]
            if m.group(2) in ('tool_call', 'tool_result') and re.search(r'type["\']?\]?\s*(:|===?)\s*$', before):
                return m.group(0)
            return m.group(1) + table['literal'][m.group(2)] + m.group(1)

        new, n = literal.subn(replaceLiteral, text)
        counts['literal'] += n
        new, n = whole.subn(lambda m: anywhere[m.group(1)], new)
        counts['anywhere'] += n
        new, n = segment.subn(lambda m: table['segment'][m.group(1)], new)
        counts['segment'] += n
        new, n = parameter.subn(lambda m: table['parameter'][m.group(0)], new)
        counts['parameter'] += n
        if new != text:
            changed += 1
            if write:
                open(path, 'w', encoding='utf-8').write(new)
    print(f'{changed} files, {counts}')
    return changed


if __name__ == '__main__':
    if sys.argv[1] == 'build':
        build(sys.argv[2], sys.argv[3:])
    else:
        roots = [a for a in sys.argv[3:] if not a.startswith('--')]
        exclude = [a.split('=', 1)[1] for a in sys.argv if a.startswith('--exclude=')]
        if sys.argv[1] == 'check':
            if apply(sys.argv[2], roots, False, exclude):
                raise SystemExit('Retired wire names are present; run wireNames.py apply to list the rewrite')
        else:
            apply(sys.argv[2], roots, '--write' in sys.argv, exclude)
