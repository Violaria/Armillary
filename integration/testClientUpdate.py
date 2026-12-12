"""Check the server release, launcher and standalone Linux client against one manifest."""

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from package import checksum, packageClients, LINUX, ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        env = {
            **os.environ,
            'HOME': directory,
            'XDG_CONFIG_HOME': str(root / 'config'),
            'XDG_STATE_HOME': str(root / 'state'),
        }
        program = root / LINUX / 'release/armillary'
        program.parent.mkdir(parents=True)
        shutil.copy2(args.binary, program)
        downloads = root / 'web/client'
        downloads.parent.mkdir()
        packageClients(ROOT / 'src/Client', root, False, False, 'fixture', root)
        offered = downloads / 'Armillary-linux-x64'
        # A stripped input may already match the package. Mark this isolated copy as an older build.
        with program.open('ab') as previous:
            previous.write(b'previous')
        bundled = root / 'client/armillary'
        assert checksum(bundled) == checksum(offered)
        (root / 'bin').mkdir()
        (root / 'bin/armillarium').touch()
        (root / 'release.json').write_text(
            json.dumps({'releaseId': 'fixture', 'files': {'client/armillary': checksum(bundled)}})
        )
        subprocess.run(
            [sys.executable, ROOT / 'integration/installClient.py', '--release', root],
            env=env,
            check=True,
            capture_output=True,
        )
        with ThreadingHTTPServer(
            ('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=downloads.parent)
        ) as host:
            worker = threading.Thread(target=host.serve_forever, daemon=True)
            worker.start()

            def update(binary, *options, error=None):
                result = subprocess.run(
                    [binary, '--json', '--server', f'http://127.0.0.1:{host.server_port}', 'update', *options],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                value = json.loads(result.stdout)
                if error:
                    assert result.returncode != 0 and value['Error']['Code'] == error, value
                    return
                assert result.returncode == 0, value
                return value['State']

            try:
                for binary in (bundled, root / '.local/bin/armillary', root / '.local/bin/arml'):
                    update(binary, error='Client.UpdateManaged')
                assert checksum(program) != checksum(offered)
                original = checksum(program)
                assert update(program, '--check') == 'Available' and checksum(program) == original
                spare = offered.with_suffix('.original')
                offered.rename(spare)
                offered.write_bytes(b'incomplete')
                update(program, error='Client.UpdateInvalid')
                assert checksum(program) == original
                spare.replace(offered)
                assert update(program) == 'Installed'
                assert checksum(program) == checksum(bundled) == checksum(offered)
                assert update(program) == 'Current'
            finally:
                host.shutdown()
                worker.join(timeout=5)
        print('Managed copies, check, corrupt download, installation and current version passed.')


if __name__ == '__main__':
    main()
