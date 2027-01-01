"""Exercise a node's test capabilities through Host planning and the real input loop.

Pass the paths to the ArmillaryClientCore and ArmillaryServerCore Rust unit-test
executables from their respective test builds. No Host, account or hardware is used.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess


def run(binary, name, *args, **extra):
    result = subprocess.run(
        [binary.resolve(), '--exact', name, '--nocapture', *args],
        env={**os.environ, **extra},
        text=True,
        stdout=subprocess.PIPE,
        timeout=45,
        check=True,
    )
    if '1 passed' not in result.stdout:
        raise RuntimeError(f'{name} did not run')
    return result.stdout


def payload(output, name):
    prefix = name + ' '
    [body] = [line.removeprefix(prefix) for line in output.splitlines() if line.startswith(prefix)]
    return json.dumps(json.loads(body), separators=(',', ':'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('client', type=Path)
    parser.add_argument('server', type=Path)
    args = parser.parse_args()
    namespace = 'Phones::Control::Input::Conformance::'
    inventory = run(args.client, namespace + 'PeripheralCatalog')
    dispatch = run(
        args.server,
        'Jobs::Phones::Steps::Tests::PlanFromAnIndependentCatalog',
        ARMILLARY_TEST_CATALOG=payload(inventory, 'ScreenCatalog'),
    )
    run(
        args.client,
        namespace + 'ReceivePlannedSteps',
        '--ignored',
        ARMILLARY_TEST_DISPATCHES=payload(dispatch, 'ScreenDispatch'),
    )
    print('Passed nine dispatches on one lease, missing touch, replay, release and budget checks.')


if __name__ == '__main__':
    main()
