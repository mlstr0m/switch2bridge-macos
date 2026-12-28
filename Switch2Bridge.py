#!/usr/bin/env python3
"""
Switch2Bridge - macOS Menubar App
==================================

A clean menubar app to connect your Switch 2 Pro Controller
and use it with Ryujinx (or any other emulator that reads the keyboard).

Author: Aurélien Desert
License: MIT
"""

import argparse
import asyncio
import ipaddress
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ============================================================
# DEPENDENCY CHECK
# ============================================================

try:
    import rumps
except ImportError:
    print("❌ rumps not installed — run: pip install rumps")
    sys.exit(1)

try:
    from bleak import BleakClient, BleakScanner
except ImportError:
    print("❌ bleak not installed — run: pip install bleak")
    sys.exit(1)

try:
    from pynput.keyboard import Controller, Key
    keyboard = Controller()
except ImportError:
    print("❌ pynput not installed — run: pip install pynput")
    sys.exit(1)

from dsu_server import DSUServer
from report_rate import ReportRate
from usb_transport import IDLE_TIMEOUT_S, USBTransport

# hidapi on macOS retains its manager on the first calling thread. Keep USB
# handle operations on a single persistent native thread across sessions.
_USB_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="switch2-usb")

SMAppService = None
try:
    from ServiceManagement import SMAppService
except ImportError:
    pass  # "Start at Login" simply won't be offered


# ============================================================
# CONSTANTS
# ============================================================

APP_NAME = "Switch2Bridge"
APP_VERSION = "1.5.0"  # single source of truth — read by setup_app.py & build_dmg.sh
INPUT_CHAR_UUID = "7492866c-ec3e-4619-8258-32755ffcc0f9"
# …f8 streams the input reports of an AU-market controller that has no …f9
# at all (issue #15); ndeadly/switch2_controller_research also lists it as the
# Pro Controller input. Unlike …f9 it is probe-validated, not trusted outright.
KNOWN_INPUT_CHAR_UUIDS = (
    INPUT_CHAR_UUID,
    "7492866c-ec3e-4619-8258-32755ffcc0f8",
)

# Not every controller revision exposes that UUID (issue #15), so it is only the
# first candidate: when it is absent we probe the other notifiable
# characteristics and keep the one that actually streams input reports.
# Characteristics ending with the Bluetooth base UUID are SIG-assigned
# (battery level, device info…) and are probed last.
BLE_BASE_UUID_SUFFIX = "-0000-1000-8000-00805f9b34fb"
# Vendor UUIDs sharing this prefix belong to the same Nintendo block as
# INPUT_CHAR_UUID — likeliest place for a renumbered input characteristic.
VENDOR_UUID_PREFIX = "7492866c"
INPUT_PROBE_TIMEOUT = 3.0   # per candidate: how long to wait for a report
MAX_INPUT_PROBES = 8        # cap the worst-case identification time
MIN_REPORT_LEN = 11         # bytes needed to decode buttons + both sticks

ISSUES_URL = "https://github.com/mlstr0m/switch2bridge-macos/issues"

# Command channel (stick calibration read, player LEDs). The characteristic
# the README used to call "output" (…c0f8) is notify-only; commands go here.
# UUIDs: https://github.com/ndeadly/switch2_controller_research
#        (bluetooth_interface.md)
# Frame format, SPI read and player-light commands, factory calibration
# addresses and block layout adapted from the fork described in
# https://github.com/mlstr0m/switch2bridge-macos/issues/14 —
# https://github.com/kennethreitz/switch2bridge-macos/blob/975f329592a4ef56bd8ac2947d4d148eaf808fe0/controller_commands.py
# (MIT), itself based on https://github.com/darthcloud/BlueRetro/issues/1249.
# The addresses match SDL's driver (0x13080 + 0x28, 0x130C0 + 0x28):
# https://github.com/libsdl-org/SDL/blob/main/src/joystick/hidapi/SDL_hidapi_switch2.c
COMMAND_CHAR_UUID = "649d4ac9-8eb7-4e6c-af44-1ea54fe5f005"
RESPONSE_CHAR_UUID = "c765a961-d9d8-4d36-a20a-5315b111836a"
CMD_FRAME_LEN = 16
CMD_REQUEST = 0x91
REPORT_SPI, CMD_SPI_READ = 0x02, 0x04
REPORT_PLAYER_LIGHTS, CMD_SET_PLAYER_LIGHTS = 0x09, 0x07
FACTORY_STICK_LEFT = 0x000130A8
FACTORY_STICK_RIGHT = 0x000130E8
STICK_BLOCK_LEN = 9
COMMAND_REPLY_TIMEOUT = 0.8  # per SPI read
PLAYER_LIGHT_PATTERN = 0x01  # one bit per LED: player 1

# Sticks report 12-bit values; without a factory calibration we keep the
# nominal centre/half-range the bridge always used.
STICK_RAW_CENTER = 2048
STICK_RAW_HALF_RANGE = 2048

# Nintendo company identifiers seen in BLE advertisements:
# 0x0553 is the Bluetooth SIG assigned ID, 0x057E is Nintendo's USB VID
# (both observed in the wild depending on firmware)
NINTENDO_COMPANY_IDS = (0x0553, 0x057e)
# Switch 2 Pro Controller product ID 0x2069, little-endian as it appears on the wire
SWITCH2_PRO_PID_LE = b'\x69\x20'

SCAN_TIMEOUT = 5.0
CONNECT_TIMEOUT = 15.0
# Keep scanning this long on the first search — pairing-mode advertising is
# easy to miss with a single short window
INITIAL_SCAN_WINDOW = 30.0

CONFIG_DIR = Path.home() / "Library" / "Application Support" / "Switch2Bridge"
MAPPINGS_FILE = CONFIG_DIR / "mappings.json"

LOG_DIR = Path.home() / "Library" / "Logs" / "Switch2Bridge"
LOG_FILE = LOG_DIR / "bridge.log"
_log_handler = None


def setup_logging(config_path=None):
    """Log to ~/Library/Logs — called at startup, not at import, so importing
    the module (tests, tools) has no filesystem side effects.
    Configure rotating log file handler, named after the config file if specified."""
    global _log_handler, LOG_FILE
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if config_path:
        stem = Path(config_path).stem
        log_name = f"{stem}.log" if stem != "mappings" else "bridge.log"
    else:
        log_name = "bridge.log"
    LOG_FILE = LOG_DIR / log_name

    root = logging.getLogger()
    if _log_handler is not None and _log_handler in root.handlers:
        root.removeHandler(_log_handler)
        _log_handler.close()
    _log_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=1_000_000, backupCount=2
    )
    _log_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    root.addHandler(_log_handler)
    root.setLevel(logging.INFO)
    return LOG_FILE


log = logging.getLogger(__name__)


# ============================================================
# CONTROLLER PROTOCOL — command frames + stick calibration
# (sources: see COMMAND_CHAR_UUID above)
# ============================================================

def _command_frame(report_type, command, payload=b""):
    """<report_type> 0x91 0x00 <command> 0x00 0x08 0x00 0x00 <payload>, 16 bytes."""
    head = bytes([report_type, CMD_REQUEST, 0x00, command, 0x00, 0x08, 0x00, 0x00])
    return (head + payload).ljust(CMD_FRAME_LEN, b"\x00")


def spi_read_command(address, length):
    payload = bytes([length, 0x7E, 0x00, 0x00]) + address.to_bytes(4, "little")
    return _command_frame(REPORT_SPI, CMD_SPI_READ, payload)


def player_lights_command(pattern):
    return _command_frame(
        REPORT_PLAYER_LIGHTS, CMD_SET_PLAYER_LIGHTS, bytes([pattern & 0x0F])
    )


def parse_spi_reply(reply):
    """(address, data) for an SPI read reply, else None.

    The result byte (reply[5]) differs between transports/firmwares (0xF8 or
    0x78), so replies are matched on the echoed address instead.
    """
    if len(reply) < CMD_FRAME_LEN or reply[0] != REPORT_SPI or reply[3] != CMD_SPI_READ:
        return None
    length = reply[8]
    address = int.from_bytes(reply[12:16], "little")
    return address, bytes(reply[CMD_FRAME_LEN:CMD_FRAME_LEN + length])


def unpack_12bit_pair(chunk):
    """Three bytes -> two 12-bit values (the packing the stick reports use)."""
    return (chunk[0] | ((chunk[1] & 0x0F) << 8),
            ((chunk[1] & 0xF0) >> 4) | (chunk[2] << 4))


