"""Read-only macOS evidence, independent of the bridge session and its output."""

import ctypes as ct
from functools import lru_cache

from usb_transport import PID, VID


def _bluetooth():
    # The class property avoids constructing a central manager (and prompting).
    from CoreBluetooth import CBManager

    return {0: "Not requested", 1: "Restricted", 2: "Denied", 3: "Allowed"}.get(
        int(CBManager.authorization()), "Unknown"
    )


def _keyboard():
    try:
        from ApplicationServices import AXIsProcessTrusted
    except ImportError:
        from HIServices import AXIsProcessTrusted
    return "Allowed" if AXIsProcessTrusted() else "Not allowed"


@lru_cache(maxsize=1)
def _registry():
    """Bind the public IOKitLib.h functions once. Mach names are 32-bit."""
    io = ct.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
    cf = ct.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cf.CFRetain.argtypes = [ct.c_void_p]
    cf.CFRetain.restype = ct.c_void_p
    io.IOServiceGetMatchingServices.argtypes = [
        ct.c_uint32, ct.c_void_p, ct.POINTER(ct.c_uint32)
    ]
    io.IOServiceGetMatchingServices.restype = ct.c_int
    io.IOIteratorNext.argtypes = [ct.c_uint32]
    io.IOIteratorNext.restype = ct.c_uint32
    io.IOObjectRelease.argtypes = [ct.c_uint32]
    io.IOObjectRelease.restype = ct.c_int
    return io, cf


def _has_hid(properties):
    """Query registered services only. Never open devices or read input events."""
    import objc
    from Foundation import NSDictionary

    io, cf = _registry()
    match = NSDictionary.dictionaryWithDictionary_({
        "IOProviderClass": "IOHIDDevice",
        "IOPropertyMatch": NSDictionary.dictionaryWithDictionary_(properties),
    })
    iterator = ct.c_uint32()
    # IOKit consumes one CF reference on both success and error. PyObjC still
    # owns its original reference, so transfer only the extra retain.
    owned = cf.CFRetain(objc.pyobjc_id(match))
    if io.IOServiceGetMatchingServices(0, owned, ct.byref(iterator)) != 0:
        raise OSError("IOKit registry query failed")
    try:
        service = io.IOIteratorNext(iterator.value)
        if service:
            io.IOObjectRelease(service)
        return bool(service)
    finally:
        io.IOObjectRelease(iterator.value)


def _controller():
    # Model-level evidence for any player. A GATT-only session may never
    # register an HID device. Neither outcome establishes input activity.
    found = _has_hid({"VendorID": VID, "ProductID": PID})
    return "HID detected" if found else "No HID match"


def permissions():
    return _read((("bluetooth", _bluetooth), ("keyboard", _keyboard)))


def snapshot():
    return _read((("bluetooth", _bluetooth), ("controller", _controller), ("keyboard", _keyboard)))


def _read(probes):
    """Call from the main thread. An unavailable probe cannot mask the others."""
    result = {}
    for key, probe in probes:
        try:
            result[key] = probe()
        except Exception:
            # Framework loading, TCC and registry queries can fail independently.
            result[key] = "Unknown"
    return result


def diagnostic_summary(app, version):
    """Build from specific state fields. Never parse logs, settings or exceptions."""
    import platform

    values = snapshot()
    state = app._current_state()
    transport = app.bridge.transport if state == "connected" else None
    rate = app.bridge.report_rate.snapshot()[0] if state == "connected" else 0
    dsu = "off"
    if app.dsu.running:
        dsu = f"listening ({app.dsu.client_count()} clients)"
    elif app.mappings.dsu_enabled:
        dsu = "unavailable"
    return "\n".join((
        f"Switch2Bridge {version} / macOS {platform.mac_ver()[0]}",
        f"Bridge: {state} / {transport if transport in ('BLE', 'USB') else '—'}",
        f"Input: {rate:.1f} reports/s",
        f"System: {values['controller']}",
        f"Bluetooth permission: {values['bluetooth']}",
        f"Accessibility: {values['keyboard']}",
        f"Keyboard muted: {app.bridge.keyboard_muted}",
        f"DSU: {dsu}",
    ))
