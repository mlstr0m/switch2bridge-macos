"""USB transport and bridge tests. No hardware, global input events or config writes."""
import asyncio
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Switch2Bridge as bridge
import usb_transport as usb
from report_rate import ReportRate

PACKET = bytes([0x09, 0, 0, 2, 0, 0, 0, 8, 128, 0, 8, 128])


class FakeUSB:
    def __init__(self):
        self.dev = Mock()
        self.core = Mock()
        self.core.find.return_value = [self.dev]
        self.util = Mock()
        self.hid_module = Mock()
        self.hid_module.enumerate.return_value = [{"interface_number": 0, "path": b"test"}]
        self.handle = Mock()
        self.handle.read.return_value = list(PACKET)
        self.hid_module.device.return_value = self.handle

    def modules(self):
        return self.hid_module, self.core, self.util, None


class USBTests(unittest.TestCase):
    def test_valid_report_and_filter(self):
        self.assertEqual(usb.report_body(PACKET), PACKET[1:])
        self.assertIsNone(usb.report_body(b''))
        self.assertIsNone(usb.report_body(b'\x08' + PACKET[1:]))
        self.assertIsNone(usb.report_body(b'\x09\x00'))

    def test_init_bytes_match_hardware_reference(self):
        expected = (
            "0391000d000800000100ffffffffffff",
            "0c9100020004000027000000",
            "0c9100040004000027000000",
            "0391000a0004000009000000",
        )
        self.assertEqual(tuple(f.hex() for f in usb.INIT), expected)

    def test_hid_duplicate_path_is_one_device(self):
        hw = FakeUSB()
        hw.hid_module.enumerate.return_value *= 2
        transport = usb.USBTransport()
        with patch.object(usb, '_modules', hw.modules):
            self.assertIsNotNone(transport.open())
        transport.close()

    def test_open_claim_report_close(self):
        hw = FakeUSB()
        transport = usb.USBTransport()
        with patch.object(usb, '_modules', hw.modules):
            result = transport.open()
        self.assertEqual(result, (PACKET[1:], []))
        hw.core.find.assert_called_once_with(find_all=True, idVendor=0x057E, idProduct=0x2069, backend=None)
        hw.util.claim_interface.assert_called_once_with(hw.dev, 1)
        self.assertEqual(hw.dev.write.call_count, len(usb.INIT))
        self.assertEqual(transport.read(), PACKET[1:])
        transport.close()
        transport.close()
        hw.handle.close.assert_called_once()
        hw.util.release_interface.assert_called_once_with(hw.dev, 1)
        hw.util.dispose_resources.assert_called_once_with(hw.dev)
        self.assertFalse(transport.claimed)

    def test_ambiguous_controllers_never_claimed(self):
        hw = FakeUSB()
        hw.core.find.return_value = [Mock(), Mock()]
        with patch.object(usb, '_modules', hw.modules):
            self.assertIsNone(usb.USBTransport().open())
        hw.util.claim_interface.assert_not_called()

    def test_failed_claim_disposes_resources(self):
        hw = FakeUSB()
        hw.util.claim_interface.side_effect = OSError('busy')
        transport = usb.USBTransport()
        with patch.object(usb, '_modules', hw.modules):
            self.assertIsNone(transport.open())
        self.assertIn('busy', transport.last_error)
        hw.util.release_interface.assert_not_called()
        hw.util.dispose_resources.assert_called_once_with(hw.dev)

    def test_failed_hid_open_releases_claim(self):
        hw = FakeUSB()
        hw.handle.open_path.side_effect = OSError('gone')
        transport = usb.USBTransport()
        with patch.object(usb, '_modules', hw.modules):
            self.assertIsNone(transport.open())
        hw.handle.close.assert_called_once()
        hw.util.release_interface.assert_called_once_with(hw.dev, 1)
        hw.util.dispose_resources.assert_called_once_with(hw.dev)

    def test_optional_dependencies_absent(self):
        with patch.object(usb, '_modules', side_effect=ImportError()):
            t = usb.USBTransport()
            self.assertIsNone(t.open())
            self.assertIn('dependencies', t.last_error)

    def test_calibration_echo_and_missing(self):
        hw = FakeUSB()
        hw.dev.read.return_value = b'x'
        transport = usb.USBTransport()
        requests = ((100, b'a'), (200, b'b'))
        calls = iter([(999, b'wrong'), (100, b'cal'), None, None, None])
        with patch.object(usb, '_modules', hw.modules):
            result = transport.open(requests, lambda _: next(calls))
        self.assertEqual(result, (PACKET[1:], [b'cal', None]))
        transport.close()

    def test_report_rate(self):
        clock = [0.0]
        rr = ReportRate(clock=lambda: clock[0])
        for i in range(251):
            clock[0] = i / 250
            rr.observe()
        hz, gap, maximum = rr.snapshot()
        self.assertAlmostEqual(hz, 250, places=5)
        self.assertAlmostEqual(gap, 4)
        self.assertAlmostEqual(maximum, 4)
        clock[0] += 6
        self.assertEqual(rr.snapshot(), (0, 0, 0))
        rr.reset()
        self.assertEqual(rr.snapshot(), (0, 0, 0))

    def test_dsu_transport_metadata(self):
        from dsu_server import CONN_BLUETOOTH, CONN_USB, DSUServer, PAD_SLOT
        dsu = DSUServer()
        dsu.set_connected(True, transport='USB')
        self.assertEqual(dsu._port_info(PAD_SLOT)[3], CONN_USB)
        dsu.set_connected(True)
        self.assertEqual(dsu._port_info(PAD_SLOT)[3], CONN_BLUETOOTH)
        dsu.set_connected(False)
        self.assertEqual(dsu._port_info(PAD_SLOT)[1], 0)

    def test_sync_dsu_retains_usb_transport(self):
        m = bridge.Mappings()
        dsu = Mock()
        dsu.host, dsu.port, dsu.running = m.dsu_host, m.dsu_port, True
        app = SimpleNamespace(mappings=m, dsu=dsu,
                              bridge=SimpleNamespace(is_connected=True, transport='USB'),
                              _dsu_item=SimpleNamespace())
        bridge.Switch2BridgeApp._sync_dsu(app)
        dsu.set_connected.assert_called_once_with(True, transport='USB')

    def test_preferences_and_player_pin(self):
        mappings = bridge.Mappings()
        mappings._apply(bridge.Mappings.DEFAULT)
        self.assertFalse(bridge.ControllerBridge(mappings).usb_allowed())
        mappings.prefer_usb = True
        self.assertTrue(bridge.ControllerBridge(mappings).usb_allowed())
        mappings.ble_address = 'test'
        self.assertFalse(bridge.ControllerBridge(mappings).usb_allowed())
        mappings.ble_address = None
        mappings.prefer_usb = False
        self.assertFalse(bridge.ControllerBridge(mappings).usb_allowed())


