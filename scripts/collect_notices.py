"""Generate reproducible bundled dependency notices, including libusb source."""
from importlib.metadata import distribution
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'third_party_build' / 'Notices'
OUT.mkdir(parents=True, exist_ok=True)
for name in ('hidapi', 'pyusb', 'pynput', 'bleak', 'rumps'):
    dist = distribution(name)
    matches = [
        f for f in dist.files or []
        if '.dist-info/' in str(f) and f.name.lower().startswith(('license', 'copying'))
    ]
    if not matches:
        raise RuntimeError(f'No license metadata found for {name} {dist.version}')
    for f in matches:
        shutil.copyfile(dist.locate_file(f), OUT / f'{name}-{dist.version}-{f.name}')
lib = ROOT / 'third_party_build'
src = lib / 'libusb-1.0.30'
shutil.copyfile(src / 'COPYING', OUT / 'libusb-COPYING.txt')
shutil.copyfile(src / 'AUTHORS', OUT / 'libusb-AUTHORS.txt')
shutil.copyfile(lib / 'libusb-1.0.30.tar.bz2', OUT / 'libusb-1.0.30.tar.bz2')
shutil.copyfile(ROOT / 'ThirdParty' / 'README.md', OUT / 'README.md')