def decode_stick_block(data):
    """Factory calibration block -> (centre, +travel, -travel) as (x, y) pairs.

    Returns None when the block is missing, erased (all 0xFF) or implausible,
    so a controller without stored calibration keeps the defaults.
    """
    if data is None or len(data) < STICK_BLOCK_LEN:
        return None
    block = data[:STICK_BLOCK_LEN]
    if all(b == 0xFF for b in block):
        return None
    centre = unpack_12bit_pair(block[0:3])
    travel_pos = unpack_12bit_pair(block[3:6])
    travel_neg = unpack_12bit_pair(block[6:9])
    if not all(1200 < c < 2900 for c in centre):
        return None
    if not all(600 < t <= 2048 for t in travel_pos + travel_neg):
        return None
    return centre, travel_pos, travel_neg


class StickCalibration:
    """Per-axis centre and per-direction travel (travel is asymmetric)."""

    AXES = ("lx", "ly", "rx", "ry")

    def __init__(self):
        self.reset()

    def reset(self):
        self.centers = {a: STICK_RAW_CENTER for a in self.AXES}
        self.travel_pos = {a: STICK_RAW_HALF_RANGE for a in self.AXES}
        self.travel_neg = {a: STICK_RAW_HALF_RANGE for a in self.AXES}
        self.from_factory = False

    def apply_factory(self, left, right):
        """Adopt decoded blocks (None = keep defaults for that stick)."""
        applied = []
        for side, block in (("l", left), ("r", right)):
            if block is None:
                continue
            centre, travel_pos, travel_neg = block
            for i, coord in enumerate(("x", "y")):
                axis = side + coord
                self.centers[axis] = centre[i]
                self.travel_pos[axis] = travel_pos[i]
                self.travel_neg[axis] = travel_neg[i]
                applied.append(axis)
        if applied:
            self.from_factory = True
            log.info("factory stick calibration applied: %s", ", ".join(
                f"{a}=c{self.centers[a]}/+{self.travel_pos[a]}/-{self.travel_neg[a]}"
                for a in applied
            ))
        return bool(applied)

    def value(self, axis, raw):
        """Raw 12-bit reading -> [-1.0, 1.0]."""
        delta = raw - self.centers[axis]
        span = self.travel_pos[axis] if delta >= 0 else self.travel_neg[axis]
        return max(-1.0, min(1.0, delta / float(span)))


# ============================================================
# MAPPINGS — load/save user-editable JSON
# ============================================================

class Mappings:
    """User-editable button + stick mappings.

    Loaded from ~/Library/Application Support/Switch2Bridge/mappings.json.
    On first launch, the default mapping is written there so users can edit it.
    A value of null (or "<none>") leaves that button unmapped.
    """

    DEFAULT = {
        "version": 1,
        "buttons": {
            "A": "z", "B": "x", "X": "c", "Y": "v",
            "L": "q", "R": "e", "ZL": "1", "ZR": "3",
            "+": "p", "-": "m", "HOME": "h", "CAPT": "o",
            "C": None,
            "LS": "f", "RS": "g", "GL": "9", "GR": "0",
            "DUP": "<up>", "DDOWN": "<down>",
            "DLEFT": "<left>", "DRIGHT": "<right>",
        },
        "sticks": {
            "threshold": 0.5,
            "left":  {"up": "w", "down": "s", "left": "a", "right": "d"},
            "right": {"up": "i", "down": "k", "left": "j", "right": "l"},
        },
        "dsu": {
            "enabled": True,
            "host": "127.0.0.1",
            "port": 26760,
        },
        # ble:
        #   input_char: null = auto-detect. Set a 128-bit UUID to force the
        #               input-report characteristic of an unusual controller revision.
        #   address:    null = any Switch 2 Pro Controller. Set a BLE address /
        #               UUID to pin this instance to a specific controller.
        "ble": {
            "input_char": None,
            "address": None,
        },
        "connection": {"prefer_usb": False, "auto_connect": False},
    }

    BUTTON_NAMES = frozenset(DEFAULT["buttons"])
    STICK_DIRECTIONS = frozenset(("up", "down", "left", "right"))
    UUID_RE = re.compile(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )

    SPECIAL_KEYS = {
        "<up>": Key.up, "<down>": Key.down,
        "<left>": Key.left, "<right>": Key.right,
        "<space>": Key.space, "<enter>": Key.enter,
        "<esc>": Key.esc, "<tab>": Key.tab,
        "<backspace>": Key.backspace, "<delete>": Key.delete,
        "<home>": Key.home, "<end>": Key.end,
        "<pageup>": Key.page_up, "<pagedown>": Key.page_down,
        "<shift>": Key.shift, "<ctrl>": Key.ctrl,
        "<alt>": Key.alt, "<cmd>": Key.cmd,
    }
    SPECIAL_KEYS.update({f"<f{i}>": getattr(Key, f"f{i}") for i in range(1, 21)})

    THRESHOLD_MIN, THRESHOLD_MAX = 0.1, 0.9

    def __init__(self):
        self.buttons = {}
        self.stick_threshold = 0.5
        self.left_stick = {}
        self.right_stick = {}
        self.dsu_enabled = True
        self.dsu_host = "127.0.0.1"
        self.dsu_port = 26760
        self.input_char = None  # None = auto-detect the input characteristic
        self.ble_address = None  # None = connect to any matching controller
        self.prefer_usb = False
        self.auto_connect = False
        # Consumed by the UI tick: error → alert, warning → notification
        self.last_error = None
        self.last_warning = None

    # --- IO ---

    @classmethod
    def ensure_default_file(cls):
        MAPPINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        if not MAPPINGS_FILE.exists():
            cls._write_json(cls.DEFAULT)
            log.info("wrote default mappings to %s", MAPPINGS_FILE)

    @staticmethod
    def _write_json(cfg):
        """Atomic write: a crash mid-write can never leave a truncated file."""
        fd, tmp = tempfile.mkstemp(
            dir=MAPPINGS_FILE.parent, prefix=".mappings-", suffix=".json"
        )
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(cfg, f, indent=2)
            os.replace(tmp, MAPPINGS_FILE)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self):
        """Load mappings from disk, falling back to defaults on error.

        Returns True only when the file was read and applied cleanly.
        """
        self.last_error = None
        self.last_warning = None
        cfg = self.DEFAULT
        ok = True
        try:
            self.ensure_default_file()
            with open(MAPPINGS_FILE) as f:
                cfg = json.load(f)
        except Exception as e:
            log.exception("failed to read mappings.json")
            self.last_error = f"Could not read mappings.json: {e}\nUsing defaults."
            cfg = self.DEFAULT
            ok = False

        try:
            self._apply(cfg)
            log.info("mappings loaded from %s", MAPPINGS_FILE)
        except Exception as e:
            log.exception("invalid mappings.json")
            self.last_error = f"Invalid mappings.json: {e}\nUsing defaults."
            self._apply(self.DEFAULT)
            ok = False
        return ok

    # --- internals ---

    def _apply(self, cfg):
        buttons = cfg.get("buttons", {})
        sticks = cfg.get("sticks", {})
        if not isinstance(buttons, dict):
            raise ValueError('"buttons" must be an object')
        if not isinstance(sticks, dict):
            raise ValueError('"sticks" must be an object')

        warnings = []

        unknown = sorted(set(buttons) - self.BUTTON_NAMES)
        if unknown:
            warnings.append(f"Unknown button name(s) ignored: {', '.join(unknown)}")

        self.buttons = {
            name: self._parse_key(v)
            for name, v in buttons.items() if name in self.BUTTON_NAMES
        }

        try:
            threshold = float(sticks.get("threshold", 0.5))
        except (TypeError, ValueError):
            raise ValueError('"sticks.threshold" must be a number') from None
        clamped = min(max(threshold, self.THRESHOLD_MIN), self.THRESHOLD_MAX)
        if clamped != threshold:
            warnings.append(f"Stick threshold {threshold} out of range, using {clamped}")
        self.stick_threshold = clamped

        parsed_sticks = {}
        for side in ("left", "right"):
            side_cfg = sticks.get(side, {})
            if not isinstance(side_cfg, dict):
                raise ValueError(f'"sticks.{side}" must be an object')
            unknown = sorted(set(side_cfg) - self.STICK_DIRECTIONS)
            if unknown:
                warnings.append(
                    f"Unknown {side} stick direction(s) ignored: {', '.join(unknown)}"
                )
            parsed_sticks[side] = {
                d: self._parse_key(k)
                for d, k in side_cfg.items() if d in self.STICK_DIRECTIONS
            }
        self.left_stick = parsed_sticks["left"]
        self.right_stick = parsed_sticks["right"]

        dsu = cfg.get("dsu", {})
        if not isinstance(dsu, dict):
            raise ValueError('"dsu" must be an object')
        enabled = dsu.get("enabled", True)
        if not isinstance(enabled, bool):
            # bool("false") is True — never guess, fall back to the default
            warnings.append(
                f'"dsu.enabled" must be true or false, got {enabled!r}; using true'
            )
            enabled = True
        self.dsu_enabled = enabled
        self.dsu_host = str(dsu.get("host", "127.0.0.1")).strip() or "127.0.0.1"
        if not self._is_loopback(self.dsu_host):
            warnings.append(
                f"DSU server listens on {self.dsu_host}: other machines on the "
                "network can read the controller. Use 127.0.0.1 unless intended."
            )
        try:
            port = int(dsu.get("port", 26760))
        except (TypeError, ValueError):
            raise ValueError('"dsu.port" must be an integer') from None
        if not (1024 <= port <= 65535):
            warnings.append(f"DSU port {port} out of range, using 26760")
            port = 26760
        self.dsu_port = port

        ble = cfg.get("ble", {})
        if not isinstance(ble, dict):
            raise ValueError('"ble" must be an object')
        self.input_char = self._parse_uuid(ble.get("input_char"), warnings)
        self.ble_address = self._parse_address(ble.get("address"), warnings)
        connection = cfg.get("connection", {})
        if not isinstance(connection, dict):
            raise ValueError('"connection" must be an object')
        for key, default in (("prefer_usb", False), ("auto_connect", False)):
            value = connection.get(key, default)
            if not isinstance(value, bool):
                warnings.append(f'"connection.{key}" must be true or false; using {default}')
                value = default
            setattr(self, key, value)

        if warnings:
            self.last_warning = "\n".join(warnings)

    def set_dsu_enabled(self, enabled):
        """Persist the DSU toggle back into mappings.json (best effort)."""
        self.dsu_enabled = bool(enabled)
        self._persist("dsu", "enabled", self.dsu_enabled, "DSU toggle")

    def set_connection_preference(self, key, enabled):
        if key not in ("prefer_usb", "auto_connect"):
            raise ValueError("Unknown connection preference")
        setattr(self, key, bool(enabled))
        self._persist("connection", key, bool(enabled), key)

    def set_input_char(self, uuid):
        """Remember an auto-detected input characteristic (best effort)."""
        self.input_char = uuid
        self._persist("ble", "input_char", uuid, "input characteristic")

    def _persist(self, section, key, value, what):
        """Write one setting back into mappings.json without touching the rest."""
        try:
            self.ensure_default_file()
            with open(MAPPINGS_FILE) as f:
                cfg = json.load(f)
        except Exception:
            # Never clobber a corrupt (but user-authored) file with defaults —
            # the setting just won't persist until the file is fixed.
            log.exception("mappings.json unreadable, %s not persisted", what)
            return
        target = cfg.get(section)
        if not isinstance(target, dict):
            target = cfg[section] = {}
        target[key] = value
        try:
            self._write_json(cfg)
        except Exception:
            log.exception("could not write mappings.json to persist %s", what)

    @staticmethod
    def _is_loopback(host):
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False  # a hostname: can't tell, so warn

    @classmethod
    def _parse_address(cls, value, warnings):
        """None/empty means auto-detect; non-string warned about."""
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            warnings.append(
                f'"ble.address" must be a string or null, ignoring: {value!r}'
            )
            return None
        text = value.strip().lower()
        return text or None

    @classmethod
    def _parse_uuid(cls, value, warnings):
        """None/empty means auto-detect; anything not a UUID is warned about."""
        if value is None or value == "":
            return None
        text = str(value).strip().lower()
        if cls.UUID_RE.match(text):
            return text
        warnings.append(
            f'"ble.input_char" is not a 128-bit UUID, ignoring: {value!r}'
        )
        return None

    @classmethod
    def _parse_key(cls, value):
        if value is None or value == "<none>":
            return None
        if not isinstance(value, str):
            raise ValueError(f"key must be a string or null, got {type(value).__name__}")
        if value in cls.SPECIAL_KEYS:
            return cls.SPECIAL_KEYS[value]
        if len(value) == 1:
            # "Z" would be typed as shift+z by pynput; games expect the bare keycode
            if value != value.lower():
                log.info("normalizing uppercase mapping")
            return value.lower()
        raise ValueError(
            f"unknown key {value!r} (use a single character, null, or one of {sorted(cls.SPECIAL_KEYS)})"
        )


