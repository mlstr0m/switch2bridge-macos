# Can Switch2 Bridge move to Swift?

**Keep AppKit and PyObjC for the next preview.** Build the Swift replacement separately until it can replay the same reports and survive the same failures on real controllers. The greatest migration risk is losing input or leaving a key pressed during a transport change. A new interface alone cannot resolve either failure.

| Option | What ships | Benefit | Risk and decision |
| --- | --- | --- | --- |
| A · AppKit via PyObjC | One Python application with native views | Reuses the BLE, USB, keyboard and DSU code and the current settings path | Retains py2app packaging and thread coordination. Choose now. Keep views on the main thread and deliver immutable snapshots from workers. |
| B · SwiftUI plus Python helper | Two executables and a versioned local protocol | Independent UI iteration with reuse of the Python bridge | Additional launch, signing, privacy attribution, restart and shutdown cases. Defer unless a production Swift interface is needed before transport parity. |
| C · Swift application | SwiftUI and a Swift engine, potentially still using libusb | One owner for native lifecycle and UI state. Can remove the Python runtime | Recreates the controller protocol and output semantics. Pursue in stages after hardware access. |

## Executable evidence

[Bridge Lab](../Prototype/) is a standalone Swift package targeting macOS 13+. It uses MenuBarExtra, a Settings scene and a diagnostic view. On macOS 13 the panel offers the raw-byte switch directly. On newer systems it offers SettingsLink. It never starts BLE discovery, claims USB, posts keys or opens a UDP listener.

<img src="../Prototype/diagnostic.png" width="364" alt="SwiftUI simulation showing A and C pressed with two stick positions">

This is a SwiftUI ImageRenderer export of the diagnostic view with synthetic input. It excludes menu bar chrome and the settings footer. It is not evidence of a live controller.

From the repository root, with Xcode and the existing Python development environment available:

```sh
cd Prototype
swift build
swift test
swift run BridgeLab --render
swift run BridgeLab
```

The render lands in `.build/diagnostic.png`. Quit Lab closes the interactive run. To refresh the oracle, run `python fixtures.py` here in the bridge environment and review the JSON diff **before** accepting updated expectations. Ordinary Swift builds and tests need no Python.

On Apple silicon running macOS 27.3.1 with Apple Swift 6.4.4, the debug build and one XCTest covering 40 generated cases passed. The generator calls the actual Python controller callback with inert key and rate sinks, no DSU server and default calibration. It covers lengths 0–11, every single bit across bytes 2–4, extremes, trailing bytes and a mixed sample. It compares pressed labels and normalized stick coordinates. Factory calibration, key dispatch, transport framing and live device timing remain outside this result. The rendered panel was inspected. Interactive Settings, VoiceOver, macOS 13 and distribution signing still need separate tests.

## Conditions for a Swift replacement

