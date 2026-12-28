"""Simulate macOS permission changes and IOKit ownership without a controller."""

import ctypes as ct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import system_status as status


class SystemStatusTests(unittest.TestCase):
    def test_authorization_without_creating_a_manager(self):
        manager = Mock()
        with patch.dict(sys.modules, {"CoreBluetooth": Mock(CBManager=manager)}):
            for value, expected in enumerate(
                ["Not requested", "Restricted", "Denied", "Allowed", "Unknown"]
            ):
                manager.authorization.return_value = value
                self.assertEqual(status._bluetooth(), expected)
        manager.assert_not_called()

    def test_permission_and_device_changes_are_live_and_independent(self):
        ax = Mock(side_effect=[False, True, True])
        with (
            patch.dict(sys.modules, {"ApplicationServices": Mock(AXIsProcessTrusted=ax)}),
            patch.object(status, "_bluetooth", side_effect=["Allowed", OSError(), "Denied"]),
            patch.object(status, "_has_hid", side_effect=[False, True, OSError()]) as probe,
        ):
            self.assertEqual(status.snapshot(), {
                "keyboard": "Not allowed", "bluetooth": "Allowed", "controller": "No HID match"
            })
            self.assertEqual(status.snapshot(), {
                "keyboard": "Allowed", "bluetooth": "Unknown", "controller": "HID detected"
            })
            self.assertEqual(status.snapshot(), {
                "keyboard": "Allowed", "bluetooth": "Denied", "controller": "Unknown"
            })
            self.assertEqual(probe.call_args_list, [
                call({"VendorID": 0x057E, "ProductID": 0x2069})
            ] * 3)

    def test_iokit_ownership(self):
        def query(port, match, output):
            self.assertEqual(port, 0)
            self.assertEqual(match, 101)
            ct.cast(output, ct.POINTER(ct.c_uint32))[0] = 42
            return 0

        io, cf = Mock(), Mock()
        cf.CFRetain.return_value = 101
        io.IOServiceGetMatchingServices.side_effect = query
        fake_foundation = Mock()
        fake_foundation.NSDictionary.dictionaryWithDictionary_.side_effect = dict
        fake_objc = Mock()
        fake_objc.pyobjc_id.return_value = 101
        with (
            patch.dict(sys.modules, {"Foundation": fake_foundation, "objc": fake_objc}),
            patch.object(status, "_registry", return_value=(io, cf)),
        ):
            io.IOIteratorNext.side_effect = [7, 0, RuntimeError()]
            self.assertTrue(status._has_hid({"VendorID": 123}))
            fake_objc.pyobjc_id.assert_called_once_with({
                "IOProviderClass": "IOHIDDevice", "IOPropertyMatch": {"VendorID": 123}
            })
            self.assertFalse(status._has_hid({}))
            with self.assertRaises(RuntimeError):
                status._has_hid({})
            io.IOServiceGetMatchingServices.side_effect = None
            io.IOServiceGetMatchingServices.return_value = 1
            with self.assertRaises(OSError):
                status._has_hid({})
            self.assertEqual(cf.CFRetain.call_args_list, [call(101)] * 4)
            self.assertEqual(io.IOObjectRelease.call_args_list, [call(7), call(42), call(42), call(42)])


if __name__ == "__main__":
    unittest.main()
