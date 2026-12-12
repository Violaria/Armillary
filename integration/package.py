#!/usr/bin/env python3
"""Assemble release artifacts from clean, pinned repository checkouts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]
WINDOWS = 'x86_64-pc-windows-gnu'
LINUX = 'x86_64-unknown-linux-gnu'
ARM64 = 'aarch64-unknown-linux-gnu'
NAMES = ['Protocol', 'Kernel', 'Server', 'Client']


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def schemaVersion(server):
    source = (server / 'core/store/src/lib.rs').read_text()
    baseline = re.search(r'const Baseline: i64 = (\d+);', source)
    table = re.search(r'const Migrations:.*?= &\[(.*?)\];', source, re.S)
    if baseline is None or table is None:
        raise ValueError('Server has no migration table')
    first = int(baseline[1])
    # A migration may run SQL or transform records in Rust.
    steps = [int(value) for value in re.findall(r'\(\s*(\d+)\s*,\s*SchemaStep::', table[1])]
    if len(steps) != table[1].count('SchemaStep::') or not steps:
        raise ValueError('Cannot read every migration version')
    if steps != list(range(first + 1, first + 1 + len(steps))):
        raise ValueError('Migration versions must be contiguous from the baseline')
    return first + len(steps)


def verifyKernel(repositories):
    kernel = repositories['Kernel']
    sources = {str(path.relative_to(kernel)): checksum(path) for path in (kernel / 'src').rglob('*') if path.is_file()}
    artifacts = []
    for name in ('Server', 'Client'):
        artifact = repositories[name] / 'vendor/armillaryKernel/provenance.json'
        files = json.loads(artifact.read_text())['files']
        if {path: digest for path, digest in files.items() if path.startswith('src/')} != sources:
            raise ValueError(f'{name} Kernel sources differ from the Kernel checkout')
        artifacts.append(files)
    if artifacts[0] != artifacts[1]:
        raise ValueError('Client and Server use different Kernel artifacts')


def sources(overrides):
    repositories = {name: ROOT / 'src' / name for name in NAMES}
    for value in overrides:
        name, separator, path = value.partition('=')
        if not separator or name not in repositories:
            raise ValueError('Checkout must be Repository=/absolute/path')
        repositories[name] = Path(path).resolve()
    revisions = {}
    for name, repository in repositories.items():
        if subprocess.check_output(['git', 'status', '--porcelain'], cwd=repository).strip():
            raise ValueError(f'{name} has uncommitted changes')
        revisions[name] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repository, text=True).strip()
    version = json.loads((repositories['Protocol'] / 'registries/protocol.json').read_text())['Version']
    for name in ['Kernel', 'Server', 'Client']:
        repository = repositories[name]
        subprocess.run(['python3', 'tools/checkBoundaries.py'], cwd=repository, check=True)
        for path in (repository / 'vendor').glob('*/provenance.json'):
            artifact = json.loads(path.read_text())
            dependency = 'Kernel' if path.parent.name == 'armillaryKernel' else 'Protocol'
            if artifact['revision'] != revisions[dependency] or artifact['protocolVersion'] != version:
                raise ValueError(f'{name} uses a different {dependency} release')
            if dependency == 'Kernel' and artifact['protocolRevision'] != revisions['Protocol']:
                raise ValueError(f'{name} Kernel uses a different Protocol release')
    verifyKernel(repositories)
    return repositories, revisions, version


def windowsInstaller(client, program, output):
    """The per-user installer of the Windows client. Its version counts the Client's commits, so a later release upgrades."""
    count = subprocess.check_output(['git', 'rev-list', '--count', 'HEAD'], cwd=client, text=True).strip()
    tools = ROOT / 'integration/windows'
    image = 'armillary-windows'
    subprocess.run(['docker', 'build', '-q', '-t', image, str(tools)], check=True, stdout=subprocess.DEVNULL)
    command = ['docker', 'run', '--rm', '--network', 'none', '--user', f'{os.getuid()}:{os.getgid()}']
    command += ['-v', f'{tools}:/tools:ro', '-v', f'{program}:/armillary.exe:ro', '-v', f'{output.parent}:/output']
    command += [image, 'python3', '/tools/package.py', '--binary', '/armillary.exe']
    command += ['--output', f'/output/{output.name}', '--version', f'0.1.{count}']
    subprocess.run(command, check=True)