# ============================================================
# CONTROLLER BRIDGE (BLE + keyboard, runs in worker thread)
# ============================================================

class ControllerBridge:
    """BLE connection + keyboard input simulation."""

    def __init__(self, mappings: Mappings, dsu: DSUServer = None):
        self.mappings = mappings
        self.dsu = dsu
        self.is_connected = False
        self.is_searching = False
        self.is_connecting = False
        self.is_reconnecting = False
        self.controller_name = None
        self.packet_count = 0
        self.transport = None
        self.report_rate = ReportRate()
        self.calibration = StickCalibration()
        # Set by worker, consumed by the main-thread UI tick via take_*();
        # the lock makes read-and-clear atomic so no message is lost.
        self._msg_lock = threading.Lock()
        self._last_error = None
        self._last_notice = None
        self._watch_retry = False
        self._last_watch_error = None
        # Key state: which key each input source holds, and how many sources
        # hold each key (two buttons mapped to the same key must not release
        # it while one of them is still down). Reentrant: _set_stick_key
        # holds it across its read of _source_keys and the _set_key call.
        self._key_lock = threading.RLock()
        self.keyboard_muted = False
        self.input_sample = None
        self._source_keys = {}   # source name -> key currently held
        self._key_refs = {}      # key -> number of sources holding it
        self._client = None
        self._stop_event = threading.Event()
        self._thread = None
        self._loop = None
        self._task = None

    # --- worker -> UI messages ---

    @property
    def last_error(self):
        return self._last_error

    @last_error.setter
    def last_error(self, value):
        with self._msg_lock:
            if value and self._watch_retry:
                # Report a given failure once per watch session. A successful
                # connection resets the suppression; no repeated UI spam.
                if value == self._last_watch_error:
                    return
                self._last_watch_error = value
            self._last_error = value

    @property
    def last_notice(self):
        return self._last_notice

    @last_notice.setter
    def last_notice(self, value):
        with self._msg_lock:
            self._last_notice = value

    def take_error(self):
        with self._msg_lock:
            value, self._last_error = self._last_error, None
        return value

    def take_notice(self):
        with self._msg_lock:
            value, self._last_notice = self._last_notice, None
        return value

    # --- key dispatch ---

    def _press_ref(self, key):
        n = self._key_refs.get(key, 0)
        self._key_refs[key] = n + 1
        if n == 0:
            try:
                keyboard.press(key)
            except Exception as e:
                log.warning("keyboard.press failed: %s", e)

    def _release_ref(self, key):
        n = self._key_refs.get(key, 0)
        if n <= 1:
            self._key_refs.pop(key, None)
            try:
                keyboard.release(key)
            except Exception as e:
                log.warning("keyboard.release failed: %s", e)
        else:
            self._key_refs[key] = n - 1

    def _set_key(self, source, key, active):
        """Press/release `key` on behalf of `source` (a button or stick direction)."""
        with self._key_lock:
            if self.keyboard_muted:
                return
            prev = self._source_keys.get(source)
            if active and key is not None:
                if prev == key:
                    return
                if prev is not None:
                    self._release_ref(prev)
                self._source_keys[source] = key
                self._press_ref(key)
            else:
                if prev is None:
                    return
                del self._source_keys[source]
                self._release_ref(prev)

    def _release_stale_input(self):
        # Also runs when the main thread is occupied by a modal macOS prompt.
        with self._key_lock:
            if self._source_keys and self.input_sample and time.monotonic() - self.input_sample[0] > 2:
                self.set_keyboard_muted(True)

    def set_keyboard_muted(self, muted):
        """Keep DSU streaming while suppressing all keyboard output."""
        with self._key_lock:
            self.keyboard_muted = muted
            if muted:
                self.release_all_keys()

    def release_all_keys(self):
        with self._key_lock:
            for key in list(self._key_refs):
                try:
                    keyboard.release(key)
                except Exception as e:
                    log.warning("keyboard.release on cleanup failed: %s", e)
            self._key_refs.clear()
            self._source_keys.clear()

    def _set_stick_key(self, source, key, value):
        """Threshold with hysteresis: press above t, release below 0.8*t.

        Avoids key chatter when the stick hovers right at the threshold.
        """
        t = self.mappings.stick_threshold
        with self._key_lock:
            held = source in self._source_keys
            self._set_key(source, key, value > (t * 0.8 if held else t))

    # --- BLE input parser ---

    def _on_data(self, sender, data: bytes):
        if len(data) < MIN_REPORT_LEN:
            return



        b = self.mappings.buttons
        b2, b3, b4 = data[2], data[3], data[4]

        # face buttons (byte 2)
        self._set_key('B', b.get('B'), b2 & 0x01)
        self._set_key('A', b.get('A'), b2 & 0x02)
        self._set_key('Y', b.get('Y'), b2 & 0x04)
        self._set_key('X', b.get('X'), b2 & 0x08)
        self._set_key('R', b.get('R'), b2 & 0x10)
        self._set_key('ZR', b.get('ZR'), b2 & 0x20)
        self._set_key('+', b.get('+'), b2 & 0x40)
        self._set_key('RS', b.get('RS'), b2 & 0x80)

        # d-pad + left shoulder/trigger (byte 3)
        self._set_key('DDOWN', b.get('DDOWN'), b3 & 0x01)
        self._set_key('DRIGHT', b.get('DRIGHT'), b3 & 0x02)
        self._set_key('DLEFT', b.get('DLEFT'), b3 & 0x04)
        self._set_key('DUP', b.get('DUP'), b3 & 0x08)
        self._set_key('L', b.get('L'), b3 & 0x10)
        self._set_key('ZL', b.get('ZL'), b3 & 0x20)
        self._set_key('-', b.get('-'), b3 & 0x40)
        self._set_key('LS', b.get('LS'), b3 & 0x80)

        # special (byte 4): 0x01 Home, 0x02 Capture, 0x04 GR, 0x08 GL, 0x10 C
        # Sources (all agree): ndeadly/switch2_controller_research
        # hid_reports.md; esp-cpp/espp PR #765 switch2_pro_report.hpp;
        # hardware capture in mlstr0m/switch2bridge-macos issue #14.
        self._set_key('HOME', b.get('HOME'), b4 & 0x01)
        self._set_key('CAPT', b.get('CAPT'), b4 & 0x02)
        self._set_key('GR', b.get('GR'), b4 & 0x04)
        self._set_key('GL', b.get('GL'), b4 & 0x08)
        self._set_key('C', b.get('C'), b4 & 0x10)

        # sticks: 12-bit packed across bytes 5-10
        lx_raw = data[5] | ((data[6] & 0x0F) << 8)
        ly_raw = ((data[6] & 0xF0) >> 4) | (data[7] << 4)
        rx_raw = data[8] | ((data[9] & 0x0F) << 8)
        ry_raw = ((data[9] & 0xF0) >> 4) | (data[10] << 4)

        # factory calibration when it could be read, nominal range otherwise
        cal = self.calibration
        lx = cal.value('lx', lx_raw)
        ly = cal.value('ly', ly_raw)
        rx = cal.value('rx', rx_raw)
        ry = cal.value('ry', ry_raw)

        # Publish one immutable sample only after successful decoding.
        self.input_sample = (time.monotonic(), b2, b3, b4, lx, ly, rx, ry)
        self.packet_count += 1
        self.report_rate.observe()

        ls = self.mappings.left_stick
        rs = self.mappings.right_stick

        self._set_stick_key('ls_up',    ls.get('up'),    ly)
        self._set_stick_key('ls_down',  ls.get('down'),  -ly)
        self._set_stick_key('ls_left',  ls.get('left'),  -lx)
        self._set_stick_key('ls_right', ls.get('right'), lx)

        self._set_stick_key('rs_up',    rs.get('up'),    ry)
        self._set_stick_key('rs_down',  rs.get('down'),  -ry)
        self._set_stick_key('rs_left',  rs.get('left'),  -rx)
        self._set_stick_key('rs_right', rs.get('right'), rx)

        # forward everything to the DSU server (true analog for emulators)
        if self.dsu is not None and self.dsu.running:
            self.dsu.push(
                {
                    'B': b2 & 0x01, 'A': b2 & 0x02, 'Y': b2 & 0x04, 'X': b2 & 0x08,
                    'R': b2 & 0x10, 'ZR': b2 & 0x20, '+': b2 & 0x40, 'RS': b2 & 0x80,
                    'DDOWN': b3 & 0x01, 'DRIGHT': b3 & 0x02, 'DLEFT': b3 & 0x04,
                    'DUP': b3 & 0x08, 'L': b3 & 0x10, 'ZL': b3 & 0x20,
                    '-': b3 & 0x40, 'LS': b3 & 0x80,
                    'HOME': b4 & 0x01, 'CAPT': b4 & 0x02,
                },
                lx, ly, rx, ry,
            )

    # --- discovery ---

    async def _find_controller(self, timeout=SCAN_TIMEOUT):
        """Returns (address, name) or (None, None)."""
        devices = await BleakScanner.discover(timeout=timeout, return_adv=True)
        target_addr = (self.mappings.ble_address or "").strip().lower()
        for address, (device, adv) in devices.items():
            if target_addr and address.lower() != target_addr:
                continue
            # Primary: Nintendo company ID is the dict key in bleak's manufacturer_data
            for cid in NINTENDO_COMPANY_IDS:
                payload = adv.manufacturer_data.get(cid)
                if payload and SWITCH2_PRO_PID_LE in payload:
                    return address, device.name or "Switch 2 Pro Controller"
            # Fallback: some macOS BLE stacks expose name without manufacturer data
            if device.name and "Pro Controller" in device.name:
                return address, device.name
        # Never retain bystanders' names, addresses, RSSI or payloads.
        log.info("scan: no controller among %d device(s)", len(devices))
        return None, None

    # --- input characteristic resolution ---

    @staticmethod
    def _gatt_chars(client):
        """[(service_uuid, characteristic)] for every discovered characteristic."""
        services = getattr(client, "services", None)
        if services is None:
            return []
        raw = getattr(services, "services", None)
        iterable = raw.values() if isinstance(raw, dict) else services
        out = []
        for svc in iterable:
            svc_uuid = str(getattr(svc, "uuid", "?")).lower()
            for char in getattr(svc, "characteristics", ()) or ():
                out.append((svc_uuid, char))
        return out

    def _log_gatt(self, client):
        """Dump the GATT table — this is what identifies an unknown revision."""
        try:
            entries = [
                f"{svc}/{str(char.uuid).lower()}"
                f"[{','.join(getattr(char, 'properties', ()) or ())}]"
                for svc, char in self._gatt_chars(client)
            ]
            log.info(
                "GATT: %d characteristic(s): %s",
                len(entries), " ".join(entries) or "none",
            )
        except Exception:
            log.exception("could not dump the GATT table")

    @staticmethod
    def _can_notify(char):
        props = {str(p).lower() for p in (getattr(char, "properties", ()) or ())}
        return bool(props & {"notify", "indicate"})

    @classmethod
    def _notifiable_uuids(cls, client):
        return {
            str(char.uuid).lower()
            for _svc, char in cls._gatt_chars(client) if cls._can_notify(char)
        }

    @classmethod
    def _probe_candidates(cls, client):
        """Notifiable characteristics, likeliest input reporter first."""
        known, vendor_block, vendor, standard = [], [], [], []
        for _svc, char in cls._gatt_chars(client):
            if not cls._can_notify(char):
                continue
            uuid = str(char.uuid).lower()
            if uuid == INPUT_CHAR_UUID:
                continue  # trusted without probing, before we get here
            if uuid in KNOWN_INPUT_CHAR_UUIDS:
                known.append(uuid)
            elif uuid.endswith(BLE_BASE_UUID_SUFFIX):
                standard.append(uuid)
            elif uuid.startswith(VENDOR_UUID_PREFIX):
                vendor_block.append(uuid)
            else:
                vendor.append(uuid)
        return (known + vendor_block + vendor + standard)[:MAX_INPUT_PROBES]

    async def _probe_input_char(self, client, uuid):
        """Subscribe briefly: True if it streams reports we can decode."""
        loop = asyncio.get_running_loop()
        got_report = asyncio.Event()

        def _sniff(_sender, data):
            if len(data) >= MIN_REPORT_LEN:
                loop.call_soon_threadsafe(got_report.set)

        try:
            await client.start_notify(uuid, _sniff)
        except Exception as e:
            log.info("probe %s: start_notify refused (%s)", uuid, e)
            return False
        try:
            await asyncio.wait_for(got_report.wait(), INPUT_PROBE_TIMEOUT)
            return True
        except asyncio.TimeoutError:
            log.info(
                "probe %s: no %d+ byte report within %.0f s",
                uuid, MIN_REPORT_LEN, INPUT_PROBE_TIMEOUT,
            )
            return False
        finally:
            try:
                await client.stop_notify(uuid)
            except Exception as e:
                log.info("probe %s: stop_notify failed (%s)", uuid, e)

    async def _resolve_input_char(self, client):
        """UUID of the characteristic streaming input reports, or None.

        Order: the UUID pinned in mappings.json, then the documented one, then
        a probe of every other notifiable characteristic (other known UUIDs
        first) — controller revisions renumber it (issue #15). Sets last_error
        when nothing works.
        """
        notifiable = self._notifiable_uuids(client)

        pinned = self.mappings.input_char
        if pinned:
            if pinned in notifiable:
                log.info("using pinned input characteristic %s", pinned)
                return pinned
            log.warning(
                "pinned input characteristic %s absent or not notifiable, "
                "re-detecting", pinned,
            )

        if INPUT_CHAR_UUID in notifiable:
            return INPUT_CHAR_UUID

        candidates = self._probe_candidates(client)
        log.info(
            "%s absent — probing %d candidate(s): %s",
            INPUT_CHAR_UUID, len(candidates), ", ".join(candidates) or "none",
        )
        if candidates:
            # Some firmwares only report on change, so ask for input while
            # we listen — an idle controller looks like a silent characteristic.
            self.last_notice = (
                "Unknown controller revision — identifying it, move the sticks…"
            )
        for uuid in candidates:
            if self._stop_event.is_set():
                return None
            if await self._probe_input_char(client, uuid):
                log.info("adopted input characteristic %s", uuid)
                # Remember it so the next connect skips the probing entirely.
                self.mappings.set_input_char(uuid)
                self.last_notice = f"New controller revision — using {uuid[:8]}…"
                return uuid

        self.last_error = (
            "Connected, but no characteristic streamed readable input.\n"
            "Retry while moving a stick. If it still fails, share a redacted "
            f"summary from Copy Diagnostics at {ISSUES_URL}."
        )
        return None

    # --- command channel: calibration + player LED ---

    async def _configure_controller(self, client):
        """Read the factory stick calibration and light player LED 1.

        Best effort: a controller that doesn't answer keeps the nominal
        stick range, and nothing here can fail the connection.
        """
        replies = asyncio.Queue()

        def on_reply(_sender, payload):
            replies.put_nowait(bytes(payload))

        try:
            await client.start_notify(RESPONSE_CHAR_UUID, on_reply)
        except Exception as e:
            log.info("command channel unavailable (%s); nominal stick range", e)
            return

        async def spi_read(address, length):
            while not replies.empty():
                replies.get_nowait()
            await client.write_gatt_char(
                COMMAND_CHAR_UUID, spi_read_command(address, length), response=False
            )
            for _ in range(3):  # only the reply echoing our address counts
                try:
                    reply = await asyncio.wait_for(
                        replies.get(), COMMAND_REPLY_TIMEOUT
                    )
                except asyncio.TimeoutError:
                    return None
                parsed = parse_spi_reply(reply)
                if parsed and parsed[0] == address:
                    return parsed[1]
            return None

        try:
            left = decode_stick_block(
                await spi_read(FACTORY_STICK_LEFT, STICK_BLOCK_LEN))
            right = decode_stick_block(
                await spi_read(FACTORY_STICK_RIGHT, STICK_BLOCK_LEN))
            if not self.calibration.apply_factory(left, right):
                log.info("no usable factory stick calibration; nominal range")
            await client.write_gatt_char(
                COMMAND_CHAR_UUID, player_lights_command(PLAYER_LIGHT_PATTERN),
                response=False,
            )
        except Exception:  # CancelledError is a BaseException: still propagates
            log.exception("controller configuration failed; continuing")
        finally:
            try:
                await client.stop_notify(RESPONSE_CHAR_UUID)
            except Exception:
                pass

    # --- main async routine ---

    async def _session(self, address, name, reconnected=False):
        """Connect and stream input until disconnect/stop.

        Returns True once input streaming was reached (used to decide whether
        an auto-reconnect is worth attempting). On failure, last_error is set.
        """
        client = BleakClient(address, timeout=CONNECT_TIMEOUT)
        self.transport = "BLE"
        self.report_rate.reset()
        self._client = client
        self.is_connecting = True
        notifying = None  # UUID we subscribed to, for the teardown below
        accepting_reports = True

        def on_report(sender, data):
            if accepting_reports and not self._stop_event.is_set():
                self._on_data(sender, data)
        try:
            try:
                await client.connect()
            except Exception as e:
                log.exception("connect failed")
                self.last_error = f"Connection error: {e}"
                return False
            if not client.is_connected:
                self.last_error = "Failed to connect to controller."
                return False

            self._log_gatt(client)
            input_char = await self._resolve_input_char(client)
            if input_char is None:
                return False  # last_error already set

            self.calibration.reset()  # a different controller may reconnect
            try:
                await client.start_notify(input_char, on_report)
                notifying = input_char
            except Exception as e:
                log.exception("start_notify failed")
                self.last_error = f"Connection error: {e}"
                return False

            self.controller_name = name
            self.is_connecting = False
            self.is_connected = True
            self.is_reconnecting = False
            if self.dsu is not None:
                self.dsu.set_connected(True)
            self._last_watch_error = None
            log.info("connected to %s @ %s", name, address)
            if reconnected:
                self.last_notice = f"Reconnected to {name}"

            await self._configure_controller(client)

            while not self._stop_event.is_set() and client.is_connected:
                self._release_stale_input()
                await asyncio.sleep(0.1)
            return True
        finally:
            accepting_reports = False  # late bleak callbacks cannot re-press a key
            if notifying:
                self.set_keyboard_muted(True)
            self.is_connecting = False
            self.is_connected = False
            self.controller_name = None
            self._client = None
            self.transport = None
            self.report_rate.reset()
            self.input_sample = None
            if self.dsu is not None:
                self.dsu.set_connected(False)
            self.release_all_keys()
            try:
                if notifying and client.is_connected:
                    await client.stop_notify(notifying)
            except Exception as e:
                log.warning("BLE stop_notify error: %s", e)
            try:
                # Always disconnect: also cancels a pending CoreBluetooth
                # connection attempt if we were cancelled mid-connect.
                await client.disconnect()
            except Exception as e:
                log.warning("BLE disconnect error: %s", e)

    @staticmethod
    def _scan_error_message(exc):
        """Turn a bleak scan failure into an actionable message."""
        text = str(exc).lower()
        if "unauthorized" in text or "not authorized" in text or "denied" in text:
            return (
                "macOS refused Bluetooth access. Grant it in System Settings → "
                "Privacy & Security → Bluetooth.\nWhen running from source, the "
                "permission belongs to Terminal (or your Python), not the app."
            )
        if "turned off" in text or "powered off" in text:
            return "Bluetooth is turned off. Enable it in Control Center and retry."
        return f"Bluetooth scan failed: {exc}"

    def usb_allowed(self):
        # A BLE-pinned config belongs to one player; never silently attach
        # that instance to some other controller plugged into USB.
        return self.mappings.prefer_usb and self.mappings.ble_address is None

    @staticmethod
    async def _usb_call(fn, *args):
        # A cancelled coroutine must wait for the bounded native operation
        # before closing its handle; never close a handle while read is active.
        task = asyncio.get_running_loop().run_in_executor(_USB_EXECUTOR, partial(fn, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await task
            except Exception:
                log.debug("USB operation stopped", exc_info=True)
            raise

    async def _usb_session(self, reconnected=False):
        if not self.usb_allowed():
            return False
        transport = USBTransport()
        self.is_connecting = True
        reached_stream = False
        try:
            result = await self._usb_call(
                transport.open,
                tuple((address, spi_read_command(address, STICK_BLOCK_LEN))
                      for address in (FACTORY_STICK_LEFT, FACTORY_STICK_RIGHT)),
                parse_spi_reply, player_lights_command(PLAYER_LIGHT_PATTERN),
            )
            if result is None:
                if transport.last_error:
                    log.info("%s; trying Bluetooth", transport.last_error)
                return False
            if self._stop_event.is_set():
                return False
            packet, blocks = result
            self.calibration.reset()
            self.calibration.apply_factory(*(decode_stick_block(b) for b in blocks))
            self.report_rate.reset()
            self.input_sample = None
            self.transport = "USB"
            self.controller_name = "Switch 2 Pro Controller"
            self.is_connecting = False
            self.is_searching = False
            self.is_connected = True
            self.is_reconnecting = False
            if self.dsu is not None:
                self.dsu.set_connected(True, transport="USB")
            reached_stream = True
            self._last_watch_error = None
            log.info("connected over USB")
            if reconnected:
                self.last_notice = "Reconnected over USB"
            last = time.monotonic()
            self._on_data(None, packet)
            while not self._stop_event.is_set():
                packet = await self._usb_call(transport.read)
                if self._stop_event.is_set():
                    break
                if packet is not None:
                    last = time.monotonic()
                    self._on_data(None, packet)
                elif time.monotonic() - last >= IDLE_TIMEOUT_S:
                    log.info("USB input timed out")
                    break
            return reached_stream
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("USB transport failed")
            return reached_stream
        finally:
            if reached_stream:
                self.set_keyboard_muted(True)
            # Clear state and keys before the first await: cancellation during
            # libusb/HID close must never leave input pressed or UI connected.
            self.is_connecting = False
            self.is_connected = False
            self.controller_name = None
            self.transport = None
            self.report_rate.reset()
            self.input_sample = None
            if self.dsu is not None:
                self.dsu.set_connected(False)
            self.release_all_keys()
            # Reads and initialization are finished before closing.
            await self._usb_call(transport.close)

    async def _connect_async(self, watch=False):
        was_connected = False
        retry_delay = 1.0
        deadline = time.monotonic() + INITIAL_SCAN_WINDOW

        def should_continue():
            # Re-read consent after asynchronous work. A manual search can
            # become a watch, but revoking a watch must end this worker.
            nonlocal watch
            enabled = self.mappings.auto_connect
            if self._stop_event.is_set() or (watch and not enabled):
                return False
            watch = enabled
            self._watch_retry = enabled
            return True

        try:
            while should_continue():
                self.is_searching = True
                self.packet_count = 0
                wired = await self._usb_session(reconnected=was_connected)
                if not should_continue():
                    return
                if wired:
                    if not watch:
                        return
                    was_connected = True
                    retry_delay = 1.0
                    self.is_reconnecting = True
                    self.last_notice = "Wired controller disconnected — reconnecting…"
                    await asyncio.sleep(0.5)
                    continue
                try:
                    address, name = await self._find_controller()
                except Exception as e:
                    if not should_continue():
                        return
                    log.warning("BLE scan failed: %s", e)
                    self.last_error = self._scan_error_message(e)
                    if not watch:
                        return
                    # Surface the first distinct failure and back off while
                    # keeping the opt-in USB watch usable.
                    retry_delay = min(15.0, max(3.0, retry_delay * 2))
                    await asyncio.sleep(retry_delay)
                    continue

                if not should_continue():
                    return

                streamed = False
                if address:
                    self.is_searching = False
                    streamed = await self._session(
                        address, name, reconnected=was_connected
                    )

                if not should_continue():
                    return

                if streamed:
                    if not watch:
                        return
                    was_connected = True
                    retry_delay = 1.0
                    self.is_reconnecting = True
                    self.last_notice = "Controller disconnected — reconnecting…"
                    log.info("connection dropped, entering reconnect loop")
                    continue

                if address and not watch:
                    # Found it but couldn't connect — surface and stop.
                    return

                if not watch and time.monotonic() > deadline:
                    self.last_error = (
                        "Controller not found after 30 s. Hold the small "
                        "SYNC button until the lights flash during the search."
                    )
                    return

                # An unsuccessful BLE session cleared this flag. Keep Cancel
                # available while the same worker waits for its next attempt.
                self.is_searching = True
                retry_delay = min(15.0, retry_delay * 2) if watch and address else 1.0
                await asyncio.sleep(retry_delay)
        except asyncio.CancelledError:
            log.info("bridge task cancelled")
        finally:
            self._watch_retry = False
            self.is_searching = False
            self.is_reconnecting = False

    # --- public API ---

    @property
    def is_stopping(self):
        return (
            self._stop_event.is_set()
            and self._thread is not None
            and self._thread.is_alive()
        )

    def connect(self, watch=False):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_watch_error = None
        self.last_error = None
        self.last_notice = None

        def run():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            try:
                self._task = loop.create_task(self._connect_async(watch=watch))
                try:
                    loop.run_until_complete(self._task)
                except asyncio.CancelledError:
                    pass
            finally:
                self._task = None
                self._loop = None
                try:
                    loop.run_until_complete(loop.shutdown_asyncgens())
                except Exception:
                    pass
                loop.close()

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def disconnect(self, wait=False, timeout=2.0):
        if not self._stop_event.is_set():
            self._stop_event.set()
            # Interrupt whatever the worker is awaiting (scan, connect, stream)
            loop, task = self._loop, self._task
            if loop is not None and task is not None:
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except RuntimeError:
                    pass  # loop already closed
        if wait and self._thread and self._thread.is_alive():
            self._thread.join(timeout)


# ============================================================
# MENUBAR APP
# ============================================================

class Switch2BridgeApp(rumps.App):
    """
    Menu items are constructed once, then mutated in place via .title.
    We never call self.menu.clear() or reassign self.menu after init — doing
    so dismisses the open dropdown on every Timer tick.
    """

    REFRESH_INTERVAL = 1.0

    def __init__(self):
        from Foundation import NSBundle
        self.assets = Path(NSBundle.mainBundle().resourcePath())
        if not (self.assets / "menu-idle.png").is_file():
            self.assets = Path(__file__).parent / "docs"
        super().__init__(APP_NAME, icon=str(self.assets / "menu-idle.png"), template=True, quit_button=None)

        self.mappings = Mappings()
        self.mappings.load()
        self.dsu = DSUServer(self.mappings.dsu_host, self.mappings.dsu_port)
        self.bridge = ControllerBridge(self.mappings, self.dsu)

        # Keyboard output requires an explicit choice for each live connection.
        self.bridge.set_keyboard_muted(True)
        self.welcome = None
        self._welcome_pending = False
        self._manual_stop = False
        self._activity = None
        # Long-lived menu items
        self.dashboard = None
        self.open_on_launch = False
        self._dashboard_item = rumps.MenuItem("Details…", callback=self._show_dashboard, key="d")
        self._status_item = rumps.MenuItem("○ Not connected")
        self._detail_item = rumps.MenuItem(" ")
        self._action_item = rumps.MenuItem("Connect Controller", callback=self._on_action)
        self._mute_item = rumps.MenuItem("Keyboard Output", callback=self._toggle_mute)
        self._mapping_item = rumps.MenuItem("Button Mapping…", callback=self._show_mapping)
        self._reveal_item = rumps.MenuItem("Show Mappings File", callback=self._reveal_mappings)
        self._reload_item = rumps.MenuItem("Reload Mappings", callback=self._reload_mappings)
        self._dsu_item = rumps.MenuItem("DSU server", callback=self._toggle_dsu)
        self._usb_item = rumps.MenuItem("Prefer wired USB", callback=self._toggle_usb)
        self._auto_item = rumps.MenuItem("Auto-connect on launch", callback=self._toggle_auto)
        self._login_item = rumps.MenuItem("Start at Login", callback=self._toggle_login)
        self._diagnostics_item = rumps.MenuItem("Copy Diagnostics", callback=self._copy_diagnostics)
        self._logs_item = rumps.MenuItem("Open Logs…", callback=self._open_logs)
        self._version_item = rumps.MenuItem(f"{APP_NAME} v{APP_VERSION}")
        self._quit_item = rumps.MenuItem("Quit", callback=self._on_quit, key="q")

        self._test_item = rumps.MenuItem("Input Test…", callback=self._show_test, key="t")
        self._settings_item = rumps.MenuItem("Settings…", callback=self._show_settings, key=",")
        self._options_item = rumps.MenuItem("Options")
        self._options_item.update([
            self._login_item, self._auto_item, self._usb_item, self._dsu_item, None,
            self._mapping_item, self._reveal_item, self._reload_item, None,
            self._diagnostics_item, self._logs_item, self._version_item,
        ])
        self.menu = [
            self._status_item, self._detail_item, None,
            self._action_item, self._mute_item, None,
            self._test_item, self._settings_item, self._dashboard_item, self._options_item,
            None, self._quit_item,
        ]
        self._mute_item._menuitem.setToolTip_("Send mapped keys to the focused app until the connection ends.")
        self._sync_dsu()
        self._sync_connection_preferences()
        self._sync_login_item()

        self._started = False
        # Short error shown in the dropdown while idle — notifications are
        # unreliable when running from source, the menu is always visible
        self._idle_note = None
        self._refresh_menu()

        self._timer = rumps.Timer(self._tick, self.REFRESH_INTERVAL)
        self._timer.start()
        # Continue refreshing safety state while AppKit tracks the status menu.
        from AppKit import NSEventTrackingRunLoopMode, NSRunLoop
        NSRunLoop.currentRunLoop().addTimer_forMode_(self._timer._nstimer, NSEventTrackingRunLoopMode)
        self._resume = False
        self._sleeping = False
        rumps.events.on_sleep.register(self._sleep)
        rumps.events.on_wake.register(self._wake)
        rumps.events.before_quit.register(self._shutdown)

    def _show_dashboard(self, _):
        self._open_page(0)

    def _show_test(self, _):
        self._open_page(1)

    def _show_settings(self, _):
        self._open_page(2)

    def _open_page(self, page):
        if self.dashboard is None:
            from dashboard import Dashboard
            self.dashboard = Dashboard(self)
        self.dashboard.tabs.setSelectedSegment_(page)
        self.dashboard.show()
        self._refresh_menu()
        log.info("dashboard visible=%s", self.dashboard.window.isVisible())

    def finish_welcome(self, connect, auto):
        from Foundation import NSUserDefaults
        self._welcome_pending = False
        NSUserDefaults.standardUserDefaults().setBool_forKey_(True, "Switch2BridgeFirstRunComplete")
        if connect:
            if auto != self.mappings.auto_connect:
                self.mappings.set_connection_preference("auto_connect", auto)
                self._sync_connection_preferences()
            if self._current_state() == "idle":
                self._on_action(None)

    def _sleep(self):
        if not self._sleeping:
            self._resume = (not self._manual_stop and self.mappings.auto_connect
                            and self._current_state() not in ("idle", "stopping"))
            self._sleeping = True
            self.bridge.set_keyboard_muted(True)
            self.bridge.disconnect()

    def _wake(self):
        self._sleeping = False

    def _shutdown(self):
        self._resume = False
        self.bridge.set_keyboard_muted(True)
        self.bridge.disconnect(wait=True, timeout=2.0)
        self.bridge.release_all_keys()
        self.dsu.stop()

    # --- state machine ---

    def _current_state(self):
        if self.bridge.is_stopping:
            return 'stopping'
        if self.bridge.is_connected:
            return 'connected'
        if self.bridge.is_reconnecting:
            return 'reconnecting'
        if self.bridge.is_connecting:
            return 'connecting'
        if self.bridge.is_searching:
            return 'searching'
        return 'idle'

    def _refresh_menu(self):
        import system_status
        from dashboard import presentation
        permissions = system_status.permissions()
        state = self._current_state()
        wired = self.bridge.usb_allowed()
        rate = self.bridge.report_rate.snapshot()[0] if state == "connected" else 0
        receiving = state == "connected" and rate > 0
        trusted = permissions["keyboard"] == "Allowed"
        testing = self.dashboard and self.dashboard.testing
        sample = self.bridge.input_sample
        stale = not sample or time.monotonic() - sample[0] > 2
        if not self.bridge.keyboard_muted and (state != "connected" or stale or not trusted or testing):
            self.bridge.set_keyboard_muted(True)
        title, hint, action = presentation(
            state, self.bridge.transport, rate, self._idle_note, self.mappings.auto_connect,
            wired, permissions["bluetooth"])
        denied = state == "idle" and not wired and permissions["bluetooth"] == "Denied"
        restricted = state == "idle" and not wired and permissions["bluetooth"] == "Restricted"
        icon = "linked" if receiving else "idle" if state in ("idle", "stopping") else "search"
        if icon != self._activity:
            self.icon = str(self.assets / f"menu-{icon}.png")
            self._activity = icon
        self._status_item.title = "Switch 2 Pro Controller"
        if state == "connected":
            detail = f"{self.bridge.transport or 'Bridge'} · {title}"
        elif state == "idle" and not denied and not restricted and not self._idle_note:
            detail = "Not connected"
        elif state == "searching" and not self._idle_note and not wired:
            detail = "Searching… Hold SYNC until the lights flash"
        else:
            detail = title
        self._detail_item.title = detail
        self._detail_item._menuitem.setToolTip_(hint)
        self._action_item.title = "Bluetooth Settings…" if denied else action
        self._action_item.set_callback(None if restricted or state == "stopping" else
                                       self._open_bluetooth if denied else self._on_action)
        self._mute_item.title = ("Keyboard Off During Test" if testing else
                                 "Keyboard Output" if trusted else "Allow Keyboard Access…")
        self._mute_item.state = int(not self.bridge.keyboard_muted)
        self._mute_item.set_callback(None if testing or (trusted and not receiving and self.bridge.keyboard_muted) else self._toggle_mute)
        status = getattr(getattr(self, "_nsapp", None), "nsstatusitem", None)
        if status is not None:
            button = status.button()
            button.setAccessibilityLabel_(f"{APP_NAME}, {detail}")
            button.setToolTip_(f"{APP_NAME} · {detail}")

    @staticmethod
    def _open_bluetooth(_):
        from dashboard import Dashboard
        Dashboard.settings("Bluetooth")

    def _tick(self, _):
        """Runs every REFRESH_INTERVAL on the main thread."""
        if self._sleeping:
            return
        if self._resume and self._current_state() == "idle":
            self._resume = False
            if self.mappings.auto_connect and not self._manual_stop:
                self.bridge.connect(watch=True)
        if not self._started:
            self._started = True
            from Foundation import NSUserDefaults
            defaults = NSUserDefaults.standardUserDefaults()
            if self.open_on_launch:
                self._show_dashboard(None)
            elif not defaults.boolForKey_("Switch2BridgeFirstRunComplete"):
                from welcome import Welcome
                self.welcome = Welcome(self)
                self._welcome_pending = True
                self.welcome.show()
                log.info("welcome visible=%s", self.welcome.window.isVisible())
            self._surface_mappings_messages()
            if self.mappings.auto_connect and not self._welcome_pending and not self._manual_stop:
                self.bridge.connect(watch=True)

        err = self.bridge.take_error()
        if err:
            log.warning("user-visible bridge error: %s", err)
            self._idle_note = err.splitlines()[0]

        notice = self.bridge.take_notice()
        if notice:
            log.info("user-visible bridge notice: %s", notice)

        if self.dsu.last_error:
            err = self.dsu.last_error
            self.dsu.last_error = None
            log.warning("user-visible DSU error: %s", err)

        state = self._current_state()
        if state == "connected":
            self._idle_note = None
        if self.dashboard and self.dashboard.window.isVisible():
            self.dashboard.refresh()
        self._refresh_menu()

    # --- actions ---

    def _on_action(self, sender):
        self._resume = False
        state = self._current_state()
        if state == 'idle':
            # A stale Cancel or Disconnect click must never start a new scan.
            if sender is not None:
                label = sender.title if sender is self._action_item else sender.title()
                if label in ("Cancel", "Disconnect", "Stop"):
                    self._manual_stop = True
                    self._idle_note = None
                    self._tick(None)
                    return
            if not self.bridge.usb_allowed() and not self._check_bluetooth():
                return
            self._manual_stop = False
            self._idle_note = None
            self.bridge.connect(watch=self.mappings.auto_connect)
        elif state != 'stopping':
            self._manual_stop = True
            self.bridge.set_keyboard_muted(True)
            self._idle_note = None
            self.bridge.disconnect()
        self._tick(None)

    def _show_mapping(self, _):
        b = self.mappings.buttons
        ls = self.mappings.left_stick
        rs = self.mappings.right_stick

        def fmt(value):
            if value is None:
                return "—"
            if isinstance(value, str):
                return value
            return f"<{value.name}>"  # Key enum

        lines = [
            "Current mapping",
            "",
            f"  A→{fmt(b.get('A'))}  B→{fmt(b.get('B'))}  X→{fmt(b.get('X'))}  Y→{fmt(b.get('Y'))}",
            f"  L→{fmt(b.get('L'))}  R→{fmt(b.get('R'))}  ZL→{fmt(b.get('ZL'))}  ZR→{fmt(b.get('ZR'))}",
            f"  +→{fmt(b.get('+'))}  -→{fmt(b.get('-'))}  Home→{fmt(b.get('HOME'))}  Capture→{fmt(b.get('CAPT'))}",
            f"  GL→{fmt(b.get('GL'))}  GR→{fmt(b.get('GR'))}  LS→{fmt(b.get('LS'))}  RS→{fmt(b.get('RS'))}",
            f"  C→{fmt(b.get('C'))}",
            "",
            f"  Left stick: {fmt(ls.get('up'))}/{fmt(ls.get('left'))}/{fmt(ls.get('down'))}/{fmt(ls.get('right'))} (U/L/D/R)",
            f"  Right stick: {fmt(rs.get('up'))}/{fmt(rs.get('left'))}/{fmt(rs.get('down'))}/{fmt(rs.get('right'))} (U/L/D/R)",
            f"  D-Pad: {fmt(b.get('DUP'))}/{fmt(b.get('DLEFT'))}/{fmt(b.get('DDOWN'))}/{fmt(b.get('DRIGHT'))} (U/L/D/R)",
            f"  Stick threshold: {self.mappings.stick_threshold}",
            "",
            f"Edit: {MAPPINGS_FILE}",
        ]
        rumps.alert(title="Button Mapping", message="\n".join(lines), ok="OK")

    def _reveal_mappings(self, _):
        Mappings.ensure_default_file()
        try:
            subprocess.Popen(["open", "-R", str(MAPPINGS_FILE)])
        except Exception as e:
            log.exception("could not open Finder")
            rumps.alert(title=APP_NAME, message=f"Could not reveal file: {e}", ok="OK")

    def _reload_mappings(self, _):
        # Release everything currently held to avoid stuck keys with the new map
        self.bridge.release_all_keys()
        ok = self.mappings.load()
        self._sync_dsu()
        self._sync_connection_preferences()
        self._surface_mappings_messages()
        if ok:
            log.info("Mappings reloaded")

    def _sync_connection_preferences(self):
        pinned = self.mappings.ble_address is not None
        self._usb_item.title = "USB unavailable (Bluetooth profile)" if pinned else "Prefer wired USB"
        self._usb_item.set_callback(None if pinned else self._toggle_usb)
        self._usb_item.state = int(self.mappings.prefer_usb)
        self._auto_item.state = int(self.mappings.auto_connect)

    def _toggle_mute(self, _):
        if self.dashboard and self.dashboard.testing:
            return
        import system_status
        if not self.bridge.keyboard_muted:
            self.bridge.set_keyboard_muted(True)
        elif system_status.permissions()["keyboard"] != "Allowed":
            from dashboard import Dashboard
            Dashboard.settings("Accessibility")
        elif self.bridge.is_connected and self.bridge.report_rate.snapshot()[0] > 0:
            self.bridge.set_keyboard_muted(False)
        self._refresh_menu()

    def _toggle_usb(self, _):
        self.mappings.set_connection_preference("prefer_usb", not self.mappings.prefer_usb)
        self._sync_connection_preferences()

    def _toggle_auto(self, _):
        self.mappings.set_connection_preference("auto_connect", not self.mappings.auto_connect)
        self._sync_connection_preferences()
        if self.mappings.auto_connect and not self._welcome_pending and self._current_state() == 'idle':
            self._manual_stop = False
            self.bridge.connect(watch=True)
        elif not self.mappings.auto_connect and self._current_state() in ('searching', 'reconnecting', 'connecting'):
            self._resume = False
            self._idle_note = None
            self.bridge.disconnect()

    def _toggle_dsu(self, _):
        self.mappings.set_dsu_enabled(not self.mappings.dsu_enabled)
        self._sync_dsu()

    def _sync_dsu(self):
        """Reconcile the DSU server with the current settings."""
        m = self.mappings
        settings_changed = (self.dsu.host, self.dsu.port) != (m.dsu_host, m.dsu_port)
        if self.dsu.running and (not m.dsu_enabled or settings_changed):
            self.dsu.stop()
        if settings_changed:
            self.dsu.host, self.dsu.port = m.dsu_host, m.dsu_port
        if m.dsu_enabled and not self.dsu.running:
            self.dsu.start()
        self.dsu.set_connected(self.bridge.is_connected, transport=self.bridge.transport or "BLE")
        if self.dsu.running:
            self._dsu_item.title = f"DSU server ({self.dsu.host}:{self.dsu.port})"
            self._dsu_item.state = 1
        else:
            self._dsu_item.title = "DSU server · Could not start" if m.dsu_enabled else "DSU server"
            self._dsu_item.state = int(m.dsu_enabled)

    def _login_service(self):
        """SMAppService for the main app, or None when unavailable.

        Registration only works from a bundled .app (py2app sets sys.frozen),
        and needs the pyobjc ServiceManagement framework (macOS 13+).
        """
        if SMAppService is None or not getattr(sys, "frozen", False):
            return None
        try:
            return SMAppService.mainAppService()
        except Exception:
            log.exception("SMAppService unavailable")
            return None

    def _sync_login_item(self):
        svc = self._login_service()
        if svc is None:
            self._login_item.set_callback(None)  # disabled outside a bundled .app
            self._login_item.state = 0
            return
        self._login_item.set_callback(self._toggle_login)
        self._login_item.state = 1 if svc.status() == 1 else 0  # 1 = enabled

    def _toggle_login(self, _):
        svc = self._login_service()
        if svc is None:
            return
        try:
            if svc.status() == 1:
                res = svc.unregisterAndReturnError_(None)
            else:
                res = svc.registerAndReturnError_(None)
            ok, err = res if isinstance(res, tuple) else (res, None)
            if not ok:
                raise RuntimeError(err)
        except Exception as e:
            log.exception("login item toggle failed")
            rumps.alert(
                title=APP_NAME,
                message=f"Could not update the login item: {e}",
                ok="OK",
            )
        self._sync_login_item()

    def _copy_diagnostics(self, _):
        from AppKit import NSPasteboard, NSPasteboardTypeString
        from system_status import diagnostic_summary
        board = NSPasteboard.generalPasteboard()
        summary = diagnostic_summary(self, APP_VERSION)
        board.clearContents()
        if not board.setString_forType_(summary, NSPasteboardTypeString):
            rumps.alert(title="Copy failed", message="Clipboard unavailable.", ok="OK")
            return False
        return True

    def _open_logs(self, _):
        if rumps.alert(
            title="Open local logs?",
            message="Logs may contain device identifiers, paths and error details. "
                    "For support, use Copy Diagnostics to omit personal details.",
            ok="Open Folder", cancel="Cancel",
        ) != 1:
            return
        try:
            subprocess.Popen(["open", str(LOG_DIR)])
        except Exception as e:
            log.exception("could not open logs folder")
            rumps.alert(title=APP_NAME, message=f"Could not open logs: {e}", ok="OK")

    def _on_quit(self, _):
        log.info("quitting")
        rumps.quit_application()  # before_quit handles cleanup on every exit path

    def _check_bluetooth(self):
        """Return False (and explain) when Bluetooth permission is denied.

        CBManagerAuthorization: 0 not determined (prompt will appear on first
        scan), 1 restricted, 2 denied, 3 allowed.
        """
        try:
            from CoreBluetooth import CBManager  # ships with bleak's backend
            auth = int(CBManager.authorization())
        except Exception:
            return True  # can't check — let the scan surface any error
        if auth == 1:
            rumps.alert(title="Bluetooth restricted",
                        message="This Mac restricts Bluetooth access. Contact your administrator.", ok="OK")
            return False
        if auth == 2:
            log.warning("Bluetooth permission denied (auth=%s)", auth)
            clicked_ok = rumps.alert(
                title="Bluetooth Permission Required",
                message=(
                    f"macOS is blocking Bluetooth access for {APP_NAME}.\n\n"
                    "Grant it in:\n"
                    "System Settings → Privacy & Security → Bluetooth\n\n"
                    + ("" if getattr(sys, "frozen", False) else
                       "For a source run, allow Terminal or your Python interpreter, then relaunch.")
                ),
                ok="Open System Settings",
                cancel="Later",
            )
            if clicked_ok == 1:
                subprocess.Popen([
                    "open",
                    "x-apple.systempreferences:com.apple.preference.security"
                    "?Privacy_Bluetooth",
                ])
            return False
        return True

    def _surface_mappings_messages(self):
        if self.mappings.last_error:
            err = self.mappings.last_error
            self.mappings.last_error = None
            log.warning("user-visible mappings error: %s", err)
            rumps.alert(title="Mappings", message=err, ok="OK")
        if self.mappings.last_warning:
            warn = self.mappings.last_warning
            self.mappings.last_warning = None
            log.warning("user-visible mappings warning: %s", warn)
            self._notify("Mappings", warn)

    # --- helpers ---

    def _notify(self, subtitle, message):
        try:
            rumps.notification(APP_NAME, subtitle, message)
        except Exception:
            # notifications need a bundled .app — fall back to alert
            rumps.alert(title=APP_NAME, message=f"{subtitle}\n{message}", ok="OK")


# ============================================================
# MAIN
# ============================================================

def _parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="Switch2Bridge",
        description=f"{APP_NAME} — map a Switch 2 Pro Controller to keyboard + DSU.",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Path to the mappings JSON to load instead of the default "
             f"({MAPPINGS_FILE}). Created with defaults if it does not exist.",
    )
    parser.add_argument("--dashboard", action="store_true", help="Show the dashboard on launch.")
    # macOS launcher / py2app passes -psn_0_XXXXXX (Process Serial Number).
    # Keep -psn_* out while rejecting any other unknown arguments or typos.
    clean_argv = [a for a in argv if not (a.startswith("-psn_") or a == "-psn")]
    return parser.parse_args(clean_argv)


if __name__ == "__main__":
    _args = _parse_args(sys.argv[1:])
    if _args.config:
        MAPPINGS_FILE = Path(_args.config).expanduser()
        CONFIG_DIR = MAPPINGS_FILE.parent
        setup_logging(MAPPINGS_FILE)
    else:
        setup_logging()

    print(f"\n🎮 {APP_NAME}")
    print("   App is running in the menu bar.")
    print(f"   Mappings: {MAPPINGS_FILE}")
    print(f"   Logs:     {LOG_FILE}\n")
    log.info("starting %s", APP_NAME)
    application = Switch2BridgeApp()
    application.open_on_launch = _args.dashboard
    application.run()
