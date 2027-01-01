"""Keep hardware terms and literal driver dispatch out of the shared screen path."""

from pathlib import Path
import re

root = Path(__file__).resolve().parents[2] / 'src'
hardware = re.compile(r'\b(?:aoa\d*|ch9329|ms2130|v4l2|scrcpy|vid/pid|rusb|libusb|hid_report)\b', re.I)
dispatch = re.compile(
    r"""(?:\b(?:[a-z]*driver|[a-z]*vendorid|[a-z]*productid|vid|pid)\b(?:\.as_str\(\))?\s*(?:[!=]==?|=>)\s*(?:["']|[0-9])"""
    r"""|(?:match|switch)\s*\(?[\w.]*\b(?:driver|vid|pid)\b|(?:["'][\w.-]+["']|0x[0-9a-f]+|[0-9]+)\s*[!=]==?\s*(?:[\w.]+\.)?(?:Driver|VendorId|ProductId|VID|PID)\b)""",
    re.I,
)
files = set()
for directory in (
    'Protocol/schema',
    'Protocol/http',
    'Kernel/src',
    'Server/core',
    'Server/armillarium/src',
    'Client/web/src/features/devices',
    'Client/core/src/Screens',
):
    files.update((root / directory).rglob('*'))
files.update(
    root / name
    for name in (
        'Client/core/src/Screens.rs',
        'Client/core/src/Device.rs',
        'Client/core/src/Phones/Control.rs',
        'Client/core/src/Phones/Control/Visual.rs',
        'Client/core/src/Phones/Control/Input.rs',
        'Client/core/src/Phones/Control/Input/Cycle.rs',
        'Client/core/src/Phones/Control/Input/Registry.rs',
    )
)
errors = []
checked = 0
for file in sorted(files):
    if not file.is_file() or file.suffix not in {'.rs', '.ts', '.tsx', '.json', '.sql'}:
        continue
    checked += 1
    text = file.read_text()
    shared = 'Screen' in text or 'Phone' in text or 'Screen' in file.as_posix()
    for line, source in enumerate(text.splitlines(), 1):
        # Model provider instances have a separate, existing driver registry.
        selection = source.replace('Instance.Driver', 'Instance.Provider')
        if hardware.search(source) or (shared and dispatch.search(selection)):
            errors.append(f'{file.relative_to(root)}:{line}')
if errors:
    raise SystemExit('Check for hardware-specific logic outside a screen driver\n' + '\n'.join(errors))
print(f'Screen architecture checked across {checked} source files.')