1. **Keep separate facts.** Show Bluetooth authorization, central power, matching HID registration, session phase, fresh decoded input and output readiness independently. [Authorization](https://developer.apple.com/documentation/corebluetooth/cbmanager/authorization-swift.type.property) can be queried before constructing a central. [System-connected peripherals](https://developer.apple.com/documentation/corebluetooth/cbcentralmanager/retrieveconnectedperipherals%28withservices%3A%29) require matching service UUIDs. An empty result cannot prove absence. [IOKit](https://developer.apple.com/documentation/iokit/1514494-ioservicegetmatchingservices) can find a registered HID device of this model without identifying a specific player. [Game Controller](https://developer.apple.com/documentation/gamecontroller/gccontroller) can supplement the evidence when recognized. Do not infer vendor GATT support from it.
2. **Own the BLE lifecycle.** Follow Apple's [central role guide](https://developer.apple.com/library/archive/documentation/NetworkingInternetWeb/Conceptual/CoreBluetooth_concepts/PerformingCommonCentralRoleTasks/PerformingCommonCentralRoleTasks.html). Keep a strong CBPeripheral reference and delegate on a serial queue. Wait for poweredOn. Stop scanning on selection, cancel or timeout. Preserve pinned identifiers, characteristic probing, both known input UUIDs, SPI reads, factory calibration and player lights. Go from discovering to subscribing to waiting for input. Only valid reports establish activity. Use a session generation to reject late callbacks. Cancel pending connections explicitly, clear stale samples, release held keys and retry with bounded backoff only when requested. Test power loss, sleep, wake and user stop during each phase.
3. **Limit output privileges.** The Apple SDK CoreGraphics/CGEvent.h declares CGPreflightPostEventAccess and the potentially prompting CGRequestPostEventAccess. Check the posting process before synthesizing keyboard events. Request only after an explicit action. [AXIsProcessTrusted](https://developer.apple.com/documentation/applicationservices/1460720-axisprocesstrusted) describes accessibility trust. Neither check proves the focused game accepted an event. Preserve key reference counts, hysteresis, layout handling and release on disconnect, profile change, sleep and quit. Keep DSU independent of keyboard permission. Test denial, revocation and relaunch using the signed bundle.
4. **Replay DSU traffic.** Match dsu_server.py byte for byte, including little-endian fields, CRC32, positional buttons, tie-to-even axis rounding, packet rollover, five-second client expiry and per-profile loopback ports. Test malformed packets, occupied ports, multiple subscribers and shutdown. Compare serialized packets before testing in an emulator.
5. **Keep USB opt-in.** usb_transport.py claims vendor interface 1 through libusb and reads HID interface 0 through hidapi. A plain HID reader does not implement the initialization sequence. First retain the existing C libraries behind a narrow wrapper and preserve notices, architecture checks and signing. Keep blocking I/O on a dedicated worker, bound reads and release interfaces on every exit. Exercise ambiguous devices, unplug during startup and BLE fallback. Never detach a system driver.
6. **Keep one session owner.** If B becomes necessary, use a bundled child with inherited pipes and bounded, versioned messages, or a packaged [XPC service](https://developer.apple.com/documentation/foundation/nsxpcconnection) with a native adapter. Avoid an unauthenticated control port. Send typed actions and coalesced state only. Reject stale requests. On EOF the helper must release keys and stop sessions. Verify which executable receives privacy prompts and prevent duplicate helpers after a crash or login. Test actual upgrades with the same signing identity.
7. **Gate the switch.** Add differential calibration, mappings, USB and DSU tests. Replay disconnect races with deterministic clocks. Validate login items, configuration migration, permission changes and rollback. Run BLE, wired and simultaneous-controller trials on hardware, including no-input and reconnect paths. Keep the current distribution available until those results are recorded.

## Keyboard parity before migration

These are open compatibility checks. No failure has been established. The Python bridge uses pynput for characters and special keys. Apple [documents that some consumers can ignore the Unicode string](https://developer.apple.com/documentation/coregraphics/cgevent/keyboardsetunicodestring(stringlength:unicodestring:)) and derive the character from the virtual key code instead.

- [ ] Run Python and Swift separately with the same unchanged JSON on French AZERTY and US QWERTY. Preserve character and named-key semantics. Never silently reinterpret a character as a physical key position. Document any incompatible mapping and require an explicit migration decision.
- [ ] In the same emulator version and binding screen, compare A → Z (`z`), L → Q (`q`), ZL → 1 (`1`) and a held direction mapped to an arrow key. Record the input source, virtual code, modifier flags, down/up sequence and binding the emulator recognizes. Use a text field only as a secondary check. Repeat with Shift and Option held and verify that the bridge leaves user-held modifiers intact.
- [ ] While holding a key, switch layouts, reload changed mappings and disconnect in separate trials. Match each release to the original key-down code, even after a layout change. Check for stuck keys and unintended presses.
- [ ] Map two inputs to one key. Press both, then release them in each order. Expect one down event and one up event only when the last input releases. Repeat with a disconnect while both are held.
- [ ] Test DSU independently with keyboard output muted. Verify packets and emulator axes separately from keyboard bindings.

## Evidence required for a speed claim

- [ ] Compare release builds on the same Mac, OS, controller, firmware, transport and workload. Match warm-up, duration and sample counts. Keep BLE and USB results separate. Label synthetic replays separately from hardware runs.
- [ ] Use a monotonic clock and [performance instrumentation](https://developer.apple.com/documentation/os/recording-performance-data). Correlate each input callback with its expected outputs. Start at callback entry and end immediately after the keyboard post or DSU datagram send returns. Record each output path separately.
- [ ] Report median and p95 elapsed time for matched events, sample count, and missing or failed outputs as a count and percentage of expected outputs. Exclude intentionally suppressed events from that denominator and report them separately. Measure emulator receipt and visible game response independently. Callback timing alone cannot establish end-to-end latency.