def clientDownloads(client, buildTarget, windows, arm64, releaseId, output):
    """The clients the Host distributes, and the manifest a client updates by."""
    output.mkdir()
    linux = output / 'Armillary-linux-x64'
    subprocess.run(['strip', '-o', str(linux), str(buildTarget / LINUX / 'release/armillary')], check=True)
    # Each platform's program, and the package that installs it.
    programs = {'LinuxX64': (linux, linux)}
    if arm64:
        # Built stripped: the host's strip reads no ARM64 program.
        arm = output / 'Armillary-linux-arm64'
        shutil.copy2(buildTarget / ARM64 / 'release/armillary', arm)
        programs['LinuxArm64'] = (arm, arm)
    if windows:
        program, installer = buildTarget / WINDOWS / 'release/armillary.exe', output / 'Armillary-x64.msi'
        windowsInstaller(client, program, installer)
        programs['WindowsX64'] = (program, installer)
    extension = output / 'Armillary-vscode.vsix'
    subprocess.run(['python3', str(client / 'tools/editorPackage.py'), str(extension)], check=True)
    programs['Vscode'] = (extension, extension)
    packages = {
        platform: {
            'File': package.name,
            'Size': package.stat().st_size,
            'Sha256': checksum(package),
            'Program': checksum(program),
        }
        for platform, (program, package) in programs.items()
    }
    manifest = {'Release': releaseId, 'Packages': packages}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')


def packageClients(client, buildTarget, windows, arm64, releaseId, staging):
    downloads = staging / 'web/client'
    clientDownloads(client, buildTarget, windows, arm64, releaseId, downloads)
    (staging / 'client').mkdir()
    shutil.copy2(downloads / 'Armillary-linux-x64', staging / 'client/armillary')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--skipBuild', action='store_true')
    parser.add_argument('--targetDir', type=Path, default=ROOT / 'src/Server/target')
    parser.add_argument('--windows', action='store_true', help='add the Windows client and its installer')
    parser.add_argument(
        '--arm64',
        action='store_true',
        help='add the Linux ARM64 client; CC and linker for aarch64-unknown-linux-gnu come from the environment',
    )
    parser.add_argument('--checkout', action='append', default=[], metavar='NAME=PATH')
    args = parser.parse_args()
    repositories, revisions, protocol = sources(args.checkout)
    buildTarget = args.targetDir.resolve()
    if not args.skipBuild:
        subprocess.run(
            ['cargo', 'build', '--workspace', '--bins', '--release', '--locked', '--target-dir', str(buildTarget)],
            cwd=repositories['Server'],
            check=True,
        )
        for platform in [LINUX, *([WINDOWS] if args.windows else []), *([ARM64] if args.arm64 else [])]:
            command = ['cargo', 'build', '--release', '--locked', '--target', platform]
            command += ['--bin', 'armillary']
            environment = {**os.environ, 'CARGO_PROFILE_RELEASE_STRIP': 'symbols'} if platform == ARM64 else None
            subprocess.run(
                [*command, '--target-dir', str(buildTarget)], cwd=repositories['Client'], check=True, env=environment
            )
        subprocess.run(['npm', 'run', 'build'], cwd=repositories['Client'], check=True)
    releaseId = '0.1.0-' + hashlib.sha256(json.dumps(revisions, sort_keys=True).encode()).hexdigest()[:12]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = output / releaseId
    staging = output / ('.' + releaseId + '-staging')
    if target.exists() or staging.exists():
        raise ValueError('Release destination already exists')
    staging.mkdir()
    (staging / 'bin').mkdir()
    shutil.copy2(buildTarget / 'release/armillarium', staging / 'bin/armillarium')
    shutil.copy2(buildTarget / 'release/armillaryPty', staging / 'bin/armillaryPty')
    shutil.copytree(repositories['Client'] / 'dist/web', staging / 'web')
    packageClients(repositories['Client'], buildTarget, args.windows, args.arm64, releaseId, staging)
    shutil.copytree(
        repositories['Server'] / 'core/workers/service-helpers',
        staging / 'workers/service-helpers',
        ignore=shutil.ignore_patterns('node_modules', '*.log', '__pycache__', '*.pyc'),
    )
    shutil.copy2(repositories['Server'] / 'LICENSE.md', staging / 'LICENSE.md')
    notices = [
        ('Server', 'core/ports/THIRD_PARTY.md'),
        ('Server', 'core/memoryIndex/THIRD_PARTY.md'),
        ('Client', 'cli/THIRD_PARTY.md'),
    ]
    (staging / 'THIRD-PARTY-NOTICES.md').write_text(
        '\n\n'.join((repositories[name] / path).read_text() for name, path in notices)
    )
    for name in ['Kernel', 'Server', 'Client']:
        shutil.copy2(repositories[name] / 'README.md', staging / f'{name.upper()}-README.md')
    (staging / 'bundles').mkdir()
    for name, repository in repositories.items():
        # HEAD may be detached; the bundle must contain the revision actually built.
        subprocess.run(
            ['git', 'bundle', 'create', str(staging / 'bundles' / f'{name}.bundle'), 'HEAD'],
            cwd=repository,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    files = {str(path.relative_to(staging)): checksum(path) for path in sorted(staging.rglob('*')) if path.is_file()}
    manifest = {
        'releaseId': releaseId,
        'applicationVersion': '0.1.0',
        'protocolVersion': protocol,
        'databaseSchemaVersion': schemaVersion(repositories['Server']),
        'revisions': revisions,
        'files': files,
    }
    (staging / 'release.json').write_text(json.dumps(manifest, indent=2) + '\n')
    os.rename(staging, target)
    print(target)


if __name__ == '__main__':
    main()
