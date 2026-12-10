"""Create a per-user Windows MSI from a built x86-64 CLI with wixl and msitools."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument(
    '--version',
    required=True,
    help='MAJOR.MINOR.BUILD of the installer; a lower one than the installed client is refused',
)
args = parser.parse_args()
output = args.output.resolve()
output.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir=output.parent) as stage:
    work = Path(stage)
    shutil.copyfile(args.binary, work / 'armillary.exe')
    shutil.copyfile(Path(__file__).with_name('client.wxs'), work / 'client.wxs')
    subprocess.run(
        ['wixl', '-a', 'x64', '-D', f'Version={args.version}', '-o', 'client.msi', 'client.wxs'], cwd=work, check=True
    )
    # wixl does not compile WiX Environment elements. Use the standard MSI
    # Environment table so uninstall removes only our PATH segment.
    (work / 'Environment.idt').write_bytes(
        (
            'Environment\tName\tValue\tComponent_\r\n'
            's72\tl255\tL255\ts72\r\n'
            'Environment\tEnvironment\r\n'
            'ClientPath\t=-PATH\t[~];[INSTALLFOLDER]\tClient\r\n'
        ).encode()
    )
    # A second copy of the installed client under its short name, stored once in the package.
    (work / 'DuplicateFile.idt').write_bytes(
        (
            'FileKey\tComponent_\tFile_\tDestName\tDestFolder\r\n'
            's72\ts72\ts72\tL255\tS72\r\n'
            'DuplicateFile\tFileKey\r\n'
            'ShortName\tClient\tArmillaryExe\tarml.exe\t\r\n'
        ).encode()
    )
    subprocess.run(
        [
            'msibuild',
            'client.msi',
            '-i',
            'Environment.idt',
            '-i',
            'DuplicateFile.idt',
            '-q',
            "INSERT INTO `InstallExecuteSequence` (`Action`, `Sequence`) VALUES ('RemoveEnvironmentStrings', 3300)",
            '-q',
            "INSERT INTO `InstallExecuteSequence` (`Action`, `Sequence`) VALUES ('WriteEnvironmentStrings', 5200)",
            '-q',
            "INSERT INTO `InstallExecuteSequence` (`Action`, `Sequence`) VALUES ('RemoveDuplicateFiles', 3400)",
            '-q',
            "INSERT INTO `InstallExecuteSequence` (`Action`, `Sequence`) VALUES ('DuplicateFiles', 4210)",
        ],
        cwd=work,
        check=True,
    )
    (work / 'client.msi').replace(output)
