"""Optional wired Switch 2 Pro Controller transport (MIT).

Protocol observations and USB initialization adapted from Kenneth Reitz's
MIT fork https://github.com/kennethreitz/switch2bridge-macos/blob/01d9ce57/usb_transport.py
and the SDL Switch 2 driver (zlib). The fork credits Switch2Connect (GPL-3.0)
as a protocol reference; no GPL implementation is incorporated here. Commands describe the public controller
protocol; no third-party executable or firmware modifications are involved.

The vendor interface carries commands; hidapi reads interface 0. No kernel
driver is detached. All blocking operations have bounded timeouts.
"""
import logging
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)
VID, PID = 0x057E, 0x2069
COMMAND_INTERFACE = 1
ENDPOINT_OUT, ENDPOINT_IN = 0x02, 0x82
REPORT_ID = 0x09
MIN_BODY = 11
READ_TIMEOUT_MS = 100
START_TIMEOUT_S = 2.0
IDLE_TIMEOUT_S = 2.5


def frame(report, command, payload):
    """Frame the vendor command for transport USB (0x00)."""
    return bytes((report, 0x91, 0, command, 0, len(payload), 0, 0)) + payload


INIT = (
    frame(0x03, 0x0D, bytes((1, 0)) + bytes((255,)) * 6),
    frame(0x0C, 0x02, bytes((0x27, 0, 0, 0))),
    frame(0x0C, 0x04, bytes((0x27, 0, 0, 0))),
    frame(0x03, 0x0A, bytes((REPORT_ID, 0, 0, 0))),
)


def _modules():
    import hid
    import usb.backend.libusb1
    import usb.core
    import usb.util
    backend = None
    if getattr(sys, 'frozen', False):
        name = Path(sys.executable).resolve().parent.parent / 'Frameworks' / 'libusb-1.0.0.dylib'
        if name.is_file():
            backend = usb.backend.libusb1.get_backend(find_library=lambda _: str(name))
    return hid, usb.core, usb.util, backend


def report_body(data):
    data = bytes(data)
    if len(data) < MIN_BODY + 1 or data[0] != REPORT_ID:
        return None
    return data[1:]


class USBTransport:
    """One physical USB controller, no background reader or automatic re-pair.

    The caller serializes open/read/close on a worker thread. Ambiguous USB
    devices are skipped rather than attaching a different player's pad.
    """
    def __init__(self):
        self.device = None
        self.hid = None
        self.util = None
        self.claimed = False
        self.last_error = None

    def open(self, calibration_requests=(), parse_reply=None, led_command=None):
        """Return (first valid packet, calibration blocks) or None on failure."""
        self.last_error = None
        try:
            hid, core, self.util, backend = _modules()
            devices = list(core.find(find_all=True, idVendor=VID, idProduct=PID, backend=backend))
            if len(devices) != 1:
                if len(devices) > 1:
                    self.last_error = 'Multiple wired Switch 2 Pro Controllers; use Bluetooth with pinned addresses.'
                return None
            self.device = devices[0]
            self.util.claim_interface(self.device, COMMAND_INTERFACE)
            self.claimed = True
            for command in INIT:
                self.device.write(ENDPOINT_OUT, command, 750)
                try:
                    self.device.read(ENDPOINT_IN, 96, 180)
                except core.USBTimeoutError:
                    pass  # Some valid init commands are not acknowledged.
            blocks = []
            for address, command in calibration_requests:
                block = None
                if parse_reply:
                    try:
                        self.device.write(ENDPOINT_OUT, command, 500)
                        for _ in range(3):
                            reply = parse_reply(bytes(self.device.read(ENDPOINT_IN, 96, 250)))
                            if reply and reply[0] == address:
                                block = reply[1]
                                break
                    except Exception:
                        log.info('USB factory calibration unavailable for %#x', address)
                blocks.append(block)
            if led_command:
                try:
                    self.device.write(ENDPOINT_OUT, led_command, 500)
                    try:
                        self.device.read(ENDPOINT_IN, 96, 180)
                    except core.USBTimeoutError:
                        pass
                except Exception:
                    log.info('USB LED command unavailable')
            entries = hid.enumerate(VID, PID)
            candidates = list({e['path']: e for e in entries
                               if e.get('interface_number') == 0}.values())
            entries = list({e['path']: e for e in entries}.values())
            # Some macOS hidapi descriptors don't declare an interface number.
            if not candidates and len(entries) == 1 and entries[0].get('interface_number', -1) == -1:
                candidates = entries
            if len(candidates) != 1:
                raise RuntimeError('No unambiguous HID input interface')
            self.hid = hid.device()
            self.hid.open_path(candidates[0]['path'])
            deadline = time.monotonic() + START_TIMEOUT_S
            while time.monotonic() < deadline:
                first = self.read()
                if first is not None:
                    return first, blocks
            raise RuntimeError('Controller did not send a valid USB input report')
        except ImportError:
            self.last_error = 'Optional USB dependencies are unavailable'
        except Exception as exc:
            self.last_error = f'USB connection unavailable: {exc}'
        finally:
            # Successful open owns both handles until close. On every failure
            # (including a failed claim/interrupted init) release them here.
            if self.last_error or self.hid is None:
                self.close()
        return None

    def read(self):
        if self.hid is None:
            raise OSError('USB input is closed')
        return report_body(self.hid.read(96, READ_TIMEOUT_MS))

    def close(self):
        if self.hid is not None:
            try:
                self.hid.close()
            except Exception:
                log.exception('USB HID close failed')
            self.hid = None
        if self.device is not None:
            if self.claimed:
                try:
                    self.util.release_interface(self.device, COMMAND_INTERFACE)
                except Exception:
                    log.debug('USB interface already released')
            try:
                self.util.dispose_resources(self.device)
            except Exception:
                log.debug('USB resources already disposed')
        self.device = None
        self.claimed = False
