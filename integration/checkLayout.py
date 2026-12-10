#!/usr/bin/env python3
"""Keep optional reference checkouts outside the integration source boundary."""

from pathlib import Path


def check(root: Path) -> None:
    expected = {'Protocol', 'Runtime', 'Server', 'Client'}
    actual = {p.name for p in (root / 'src').iterdir()}
    if actual != expected:
        raise SystemExit(f'Unexpected src layout: {sorted(actual)}; expected {sorted(expected)}')
    for name in expected:
        if not (root / 'src' / name).is_dir():
            raise SystemExit(f'Missing component directory: {name}')
    print('Integration source layout verified.')


if __name__ == '__main__':
    check(Path(__file__).resolve().parents[1])
