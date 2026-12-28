"""AppKit integration using a temporary profile, fake transport and no input injection."""
from pathlib import Path
import sys
import asyncio
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

import AppKit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Switch2Bridge as bridge
from dashboard import presentation
import system_status


class DashboardTests(unittest.TestCase):
    def test_link_does_not_imply_activity(self):
        def show(rate):
            return presentation("connected", "BLE", rate, None, False, False)
        self.assertEqual(show(0)[0], "Waiting for input")
        self.assertEqual(show(120)[0], "Receiving input")
        self.assertEqual(show(0)[2], "Disconnect")

    def test_recovery(self):
        for state, expected in (("idle", "Try Again"), ("connecting", "Cancel"),
                                ("reconnecting", "Cancel"), ("stopping", "Stopping…")):
            self.assertEqual(presentation(state, None, 0, "Failed", True, False)[2], expected)

    def test_privacy(self):
        controller = bridge.ControllerBridge(bridge.Mappings())
        device = SimpleNamespace(name="Bystander")
        adv = SimpleNamespace(manufacturer_data={1: b"secret"}, rssi=-58)
        with patch.object(bridge.BleakScanner, "discover", return_value={"PRIVATE": (device, adv)}):
            with self.assertLogs(bridge.log, "INFO") as logs:
                asyncio.run(controller._find_controller())
        self.assertIn("1 device", logs.output[0])
        controller.controller_name = "Bystander"
        controller.transport = "PRIVATE"
        controller.last_error = "/Users/secret"
        controller.mappings.buttons = {"A": "CUSTOM"}
        app = SimpleNamespace(bridge=controller, mappings=controller.mappings,
                              dsu=SimpleNamespace(running=False), _current_state=lambda: "connected")
        with patch.object(system_status, "snapshot", return_value={
            "controller": "Unknown", "bluetooth": "Denied", "keyboard": "Not allowed",
        }):
            report = system_status.diagnostic_summary(app, "test")
        self.assertIn("Denied", report)
        for token in ("Bystander", "PRIVATE", "secret", "736563726574", "-58", "/Users", "CUSTOM"):
            self.assertNotIn(token, report + str(logs.output))

    def test_controls_and_lifecycle(self):
        AppKit.NSApplication.sharedApplication()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bridge, "CONFIG_DIR", Path(tmp)),
            patch.object(bridge, "MAPPINGS_FILE", Path(tmp) / "test.json"),
            patch.object(bridge.DSUServer, "start"),
            patch.object(system_status, "permissions", return_value={"bluetooth": "Allowed", "keyboard": "Allowed"}),
            patch.object(system_status, "snapshot", side_effect=lambda: {
                "controller": "No HID match", "bluetooth": "Allowed", "keyboard": "Allowed",
            }),
            patch.object(bridge.Switch2BridgeApp, "_check_bluetooth", return_value=True),
            patch.object(bridge.ControllerBridge, "connect") as connect,
            patch.object(bridge.ControllerBridge, "disconnect") as disconnect,
        ):
            app = bridge.Switch2BridgeApp()
            app._started = True
            app._timer.stop()
            app._show_dashboard(None)
            panel = app.dashboard
            self.assertFalse(panel.window.styleMask() & AppKit.NSWindowStyleMaskResizable)
            self.assertEqual(panel.window.initialFirstResponder(), panel.action)
            self.assertEqual(panel.action.nextKeyView(), panel.tabs)
            for group in panel.pages:
                for view in group.subviews():
                    self.assertTrue(AppKit.NSContainsRect(group.bounds(), view.frame()), view)
                    if isinstance(view, AppKit.NSTextField) and view.stringValue():
                        needed = view.cell().cellSizeForBounds_(view.bounds())
                        self.assertLessEqual(needed.height, view.bounds().size.height, view.stringValue())
            for switch in (panel.usb, panel.auto, panel.dsu):
                self.assertEqual(switch.frame().origin.x, panel.mute.frame().origin.x)
            self.assertEqual(panel.heading.stringValue(), "Ready to connect")
            self.assertEqual(panel.action.keyEquivalent(), "\r")
            self.assertIsInstance(panel.dsu, AppKit.NSSwitch)
            self.assertEqual([item.itemIdentifier() for item in panel.toolbar.items()
                              if item.itemIdentifier() in ("Mapping", "Diagnostics")],
                             ["Mapping", "Diagnostics"])
            with patch.object(app, "_copy_diagnostics", return_value=True) as copy:
                panel.target.invoke_(panel.copy)
                copy.assert_called_once_with(panel.copy)
            with patch.object(system_status, "snapshot", return_value={
                "controller": "Unknown", "bluetooth": "Allowed", "keyboard": "Allowed",
            }):
                panel.refresh()
                self.assertTrue(all(b.isHidden() for b in panel.permissions.values()))
            with patch.object(system_status, "snapshot", return_value={
                "controller": "Unknown", "bluetooth": "Denied", "keyboard": "Not allowed",
            }):
                panel.refresh()
                self.assertEqual(panel.values["keyboard"].stringValue(), "Muted · Needs Accessibility")
                self.assertTrue(panel.permissions["bluetooth"].isHidden())
                self.assertFalse(panel.permissions["keyboard"].isHidden())
                self.assertEqual(panel.action.title(), "Settings…")
                with patch.object(panel, "settings") as settings:
                    panel.action.performClick_(None)
                    settings.assert_called_once_with("Bluetooth")
                connect.assert_not_called()
                app.bridge.set_keyboard_muted(True)
                panel.refresh()
                self.assertEqual(panel.values["keyboard"].stringValue(), "Muted · Needs Accessibility")
                self.assertTrue(app.bridge.keyboard_muted)
            for auth, title in (("Not requested", "Ready to connect"), ("Restricted", "Bluetooth restricted")):
                with patch.object(system_status, "snapshot", return_value={
                    "controller": "Unknown", "bluetooth": auth, "keyboard": "Allowed",
                }):
                    panel.refresh()
                    self.assertTrue(panel.permissions["bluetooth"].isHidden())
                    self.assertEqual(panel.heading.stringValue(), title)
                    self.assertEqual(panel.action.isEnabled(), auth != "Restricted")
            panel.refresh()
            self.assertIn("Could not start", app._dsu_item.title)
            self.assertEqual(app._dsu_item.state, panel.dsu.state())
            app.mappings.ble_address = "fixture"
            app._sync_connection_preferences()
            self.assertIsNone(app._usb_item.callback)
            app.mappings.ble_address = None
            app._sync_connection_preferences()
            self.assertIsNotNone(app._usb_item.callback)
            app._idle_note = "Controller not found after 30 s. Hold the small SYNC button until the lights flash."
            panel.refresh()
            self.assertIn("lights flash", panel.hint.stringValue())
            app._idle_note = None
            panel.refresh()
            panel.action.performClick_(None)
            connect.assert_called_once_with(watch=False)
            app.bridge.is_searching = True
            app._tick(None)
            self.assertEqual(panel.action.title(), "Cancel")
            self.assertEqual(panel.action.keyEquivalent(), "\x1b")
            panel.action.performClick_(None)
            disconnect.assert_called_once_with()
            app._sleep()
            app._sleep()
            app.bridge.is_searching = False
            app._tick(None)
            app._wake()
            app._tick(None)
            self.assertEqual(connect.call_count, 1)
            app.mappings.auto_connect = True
            app._manual_stop = False
            app.bridge.is_connected = True
            app._sleep()
            app.bridge.is_connected = False
            app._wake()
            app._tick(None)
            app._tick(None)
            self.assertEqual(connect.call_count, 2)
            connect.assert_called_with(watch=True)
            app.mappings.auto_connect = False
            app.bridge.is_connected = True
            self.assertTrue(app.bridge.keyboard_muted)
            # Hold the last fixture sample fresh while AppKit animates the switch.
            # A hosted Mac may take longer than the real 250 ms freshness window.
            clock = [0.0]
            app.bridge.report_rate.clock = lambda: clock[0]
            with patch.object(bridge, "keyboard") as keyboard:
                for _ in range(3):
                    clock[0] += 0.01
                    app.bridge._on_data(None, bytes([0, 0, 0, 0, 0, 0, 8, 128, 0, 8, 128]))
                app._tick(None)
                self.assertTrue(panel.mute.isEnabled())
                panel.mute.performClick_(None)
                self.assertFalse(app.bridge.keyboard_muted)
                app.bridge._set_key("A", "z", True)
                panel.mute.performClick_(None)
                keyboard.release.assert_called_once_with("z")
                app.bridge._set_key("A", "z", True)
                keyboard.press.assert_called_once_with("z")
                self.assertEqual(panel.values["keyboard"].stringValue(), "Muted")
                panel.mute.performClick_(None)
                app.bridge._set_key("A", "z", True)
                self.assertEqual(keyboard.press.call_count, 2)
                app.bridge.release_all_keys()
                app.bridge.set_keyboard_muted(True)
                clock[0] += 1
                app._tick(None)
                self.assertFalse(panel.mute.isEnabled())
                app._toggle_mute(None)
                self.assertTrue(app.bridge.keyboard_muted)
            app.bridge.is_connected = False
            app._tick(None)
            self.assertTrue(app.bridge.keyboard_muted)
            panel.usb.performClick_(None)
            self.assertTrue(app.mappings.prefer_usb)
            panel.dsu.performClick_(None)
            self.assertFalse(app.mappings.dsu_enabled)
            with patch.object(bridge, "keyboard") as keyboard:
                panel.tabs.setSelectedSegment_(1)
                panel.change_page(panel.tabs)
                app.bridge.is_connected = True
                app.bridge._on_data(None, bytes([0, 0, 2, 0, 0, 0, 8, 128, 0, 8, 128]))
                panel.update_sample(None)
                self.assertEqual(panel.pressed.stringValue(), "A")
                self.assertEqual(panel.plots[0].point, (0.0, 0.0))
                self.assertFalse(panel.mute.isEnabled())
                with patch("dashboard.time.monotonic", return_value=app.bridge.input_sample[0] + 1):
                    panel.update_sample(None)
                self.assertIsNone(panel.plots[0].point)
                self.assertEqual(panel.pressed.stringValue(), "Waiting for input")
                keyboard.press.assert_not_called()
                app._toggle_mute(None)
                self.assertTrue(app.bridge.keyboard_muted)
                panel.tabs.setSelectedSegment_(0)
                panel.change_page(panel.tabs)
                self.assertTrue(app.bridge.keyboard_muted)
                app.bridge.is_connected = False
                panel.update_sample(None)
                self.assertEqual(panel.pressed.stringValue(), "Connect a controller to test inputs.")
                app.bridge.is_connected = True
                app.bridge.input_sample = None
                panel.update_sample(None)
                self.assertEqual(panel.pressed.stringValue(), "Waiting for input")
                app.bridge.is_connected = False
            panel.window.close()
            app._show_dashboard(None)
            self.assertIs(app.dashboard, panel)
            panel.window.close()
            app._shutdown()


if __name__ == "__main__":
    unittest.main()
