"""The owner key an isolated Armillarium test server is reached with."""

import subprocess
from pathlib import Path


def issue(serverBinary: Path, config: Path, key: Path) -> None:
    """Creates the owner principal in the server's store, unless it exists, and writes one of its keys to `key`,
    readable by its owner only.

    The server must not be running: the commands open its store directly.
    """

    def run(*arguments: str, check: bool = True) -> subprocess.CompletedProcess:
        result = subprocess.run(
            [str(serverBinary), *arguments, '--config', str(config)], capture_output=True, text=True
        )
        if check and result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        return result

    created = run('principal', 'create', '--id', 'owner', '--name', 'Owner', check=False)
    if created.returncode and 'principal.idConflict' not in created.stdout + created.stderr:
        raise RuntimeError(created.stdout + created.stderr)
    secret = run('key', 'create', '--principal', 'owner', '--name', 'test').stdout.strip().splitlines()[-1]
    key.write_text(secret)
    key.chmod(0o600)
