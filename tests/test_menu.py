"""Exercise the real rumps/AppKit controls with isolated preferences and no device I/O."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import AppKit as A

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Switch2Bridge as bridge
import system_status


class MenuTests(unittest.TestCase):
    def setUp(self):
        A.NSApplication.sharedApplication()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.defaults = Mock()
        self.defaults.boolForKey_.return_value = False
        self.access = {"bluetooth": "Allowed", "keyboard": "Allowed"}
        for target in (
            patch.object(bridge, "CONFIG_DIR", root),
            patch.object(bridge, "MAPPINGS_FILE", root / "profile.json"),
            patch.object(bridge.DSUServer, "start"),
            patch.object(bridge, "keyboard"),
            patch.object(system_status, "permissions", return_value=self.access),
            patch.object(bridge.Switch2BridgeApp, "_check_bluetooth", return_value=True),
            patch("Foundation.NSUserDefaults", **{"standardUserDefaults.return_value": self.defaults}),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.app = bridge.Switch2BridgeApp()
        self.app._timer.stop()
        self.b = self.app.bridge
        self.b.connect = Mock()
        self.addCleanup(self.app._shutdown)

    def test_first_run_and_later(self):
        self.app._tick(None)
        self.assertIsNone(self.app.dashboard)
        prompt = self.app.welcome
        self.assertEqual(prompt.connect.keyEquivalent(), "\r")
        self.assertEqual(prompt.later.keyEquivalent(), "\x1b")
        self.assertFalse(prompt.auto.state())
        prompt.auto.setState_(1)
        prompt.later.performClick_(None)
        self.defaults.setBool_forKey_.assert_called_once_with(True, "Switch2BridgeFirstRunComplete")
        self.app._tick(None)
        self.b.connect.assert_not_called()
        self.assertFalse(self.app.mappings.auto_connect)

    def test_first_run_connect(self):
        self.app._tick(None)
        self.app.welcome.auto.setState_(1)
        self.app.welcome.connect.performClick_(None)
        self.b.connect.assert_called_once_with(watch=True)
        self.assertTrue(self.b.keyboard_muted)
        self.assertIsNone(self.app.dashboard)

    def test_silent_start_and_stale_cancel(self):
        self.defaults.boolForKey_.return_value = True
        self.app.mappings.auto_connect = True
        self.app._tick(None)
        self.b.connect.assert_called_once_with(watch=True)
        self.assertIsNone(self.app.welcome)
        self.assertIsNone(self.app.dashboard)
        self.b.is_searching = True
        self.app._refresh_menu()
        self.assertEqual(self.app._action_item.title, "Cancel")
        self.b.is_searching = False
        self.app._on_action(self.app._action_item)
        self.app._sleep()
        self.app._wake()
        self.app._tick(None)
        self.b.connect.assert_called_once()
        self.assertEqual(self.app._settings_item._menuitem.keyEquivalent(), ",")
        self.assertEqual(self.app._quit_item._menuitem.keyEquivalent(), "q")
        self.assertIsNotNone(self.app._options_item._menuitem.submenu())

    def test_report_permission_and_signal_loss(self):
        app = self.app
        self.access["bluetooth"] = "Denied"
        app._refresh_menu()
        self.assertEqual(app._action_item.title, "Bluetooth Settings…")
        self.b.is_connected = True
        self.b.transport = "USB"
        app._refresh_menu()
        self.assertIn("Waiting for input", app._detail_item.title)
        app._toggle_mute(None)
        self.assertTrue(self.b.keyboard_muted)
        for _ in range(3):
            self.b._on_data(None, bytes([0, 0, 2, 0, 0, 0, 8, 128, 0, 8, 128]))
        bridge.keyboard.press.assert_not_called()
        app._refresh_menu()
        self.assertIn("Receiving input", app._detail_item.title)
        app._toggle_mute(None)
        self.b._set_key("A", "z", True)
        self.access["keyboard"] = "Not allowed"
        app._refresh_menu()
        bridge.keyboard.release.assert_called_once_with("z")
        self.assertTrue(self.b.keyboard_muted)
        self.access["keyboard"] = "Allowed"
        app._refresh_menu()
        self.assertTrue(self.b.keyboard_muted)
        app._toggle_mute(None)
        self.b._set_key("A", "z", True)
        with patch.object(bridge.time, "monotonic", return_value=self.b.input_sample[0] + 3):
            self.b._release_stale_input()
        self.assertTrue(self.b.keyboard_muted)
        self.assertEqual(bridge.keyboard.release.call_count, 2)


if __name__ == "__main__":
    unittest.main()
