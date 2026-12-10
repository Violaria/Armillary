"""Build a recipe family from the JSON output of 'config list recipes --history'."""

import argparse
import json
import sys


def overrides(parent, child):
    result = {}
    for key in parent.keys() - child.keys():
        result[key] = None
    for key, value in child.items():
        if key in parent and parent[key] == value:
            continue
        if value is None:
            raise ValueError(f'An explicit null at {key!r} cannot be represented as a merge patch')
        if isinstance(value, dict):
            inherited = parent.get(key)
            result[key] = overrides(inherited if isinstance(inherited, dict) else {}, value)
        else:
            result[key] = value
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root', help='Existing recipe ID')
    cli.add_argument('revision', type=int, help='Revision to use for the root')
    cli.add_argument('--branch', action='append', default=[], metavar='NAME=REVISION')
    cli.add_argument(
        '--assign', action='append', default=[], metavar='REVISION=NAME', help='Empty name selects the root'
    )
    args = cli.parse_args()
    history = {
        item['revision']: {k: v for k, v in item.items() if k not in ('id', 'revision')}
        for item in json.load(sys.stdin)
        if item['id'] == args.root
    }
    if args.revision not in history:
        cli.error(f'Unknown root revision {args.root}@{args.revision}')
    root = history[args.revision]
    branches = {}
    assignments = {args.revision: ''}
    for option in args.branch:
        name, revision = option.rsplit('=', 1)
        revision = int(revision)
        if revision not in history:
            cli.error(f'Unknown branch source {args.root}@{revision}')
        if not name or name == 'root' or name in branches or revision in assignments:
            cli.error(f'Reserved, duplicate or empty branch assignment {option!r}')
        branches[name] = overrides(root, history[revision])
        assignments[revision] = name
    for option in args.assign:
        revision, name = option.split('=', 1)
        if name == 'root':
            name = ''
        revision = int(revision)
        if revision in assignments or revision not in history or (name and name not in branches):
            cli.error(f'Invalid legacy assignment {option!r}')
        assignments[revision] = name
    missing = sorted(history.keys() - assignments.keys())
    if missing:
        cli.error(f'Choose a destination for these legacy revisions using --assign: {missing}')
    print(
        json.dumps(
            {'id': args.root, 'root': root, 'branches': branches, 'legacyBranches': assignments},
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == '__main__':
    main()
