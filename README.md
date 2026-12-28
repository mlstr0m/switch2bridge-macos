<p align="center">
  <img src="docs/icon.png" width="96" alt="">
</p>
<h1 align="center">Switch2Bridge</h1>
<p align="center">
  Use your Nintendo Switch 2 Pro Controller on Mac.<br>
  Map buttons to keys or send analog input to a DSU-compatible emulator.
</p>
<p align="center">
  <a href="https://github.com/mlstr0m/switch2bridge-macos/releases"><strong>Download for macOS</strong></a> ·
  <a href="#install">Install</a> ·
  <a href="#choose-an-output">Emulator setup</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/welcome-dark.png">
    <img src="docs/welcome.png" width="480" alt="First launch of Switch2Bridge with a choice to connect now or later">
  </picture>
</p>

## What’s new in 1.5.0

- **Connect from the menu bar.** After the first setup, open a window only when you want to test inputs or change settings.
- **Choose what happens automatically.** Start at Login, Auto-connect and Keyboard Output are separate controls. Keyboard output starts off, including after an upgrade.
- **See where input stops.** Check the active connection, incoming reports and output permissions independently. Try [wired USB](docs/guide.md#wired-usb) as an experimental alternative to Bluetooth LE.

> [!IMPORTANT]
> Physical controller validation for 1.5.0 is pending. See the [hardware test plan](docs/HARDWARE.md). Switch2Bridge sends keystrokes and DSU packets. Games that require a native macOS gamepad may ignore both. Rumble and motion controls are unavailable.

<p align="center">
  <img src="docs/menu.png" width="550" alt="AppKit menus with simulated Bluetooth states, waiting for input and receiving input">
</p>

The menus show simulated sessions on a neutral background. The first-run window was captured inactive.

## Install

Use a Nintendo Switch 2 Pro Controller and a Mac running macOS Ventura 13 or later. The Universal 2 disk image includes Python and targets Apple silicon and Intel. Launch testing used Apple silicon on macOS 27.3.1. Intel and macOS 13 were checked at the binary level only.

Like 1.4.0, this app is ad hoc signed and not notarized. The hosted macOS build runner was unavailable, so 1.5.0 was built locally with the [locked Universal 2 recipe](docs/UNIVERSAL.md).

1. Choose a disk image from [Releases](https://github.com/mlstr0m/switch2bridge-macos/releases). For `Switch2Bridge-v1.5.0.dmg`, run `shasum -a 256 ~/Downloads/Switch2Bridge-v1.5.0.dmg` and compare the result with the published checksum. Stop if the values differ.
2. Quit any running copy, open the disk image and drag the app into **Applications**. Launch it from there. Finder may display **Switch2Bridge** while the filename remains `Switch2 Bridge.app`.
3. If macOS blocks the app, review [Apple’s guidance](https://support.apple.com/en-us/102445) before deciding whether to open it. Keep Gatekeeper enabled.

**Upgrading or rolling back?** Back up `~/Library/Application Support/Switch2Bridge/mappings.json` first. To return to [1.4.0](https://github.com/mlstr0m/switch2bridge-macos/releases/tag/v1.4.0), quit 1.5.0, replace the app with the older build and restore your saved profile. The older version handles keyboard output differently. Check your mappings and focus the intended app before connecting.

## First connection

1. Choose **Connect** on first launch. If you chose **Later**, use the controller icon in the Mac menu bar.
2. Allow Bluetooth when prompted. Hold the controller’s small **SYNC** button until the player lights flash. You can start the search directly in Switch2Bridge, even if System Settings doesn’t list a gamepad.
3. Open **Input Test…** and move both sticks. Check that the display follows your movements. Leave the test before enabling keyboard output. DSU can continue during the test.

A manual search lasts about 30 seconds. Choose **Connect automatically** during setup or enable auto-connect in **Settings…** to search on launch and retry after a lost connection or wake. **Cancel** stops a search. **Disconnect** ends the current session without reconnecting. Turn off Auto-connect to prevent another search at the next launch. **Options → Start at Login** only launches the app.

## Choose an output

**Keyboard.** If you see **Allow Keyboard Access…**, grant [Accessibility access](https://support.apple.com/guide/mac-help/allow-accessibility-apps-to-access-your-mac-mh43185/mac) only if you want key events. Once input is arriving, enable **Keyboard Output** from the menu or Details. If the option is dimmed, exit Input Test and move a stick. Mapped keys go to the **focused app**. Turn output off before switching to a chat or editor. The app turns it off during Input Test, on sleep and when the connection or incoming reports stop. Enable it again when ready.

**DSU.** The local UDP server defaults to `127.0.0.1:26760`. DSU carries analog stick positions without requiring Accessibility. Keep the server on loopback. A client can subscribe without a password. Disable DSU if you only want keystrokes.

| Destination | Set up the input | Check before playing |
| --- | --- | --- |
| Ryujinx | In **Settings → Input**, select **Keyboard** and **Pro Controller**. Bind the [default keys](docs/guide.md#keyboard-mappings). | A maps to Z. Sticks use WASD and IJKL for eight-way movement. |
| Dolphin | In **Controller Settings → Alternate Input Sources**, enable **DSU Client** and add the local server. | Select the DSU device and bind both analog sticks. |
| Cemu | In **Input settings**, add a **DSUController** using the local server. | Check the axes and button assignments in the input screen. |

These are setup instructions. Verify the bindings in your emulator version. A connected DSU client alone cannot confirm that a game receives input.

[Custom mappings](docs/guide.md#keyboard-mappings) · [Multiple controllers](docs/guide.md#multi-controller-and-multiple-instances) · [DSU settings](docs/guide.md#dsu-settings)

## Troubleshooting

Open **Details…** from the menu bar. A Bluetooth or USB link can exist without fresh reports. The report rate measures activity and cannot tell you how quickly a game responds.

| Symptom | Next step |
| --- | --- |
| Search times out | Put any nearby console to sleep. Try again and hold SYNC during the search. Check **System Settings → Privacy & Security → Bluetooth**. For a source run, look for Terminal or Python. |
| Connected, waiting for input | Move a stick. If the test stays empty, reconnect while moving it. Some controllers use a [different BLE characteristic](docs/guide.md#ble-characteristics). |
| Input Test works but keys do nothing | Exit the test, check Accessibility, enable Keyboard Output and focus the emulator. Compare the emulator’s bindings with your mappings. |
| DSU server cannot start or the emulator sees no input | Check the host and port on both sides. Use a different UDP port for each player. |
| A cable is attached but the menu says Bluetooth | Use a data cable with one controller. Enable **Prefer wired USB** in Settings and reconnect. A profile pinned to a Bluetooth address skips USB. |

## Help and contributions

[Search issues](https://github.com/mlstr0m/switch2bridge-macos/issues) or [report a problem](https://github.com/mlstr0m/switch2bridge-macos/issues/new). Include the build, macOS version, Mac model, controller firmware if known, actual transport, emulator version and steps to reproduce. **Options → Copy Diagnostics** puts a summary on your clipboard without device names, identifiers, custom keys or paths. Review it before sharing. Raw logs may contain personal data.

[Build and test](docs/guide.md#development) · [Run a hardware check](docs/HARDWARE.md) · [Protocol and credits](docs/guide.md#credits) · [MIT license](LICENSE) · [Third-party notices](ThirdParty/README.md)

Independent project. No affiliation with or endorsement by Nintendo.
