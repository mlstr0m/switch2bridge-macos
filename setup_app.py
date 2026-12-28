"""
py2app setup for Switch2 Bridge

Usage:
    python setup_app.py py2app
"""

import os
import re
from pathlib import Path

from setuptools import setup

APP = ['Switch2Bridge.py']
ICON = 'AppIcon.icns'

# Single source of truth for the version (avoids importing the app module,
# which has import-time side effects)
with open('Switch2Bridge.py') as f:
    VERSION = re.search(r'^APP_VERSION = "(.+)"', f.read(), re.M).group(1)

LIBUSB = Path(os.environ.get("S2B_LIBUSB", "third_party_build/prefix/lib/libusb-1.0.0.dylib")).resolve()
if not LIBUSB.is_file():
    raise RuntimeError("libusb runtime missing; set S2B_LIBUSB to the installed dylib")

OPTIONS = {
    'argv_emulation': False,
    'excludes': ['Cython', 'tkinter', '_tkinter'],
    'iconfile': ICON,
    'plist': {
        'CFBundleName': 'Switch2 Bridge',
        'CFBundleDisplayName': 'Switch2Bridge',
        'CFBundleIdentifier': 'com.aureliendesert.switch2bridge',
        'CFBundleVersion': VERSION,
        'CFBundleShortVersionString': VERSION,
        'CFBundleIconFile': 'AppIcon',
        'LSMinimumSystemVersion': '13.0',
        'LSUIElement': True,  # Menubar only, no dock icon
        'NSBluetoothAlwaysUsageDescription': 
            'Switch2Bridge needs Bluetooth to connect to your controller.',
        'NSBluetoothPeripheralUsageDescription': 
            'Switch2Bridge needs Bluetooth to connect to your controller.',
        'NSAccessibilityUsageDescription': 
            'Switch2Bridge needs accessibility access to simulate keyboard input for games.',
    },
    'packages': ['bleak', 'pynput', 'rumps', 'objc', 'usb'],
    'frameworks': [str(LIBUSB)],
    'resources': ['third_party_build/Notices', 'docs/controller.png',
                  'docs/menu-idle.png', 'docs/menu-linked.png', 'docs/menu-search.png'],
    'includes': ['Foundation', 'AppKit', 'CoreBluetooth', 'ApplicationServices',
                 'ServiceManagement', 'welcome', 'dashboard', 'system_status', 'dsu_server', 'usb_transport', 'report_rate', 'hid'],
}

setup(
    app=APP,
    name='Switch2 Bridge',
    options={'py2app': OPTIONS},
    setup_requires=['py2app'],
)
