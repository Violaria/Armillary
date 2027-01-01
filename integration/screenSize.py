"""Compare screen-control source lines across pinned Armillary releases.

Example: python3 integration/screenSize.py c39fa6d d183df7 HEAD
Counts entire files, including comments, blank lines and inline tests.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]

# Match child modules first. Each file, including a module's sibling .rs, belongs to one row.
MODULES = {
    'Screens': ('Client', 'core/src/Screens'),
    'Input': ('Client', 'core/src/Phones/Control/Input'),
    'Control': ('Client', 'core/src/Phones/Control'),
    'Server Phones': ('Server', 'core/services/src/Jobs/Phones'),
    'hid': ('Client', 'hid/src'),
    'Other Phones': ('Client', 'core/src/Phones'),
    'Kernel Screen': ('Kernel', 'src/Screen'),
    'Interaction': ('Client', 'core/src/Interaction'),
}
PRIMARY = tuple(MODULES)[:5]
SUPPLEMENT = ('Other Server Phone/Screen', 'Android bridge', 'Android fixtures', 'CLI', 'Video')


def supplement(repo, path):
    if repo == 'Server':
        if (
            path.parts[0] == 'core'
            and path.suffix == '.rs'
            and any(p.startswith(('Phone', 'Screen')) for p in path.parts)
        ):
            return SUPPLEMENT[0]
    elif repo == 'Client':
        # Before device pairing the same functionality lived in a separate
        # executable, outside all eight modules. Count both implementations.
        if path.with_suffix('').parts[:4] in {
            ('core', 'src', 'bin', 'armillaryScreen'),
            ('core', 'src', 'Platform', 'Video'),
        }:
            return 'Native capture'
        if path.parts[0] == 'android' and path.suffix == '.java':
            if path.parts[1] in {'controls', 'bridge'}:
                return SUPPLEMENT[1]
            if path.parts[1] in {'fixture', 'motion'}:
                return SUPPLEMENT[2]
        if path.parts[0] == 'cli' and path.name in {'Phones.rs', 'Screen.rs'}:
            return SUPPLEMENT[3]
        if path.as_posix() in {'tools/androidScreen.py', 'tools/testAndroidScreen.py'}:
            return SUPPLEMENT[4]
        if path.as_posix() in {'tools/androidChannel.mjs', 'tools/testAndroidChannel.mjs'}:
            return SUPPLEMENT[1]
    return None


def git(directory, *args):
    return subprocess.check_output(['git', *args], cwd=directory)


def measure(ref):
    commit = git(ROOT, 'rev-parse', '--verify', '--end-of-options', f'{ref}^{{commit}}').decode().strip()
    pins = json.loads(git(ROOT, 'show', f'{commit}:integration/sourceLock.json'))['revisions']
    lines = Counter()
    for repo in sorted({repo for repo, _ in MODULES.values()}):
        root = ROOT / 'src' / repo
        revision = pins[repo]
        link = git(ROOT, 'rev-parse', f'{commit}:src/{repo}').decode().strip()
        if revision != link:
            raise ValueError(f'{ref} has conflicting pins for {repo}')
        paths = {name: path for name, (owner, path) in MODULES.items() if owner == repo}
        entries = git(root, 'ls-tree', '-rz', '--name-only', revision)
        for file in entries.decode().split('\0'):
            if not file.endswith(('.rs', '.java', '.py', '.mjs')):
                continue
            name = next(
                (
                    n
                    for n, p in paths.items()
                    if file.endswith('.rs') and (file == p + '.rs' or file.startswith(p + '/'))
                ),
                None,
            )
            name = name or supplement(repo, Path(file))
            if not name:
                continue
            count = len(git(root, 'show', f'{revision}:{file}').splitlines())
            lines[name] += count
            if name in PRIMARY and Path(file).stem in {'Tests', 'Lab', 'Conformance'}:
                lines['Standalone tests in first five'] += count
    if missing := (MODULES.keys() | set(SUPPLEMENT)) - lines.keys():
        raise ValueError(f'{ref} missing modules: {sorted(missing)}')
    lines['First five'] = sum(lines[name] for name in PRIMARY)
    lines['All eight'] = sum(lines[name] for name in MODULES)
    return commit[:10], lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revisions', nargs='*', default=['HEAD'], help='main repository commits, in report order')
    commits, counts = zip(*(measure(ref) for ref in parser.parse_args().revisions))
    print('Module', *commits, sep='\t')
    for name in (*MODULES, 'First five', 'All eight', 'Standalone tests in first five', *SUPPLEMENT, 'Native capture'):
        print(name, *(column[name] for column in counts), sep='\t')


if __name__ == '__main__':
    main()