class AsyncUSBTests(unittest.IsolatedAsyncioTestCase):
    def make_bridge(self):
        m = bridge.Mappings()
        m._apply(bridge.Mappings.DEFAULT)
        m.prefer_usb = True
        self.dsu = Mock()
        self.dsu.running = True
        return bridge.ControllerBridge(m, self.dsu)

    async def test_usb_dispatch_cleanup(self):
        b = self.make_bridge()
        t = Mock()
        t.open.return_value = (PACKET[1:], (None, None))
        def read():
            b._stop_event.set()
            return None
        t.read.side_effect = read
        with patch.object(bridge, 'USBTransport', return_value=t), patch.object(bridge, 'keyboard') as keys:
            self.assertTrue(await b._usb_session())
            keys.press.assert_any_call('z')
            keys.release.assert_any_call('z')
        self.dsu.set_connected.assert_any_call(True, transport='USB')
        self.dsu.set_connected.assert_called_with(False)
        t.close.assert_called_once()
        self.assertFalse(b.is_connected)
        self.assertIsNone(b.transport)
        self.assertFalse(b._source_keys)

    async def test_failed_usb_falls_back_to_bluetooth(self):
        b = self.make_bridge()
        t = Mock()
        t.open.return_value = None
        t.last_error = 'not plugged in'
        seen = []
        async def find():
            seen.append('BLE scan')
            return 'test', 'Pro'
        async def session(*args, **kwargs):
            seen.append('BLE session')
            b._stop_event.set()
            return True
        b._find_controller = find
        b._session = session
        with patch.object(bridge, 'USBTransport', return_value=t):
            await b._connect_async()
        self.assertEqual(seen, ['BLE scan', 'BLE session'])
        self.assertFalse(b.keyboard_muted, 'failed USB probe must preserve BLE output choice')
        t.close.assert_called_once()

    async def test_cancel_during_close_releases_keys_and_ui_first(self):
        b = self.make_bridge()
        t = Mock()
        t.open.return_value = (PACKET[1:], (None, None))
        started = threading.Event()
        t.read.side_effect = OSError("unplugged")
        def close_slow():
            started.set()
            time.sleep(.10)
        t.close.side_effect = close_slow
        with patch.object(bridge, 'USBTransport', return_value=t), patch.object(bridge, 'keyboard') as keys:
            task = asyncio.create_task(b._usb_session())
            while not started.is_set():
                await asyncio.sleep(.005)
            self.assertFalse(b.is_connected)
            self.assertFalse(b._source_keys)
            keys.release.assert_any_call('z')
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        t.close.assert_called_once()

    async def test_cancel_during_read_releases_after_native_finishes(self):
        b = self.make_bridge()
        t = Mock()
        t.open.return_value = (PACKET[1:], (None, None))
        started = threading.Event()
        finished = []
        def read_slow():
            started.set()
            time.sleep(.08)
            finished.append("read")
            return PACKET[1:]
        t.read.side_effect = read_slow
        t.close.side_effect = lambda: finished.append("close")
        with patch.object(bridge, 'USBTransport', return_value=t), patch.object(bridge, 'keyboard') as keys:
            task = asyncio.create_task(b._usb_session())
            while not started.is_set():
                await asyncio.sleep(.005)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            keys.release.assert_any_call('z')
        self.assertEqual(finished, ["read", "close"])
        self.assertTrue(b.keyboard_muted)
        self.assertFalse(b.is_connected)

    async def test_native_operations_same_thread_across_sessions(self):
        ids = []
        for _ in range(3):
            ids.append(await bridge.ControllerBridge._usb_call(threading.get_ident))
        self.assertEqual(len(set(ids)), 1)

    async def test_drop_requires_live_consent_for_both_transports(self):
        for wired in (False, True):
            for initially_enabled in (False, True):
                with self.subTest(wired=wired, initially_enabled=initially_enabled):
                    b = self.make_bridge()
                    b.mappings.auto_connect = initially_enabled
                    b._find_controller = AsyncMock(return_value=("test", "Pro"))

                    async def drop(*args, b=b, **kwargs):
                        b.mappings.auto_connect = False
                        return True

                    b._usb_session = AsyncMock(side_effect=drop) if wired else AsyncMock(return_value=False)
                    b._session = AsyncMock(side_effect=drop)
                    await asyncio.wait_for(b._connect_async(), timeout=1)
                    b._usb_session.assert_awaited_once()
                    self.assertEqual(b._find_controller.await_count, int(not wired))
                    self.assertEqual(b._session.await_count, int(not wired))
                    self.assertFalse(b.is_reconnecting)
                    self.assertFalse(b.is_searching)

    async def test_no_connection_after_auto_connect_revoked_mid_scan(self):
        b = self.make_bridge()
        b.mappings.auto_connect = True
        b.mappings.prefer_usb = False

        async def scan():
            b.mappings.auto_connect = False
            return "test", "Pro"

        b._find_controller = scan
        b._session = AsyncMock()
        await b._connect_async(watch=True)
        b._session.assert_not_awaited()

    async def test_enable_watch_while_manual_scan_is_pending(self):
        b = self.make_bridge()
        b.mappings.auto_connect = False
        b.mappings.prefer_usb = False
        delays = []

        async def scan():
            b.mappings.auto_connect = True
            return "test", "Pro"

        async def revoke_during_retry(delay):
            delays.append(delay)
            b.mappings.auto_connect = False

        b._find_controller = scan
        b._session = AsyncMock(return_value=False)
        with patch.object(bridge.asyncio, "sleep", revoke_during_retry):
            await b._connect_async()
        self.assertEqual(delays, [2])
        b._session.assert_awaited_once()

    async def test_no_late_usb_fallback_after_stop(self):
        b = self.make_bridge()
        b.mappings.auto_connect = True

        async def cancelled_open(**kwargs):
            b.disconnect()
            return False

        b._usb_session = cancelled_open
        b._find_controller = AsyncMock()
        await b._connect_async(watch=True)
        b._find_controller.assert_not_awaited()

    async def test_failed_ble_session_stays_cancellable_during_backoff(self):
        b = self.make_bridge()
        b.mappings.auto_connect = True
        b.mappings.prefer_usb = False
        b._find_controller = AsyncMock(return_value=("fixture", "test"))
        b._session = AsyncMock(return_value=False)

        async def cancel_retry(delay):
            self.assertEqual(delay, 2)
            self.assertTrue(b.is_searching)
            b.disconnect()

        with patch.object(bridge.asyncio, "sleep", cancel_retry):
            await b._connect_async()
        b._session.assert_awaited_once()
        self.assertFalse(b.is_searching)

    async def test_watch_error_visible_once_and_backoff(self):
        b = self.make_bridge()
        b.mappings.auto_connect = True
        b.mappings.prefer_usb = False
        times = []
        async def fail():
            raise OSError("Bluetooth denied")
        b._find_controller = fail
        async def sleep_and_stop(delay):
            times.append(delay)
            if len(times) == 1:
                self.assertIn("Bluetooth", b.take_error())
            else:
                self.assertIsNone(b.take_error())
                b._stop_event.set()
        with patch.object(bridge.asyncio, "sleep", sleep_and_stop):
            await b._connect_async()
        self.assertEqual(times, [3, 6])

    async def test_watch_backoff_resets_after_successful_session(self):
        for transport in ("USB", "BLE"):
            with self.subTest(transport=transport):
                await self._assert_watch_backoff_reset(transport)

    async def _assert_watch_backoff_reset(self, transport):
        b = self.make_bridge()
        b.mappings.auto_connect = True
        times = []
        scan_count = 0

        async def usb_session(**kwargs):
            return transport == "USB" and scan_count == 2

        async def scan():
            nonlocal scan_count
            scan_count += 1
            if transport == "BLE" and scan_count == 3:
                return "test", "Pro"
            raise OSError("Bluetooth denied")

        async def ble_session(*args, **kwargs):
            return True

        async def sleep_and_stop(delay):
            nonlocal scan_count
            times.append(delay)
            if transport == "USB" and delay == 0.5:
                scan_count += 1
            if len(times) == (4 if transport == "USB" else 3):
                b._stop_event.set()

        b._usb_session = usb_session
        b._find_controller = scan
        b._session = ble_session
        with patch.object(bridge.asyncio, "sleep", sleep_and_stop):
            await b._connect_async()
        self.assertEqual(times, [3, 6, 0.5, 3] if transport == "USB" else [3, 6, 3])


    async def test_ble_late_report_during_unsubscribe_ignored(self):
        b = self.make_bridge()
        class Client:
            is_connected = True
            callback = None
            def __init__(self, *args, **kwargs):
                pass
            async def connect(self):
                pass
            async def start_notify(self, uuid, cb):
                self.callback = cb
                cb(None, PACKET[1:])
            async def stop_notify(self, _uuid):
                self.callback(None, PACKET[1:])
            async def disconnect(self):
                self.callback(None, PACKET[1:])
        async def select(_client):
            return "test"
        async def configure(_client):
            # Simulate controller drop without an explicit user stop.
            _client.is_connected = False
        b._resolve_input_char = select
        b._configure_controller = configure
        b._log_gatt = lambda _: None
        with patch.object(bridge, 'BleakClient', Client), patch.object(bridge, 'keyboard') as keys:
            self.assertTrue(await b._session("test", "Pro"))
        self.assertFalse(b._source_keys)
        keys.press.assert_called_once_with('z')
        keys.release.assert_called_once_with('z')

    async def test_cancel_during_open_closes_after_native_finishes(self):
        b = self.make_bridge()
        t = Mock()
        completed = []
        def open_slow(*args):
            time.sleep(.10)
            completed.append('open complete')
            return (PACKET[1:], (None, None))
        t.open.side_effect = open_slow
        t.close.side_effect = lambda: completed.append('closed')
        with patch.object(bridge, 'USBTransport', return_value=t):
            task = asyncio.create_task(b._usb_session())
            await asyncio.sleep(.02)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(completed, ['open complete', 'closed'])
        self.assertFalse(b.is_connected)


if __name__ == '__main__':
    unittest.main(verbosity=2)
