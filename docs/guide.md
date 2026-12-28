# Switch2Bridge guide

[Install and connect](../README.md#install) · [Multiple controllers](#multi-controller-and-multiple-instances) · [USB](#wired-usb) · [Build and test](#development) · [Protocol](#ble-characteristics)

## Keyboard mappings

| Control | Default keys, in order |
| --- | --- |
| A / B / X / Y | Z / X / C / V |
| L / R / ZL / ZR | Q / E / 1 / 3 |
| Plus / Minus / Home / Capture | P / M / H / O |
| Left / right stick clicks | F / G |
| GL / GR | 9 / 0 |
| D-pad | Arrow keys |
| Left stick, up / left / down / right | W / A / S / D |
| Right stick, up / left / down / right | I / J / K / L |
| C | Unassigned |

The app creates the default configuration here on first launch.

```
~/Library/Application Support/Switch2Bridge/mappings.json
```

Use **Settings…** to reveal the file in Finder. Edit it to remap any button or stick direction. Reload the mappings from Settings or restart the app. The **Options** submenu also includes mapping controls.

Each value is either a single character (`"a"`, `"5"`, `"."`), `null` to leave a button unmapped, or a named key in angle brackets: `<up>`, `<down>`, `<left>`, `<right>`, `<space>`, `<enter>`, `<esc>`, `<tab>`, `<backspace>`, `<delete>`, `<home>`, `<end>`, `<pageup>`, `<pagedown>`, `<shift>`, `<ctrl>`, `<alt>`, `<cmd>`, and `<f1>` … `<f20>`.

The Switch 2's new **C button** is supported as `"C"` (unmapped by default — set it to any key to use it).

The `"ble"` section holds two advanced settings:
- `input_char`: leave it `null` to auto-detect the controller's input characteristic (the bridge fills it in itself once detected), or specify a 128-bit UUID to try first. See [BLE characteristics](#ble-characteristics).
- `address`: leave it `null` to connect to any available Switch 2 Pro Controller, or set a Bluetooth address/UUID to pin this instance to a specific controller (useful for multi-controller setups).

Invalid JSON falls back to defaults and the menu bar surfaces the parse error. Unknown button names or stick directions (typos) are reported via a notification instead of being silently ignored. Two inputs may share the same key: the key is only released once both are released.

The stick threshold defaults to 0.5 and accepts values from 0.1 to 0.9. A held direction releases below 80% of the threshold to avoid chatter near the boundary.

## Multi-controller and multiple instances

Physical multi-controller testing is still pending. Assign different keyboard bindings for each player. If two processes press the same key, neither can track when the other releases it.

To run multiple controllers simultaneously, launch separate instances of the app with `--config` pointing to different mapping files:

- **From a bundled .app:**

  Finder may display **Switch2Bridge**. The installed bundle keeps its historical filename, `Switch2 Bridge.app`, so upgrades can replace it in place. Use the quoted path below if you installed it in Applications.
  ```bash
  open -n "/Applications/Switch2 Bridge.app" --args --config ~/Library/Application\ Support/Switch2Bridge/pad2.json
  ```
- **From source:**
  ```bash
  python Switch2Bridge.py --config ~/Library/Application\ Support/Switch2Bridge/pad2.json
  ```

If the specified config file does not exist, it is created with defaults.

> [!IMPORTANT]
> **Avoid port and controller collisions when running multiple instances:**
> 1. **Per-instance DSU ports:** Every fresh configuration file defaults to DSU port `26760`. Two instances cannot bind to the same UDP port. Edit the second configuration file to use another port (e.g., `"port": 26761`) or disable DSU (`"enabled": false`) on that instance.
> 2. **Controller assignment (`ble.address`):** By default, an instance connects to the first controller it discovers. To deterministically bind each instance to its own gamepad, pin each controller's Bluetooth address/UUID in its config file:
>    ```json
>    "ble": {
>      "input_char": null,
>      "address": "B9EA5233-37EF-4DD6-8A31-9EEAE20F78F8"
>    }
>    ```
>    The controller's address is printed in the connection log (`connected to Switch 2 Pro Controller @ <address>`).
> 3. **Per-instance logs:** Each instance names its log file after the configuration file (e.g. `pad2.log`), so instances do not interfere with each other's logs.

## DSU settings

The [cemuhook protocol](https://github.com/v1993/cemuhook-protocol) uses UDP. Merge this section into the existing configuration and choose **Reload mappings**.

```json
{
  "dsu": { "enabled": true, "host": "127.0.0.1", "port": 26760 }
}
```

Keep the loopback address for local play. Binding to a network interface can expose input data to other hosts. DSU clients can subscribe without a password. Disable the server if you only need keyboard output.

DSU sends each normalized stick axis as a byte (0–255, centered at 128). It uses positional buttons independent of the keyboard mappings. A/B/X/Y become Circle/Cross/Triangle/Square, Minus/Plus become Share/Options, Home becomes PS and Capture becomes Touch. GL, GR and C have no DSU binding. Motion fields are zero.

## Wired USB

Experimental in 1.5.0. Physical validation is pending. See the [hardware checklist](HARDWARE.md).

1. Disconnect the current session. Attach one Switch 2 Pro Controller using a USB-C data cable.
2. Enable **Prefer wired USB** and connect again. The bridge attempts vendor initialization and reads HID reports. If wired input fails, it can fall back to Bluetooth. Check the actual transport before reporting a USB result.
3. After unplugging, reconnect manually unless automatic connection is enabled. To return to manual BLE use, disconnect, turn off the preference and reconnect.

A pinned BLE address skips USB. The bridge also skips USB if several matching devices make selection ambiguous. No explicit pairing-write command is sent. Returning to the console after a wired session still needs testing.

Automatic connection searches at launch and retries after a lost link or wake. **Cancel** and **Disconnect** stop the current session. Turn off automatic connection to avoid a future search at launch. USB preference and automatic connection both default to off and persist as `connection.prefer_usb` and `connection.auto_connect`. **Options → Start at Login** launches the bundled app separately. To send keystrokes, grant Accessibility access, then enable **Keyboard Output** while fresh reports are arriving. If reports stop for long enough, the keyboard turns off even if the link remains open.

## Development

From a checkout of the revision you want to test, use Python 3.10+ on macOS.

```sh
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python Switch2Bridge.py
```

Use `python Switch2Bridge.py --dashboard` to show Details explicitly, including on subsequent launches.

The source process may appear as Terminal or Python in Privacy & Security. Only grant access to software you trust. The optional wired path needs a discoverable libusb runtime alongside PyUSB and hidapi.

### Tests

```sh
python tests/test_bridge.py
python tests/test_dsu.py
python tests/test_usb.py
python tests/test_system_status.py
python tests/test_dashboard.py
python -m pip install 'ruff>=0.15,<1'
ruff check .
```

BLE and keyboard tests use doubles. USB fixtures exercise transport selection and reports. DSU tests send real UDP packets on loopback. CI runs headless checks on macOS with Python 3.10, 3.12 and 3.13. Document actual hardware results separately, including controller firmware, macOS version, connection method and commit.

### Packaging

In a clean checkout with Apple command line tools, run `./build_dmg.sh`. This replaces the local `build/` and `dist/` directories, verifies and builds the pinned libusb source, collects notices and packages the app with py2app. Outputs are `dist/Switch2 Bridge.app` and `dist/Switch2Bridge-Installer.dmg`. See [third-party licensing](../ThirdParty/README.md).

The [manual release workflow](../.github/workflows/release.yml) checks the tag against `APP_VERSION` in `Switch2Bridge.py`, requires finalized versioned notes and asks for explicit hardware validation. A successful build alone does not establish hardware support.

## BLE characteristics

| UUID | Purpose |
|------|---------|
| `7492866c-ec3e-4619-8258-32755ffcc0f9` | Input reports (notifications) — absent on some units |
| `7492866c-ec3e-4619-8258-32755ffcc0f8` | Read and notify. Carries input reports on some units without `…f9` ([#15](https://github.com/mlstr0m/switch2bridge-macos/issues/15)). |
| `649d4ac9-8eb7-4e6c-af44-1ea54fe5f005` | Command channel (write without response) |
| `c765a961-d9d8-4d36-a20a-5315b111836a` | Command replies (notifications) |

UUIDs from [ndeadly/switch2_controller_research](https://github.com/ndeadly/switch2_controller_research) (`bluetooth_interface.md`) and the hardware findings in [#14](https://github.com/mlstr0m/switch2bridge-macos/issues/14).

**The input characteristic isn't fixed.** An AU-market controller in [#15](https://github.com/mlstr0m/switch2bridge-macos/issues/15) has no `…f9` at all and streams its input reports from `…f8` (which ndeadly also lists as the Pro Controller input). So the bridge resolves it at connect time rather than assuming it:

1. the UUID pinned in `mappings.json` (`ble.input_char`), if the device exposes it and it can notify.
2. Otherwise try `…f9`.
3. Otherwise it **probes** the remaining notifiable characteristics — other known UUIDs (`…f8`) first, then the same Nintendo vendor block, then other vendor UUIDs, SIG-assigned ones (battery…) last. Each candidate is subscribed for up to 3 s (eight candidates maximum) and only adopted once it streams a report of at least 11 bytes, enough to decode buttons and both sticks. The winner is written back to `ble.input_char`, so later connections skip the probing.

After BLE connects, the bridge logs the full GATT table (`GATT: N characteristic(s): …`) to `~/Library/Logs/Switch2Bridge/bridge.log`. Redact device identifiers and personal paths before sharing it.

## Input report

| Byte | Content |
|------|---------|
| 2 | `0x01` B, `0x02` A, `0x04` Y, `0x08` X, `0x10` R, `0x20` ZR, `0x40` +, `0x80` RS |
| 3 | `0x01` Down, `0x02` Right, `0x04` Left, `0x08` Up, `0x10` L, `0x20` ZL, `0x40` −, `0x80` LS |
| 4 | `0x01` Home, `0x02` Capture, `0x04` GR, `0x08` GL, `0x10` C |
| 5–7 / 8–10 | Left / right stick, two packed 12-bit values each |

Byte 4 follows ndeadly's `hid_reports.md`, [espp's Pro Controller 2 report](https://github.com/esp-cpp/espp/pull/765) and the capture in #14 — up to v1.2.4 the bridge had C and Capture swapped.

## Stick calibration

On BLE connection the bridge tries to read the controller's factory calibration over the command channel (SPI reads of `0x130A8` for the left stick and `0x130E8` for the right, 9 bytes each: centre, +travel, −travel as packed 12-bit pairs), then requests the player 1 LED. Real travel is only ~1500–1770 counts rather than the nominal 2048, so without it a fully pushed stick tops out around 0.8 in DSU. If the controller doesn't answer, the bridge silently keeps the nominal range. Check the actual stick range in Input Test and your emulator.

Frame format and addresses come from [kennethreitz's fork](https://github.com/kennethreitz/switch2bridge-macos/blob/975f329592a4ef56bd8ac2947d4d148eaf808fe0/controller_commands.py) (issue #14, MIT), itself based on [BlueRetro #1249](https://github.com/darthcloud/BlueRetro/issues/1249). The addresses match [SDL's Switch 2 driver](https://github.com/libsdl-org/SDL/blob/main/src/joystick/hidapi/SDL_hidapi_switch2.c).

## Credits

- **Aurélien Desert** — reverse engineering & implementation
- **Claude (Anthropic)** — development assistance
- Inspired by [SPro2Win](https://github.com/SquareDonut1/SPro2Win) (Windows)
- Protocol reference from [Nintendo Switch Reverse Engineering](https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering)
- Switch 2 BLE protocol: [ndeadly/switch2_controller_research](https://github.com/ndeadly/switch2_controller_research), [darthcloud & german77 (BlueRetro #1249)](https://github.com/darthcloud/BlueRetro/issues/1249)
- USB protocol findings and hardware measurements: [Kenneth Reitz’s fork](https://github.com/kennethreitz/switch2bridge-macos/tree/01d9ce57) (MIT), with [Switch2Connect](https://github.com/TommyWabg/Switch2Connect) as a protocol reference only. Command behavior cross-checked against the [SDL Switch 2 driver](https://github.com/libsdl-org/SDL/blob/main/src/joystick/hidapi/SDL_hidapi_switch2.c) (zlib).
- C/Capture fix, stick calibration and command channel findings: [issue #14](https://github.com/mlstr0m/switch2bridge-macos/issues/14) and [kennethreitz's fork](https://github.com/kennethreitz/switch2bridge-macos/tree/real-gamepad-output)
