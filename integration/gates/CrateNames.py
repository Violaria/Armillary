"""Verify the spelling of first-party Cargo packages, local dependency keys and library targets."""

from pathlib import Path
import re
import tomllib


def CheckWorkspace(Root):
    Manifest = tomllib.loads((Root / 'Cargo.toml').read_text())['workspace']
    Failures = []
    for Glob in Manifest['members']:
        for Member in [Root] if Glob == '.' else Root.glob(Glob):
            PathName = Member / 'Cargo.toml'
            Package = tomllib.loads(PathName.read_text())
            Name = Package['package']['name']
            for Identifier in {Name, Package.get('lib', {}).get('name', Name)}:
                if not re.fullmatch('[A-Z][A-Za-z0-9]*', Identifier):
                    Failures.append(f'{PathName}: {Identifier} must use PascalCase')
            Tables = [Package, *Package.get('target', {}).values()]
            for Table in Tables:
                for Kind in ['dependencies', 'dev-dependencies', 'build-dependencies']:
                    for Key, Spec in Table.get(Kind, {}).items():
                        Base = Member
                        if isinstance(Spec, dict) and Spec.get('workspace'):
                            Base = Root
                            Spec = Manifest['dependencies'][Key]
                        if isinstance(Spec, dict) and 'path' in Spec:
                            Dependency = tomllib.loads((Base / Spec['path'] / 'Cargo.toml').read_text())
                            Expected = Dependency['package']['name']
                            if Key != Expected or Spec.get('package', Key) != Expected:
                                Failures.append(f'{PathName}: use {Expected} for local dependency {Key}')
    return Failures


if __name__ == '__main__':
    Source = Path(__file__).resolve().parents[2] / 'src'
    Problems = []
    for Repository in ('Protocol', 'Kernel', 'Server', 'Client'):
        Problems.extend(CheckWorkspace(Source / Repository))
    if Problems:
        raise SystemExit('\n'.join(Problems))
    print('First-party crates and local dependency keys use PascalCase.')
