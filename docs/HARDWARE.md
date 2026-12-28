# Switch2Bridge hardware test plan

[Install](../README.md#install) · [Mappings](guide.md#keyboard-mappings) · [Report template](#report-template)

Use this checklist with a physical Nintendo Switch 2 Pro Controller. Each row describes an expected result to verify. A checklist entry is never evidence that a test passed. Mark **Pass**, **Fail**, **Blocked** or **Skipped** for each ID. Include the actual result and the build you tested. Partial reports are useful.

## Before you start

- Record the exact release or commit and disk image checksum. The earlier 1.5.0 beta also displayed 1.5.0. Include the artifact name, not just the version shown in the app.
- Record your Mac model, processor, macOS build, controller firmware if known, keyboard layout and emulator version. Note any hub or cable. Test the bundled app from Applications and label source runs separately.
- Quit other copies and controller utilities. Back up `~/Library/Application Support/Switch2Bridge/mappings.json`. For first-launch tests, use a clean macOS user account if available. Keep macOS protections enabled.
- Start with one charged controller, USB unplugged and the console asleep. Leave automatic connection and keyboard output off. Keep DSU on loopback. Close chats, terminals and documents before arming the keyboard. Use an emulator’s binding screen or an empty disposable document.
- **Stop if a key stays down or input reaches another app.** Disable keyboard output, disconnect and quit. If necessary, tap and release the affected physical key. Record what happened before running another trial.

## 1 · Connection and permissions

| ID | Action | Expected observation |
| --- | --- | --- |
| A1 | Launch from Applications. Choose Later, then open the menu bar icon. Relaunch. | Setup dismisses without scanning. The menu remains available. No routine dashboard or success alert. |
| A2 | In a clean account, choose Connect. Deny the Bluetooth request. Reopen the menu and Details. | The denial is actionable. The app does not claim to receive input. No repeated permission prompts. If access is restricted by management, record that separately. |
| A3 | Restore Bluetooth permission in Privacy & Security. Relaunch if macOS requests it. Choose Connect and hold SYNC until the player lights flash. | Search progresses to a link. Check for fresh reports separately. Note whether macOS lists a gamepad. A missing HID entry alone does not establish failure. |
| A4 | With automatic connection off, let the controller sleep and search without waking it. Repeat and cancel during scanning. | The manual search ends after roughly 30 seconds. The retry instruction is readable. Cancel stops the attempt and a late device cannot start a session. |
| A5 | Trigger Connect twice quickly, including once from Details if available. | One session opens. No duplicate reports or key events. Record whether the second command has already changed to Cancel. |
| A6 | If the link opens but input never arrives, wait, then move a stick and press A. | Waiting remains distinct from receiving. A positive activity indicator requires fresh decoded reports. If the signal stalls while the link remains open, check that previously enabled keyboard output switches off and releases any held key. Mark Skipped if the no-input state never occurs. |

## 2 · Input and output

| ID | Action | Expected observation |
| --- | --- | --- |
| B1 | Open Input Test. Press A, B, X, Y, both shoulders and triggers, +, −, Home, Capture, C, GL, GR, both stick clicks and each D-pad direction. Press two buttons together. | The held list follows each physical control, including C and Capture separately. Releasing clears the list. The keyboard stays off. |
| B2 | Center each stick, move slowly to each edge, circle the rim and return to center. Disconnect. | Both plots follow the correct stick and axis. Record drift, ranges and factory calibration if known. A stale or missing sample must not appear as a live centered stick. |
| B3 | Exit the test. Deny Accessibility, try keyboard output, then grant access to the trusted app and retry. Repeat after revocation if safe. | Keyboard status reflects the permission. Granting access alone does not start typing. DSU works independently. Record any relaunch required by macOS. |
| B4 | In the emulator’s binding screen, enable keyboard output and check A → Z, L → Q, ZL → 1, held directions and modifiers. Repeat on US QWERTY and French AZERTY if available. | Record the actual binding, any layout differences and key-up. A character in a text field alone cannot confirm what the emulator recognizes. |
| B5 | With keyboard output enabled, hold A and open Input Test. Leave the test, return to the binding screen and move both sticks. | The held key releases. Input Test sends no keys. Leaving it keeps keyboard output off until explicitly enabled. |
| B6 | In a copied profile, map two inputs to one key. Hold both and release in each order. Reload a changed mapping during a hold. Separately switch keyboard layout during a hold. | The shared key releases only after the last input. The original binding must not remain held after reload or layout change. Record any unexpected repeat or replacement key. |
| B7 | Disable keyboard output. Connect a DSU client at `127.0.0.1:26760`. Bind both sticks, test buttons and disconnect. | Check analog travel and neutral state in the emulator. DSU uses [positional buttons](guide.md#dsu-settings). GL, GR and C have no DSU binding. A client count alone is insufficient. |
| B8 | Test one supported output at a time in an actual game. Record the title, emulator, version, input backend and result. | Confirm movement, release and at least two actions in play. Report binding-screen results separately from gameplay. |

## 3 · Interrupted sessions

Repeat C1–C4 with automatic connection **off** and **on**. Begin each trial with a working connection. If safe, hold a mapped key in the binding screen and observe DSU independently. Record whether the last key releases, both sticks return to neutral in the client and the app stops showing live input. Keyboard output must stay off after a loss until explicitly enabled.

| ID | Action | Expected observation |
| --- | --- | --- |
| C1 | Choose Disconnect. Wake the controller and wait at least a minute. Sleep and wake the Mac. | No unattended reconnection after the deliberate stop. A new manual request works. |
| C2 | Let the controller sleep or move out of range. Bring it back. | Manual mode waits for Connect. Automatic mode keeps looking and can resume once the controller is discoverable. Record whether SYNC was necessary. |
| C3 | Sleep the Mac while linked, then wake it. Repeat from idle. | The old session closes cleanly. Only an eligible automatic session resumes. An idle or deliberately stopped session stays stopped. |
| C4 | Turn Bluetooth off and back on only if you have another way to control the Mac. Cancel during an automatic retry delay, then restore the radio. | A radio failure is distinguishable from permission denial. Cancel remains available between attempts and prevents a late reconnect. |
| C5 | Quit while holding A. Repeat during a search. Relaunch with automatic connection off. | No held key, orphan search or occupied DSU port. Keyboard output starts off. |
| C6 | Test Start at Login independently of automatic connection. Log out and in if safe, then restore both preferences. | Launch, search and keyboard output remain separate. Starting at login alone must not enable the keyboard or automatic search. |

## 4 · Optional coverage

- **D1 · Wired USB, experimental.** Disconnect, enable Prefer wired USB and attach one controller using a known data cable. Confirm the actual transport in Details before repeating B1, B2, B5, B7 and C1. A Bluetooth fallback is **not a USB pass**. Unplug during initialization and during a hold. Record cleanup and the next transport. Try a different port or cable if needed. Check that pinned Bluetooth profiles skip USB.
- **D2 · Return to console.** Quit the bridge, unplug and reconnect the controller to its console. Record whether normal wake works or pairing is required. Avoid modifying firmware or resetting the controller during this trial.
- **D3 · Two controllers.** Follow the [profile guide](guide.md#multi-controller-and-multiple-instances). Use distinct ports, controller assignments and keys. Verify input isolation, quit one instance and confirm the other keeps working. In a separate disposable trial, deliberately reuse an occupied port. Check for a clear DSU failure and recover by changing the port.
- **D4 · Accessibility.** Test keyboard-only navigation, Return and Escape, menu shortcuts, VoiceOver labels and focus after reopening Details. Compare Light, Dark, Increase Contrast and Reduce Motion. Check long errors and distinguish status without relying on color. Restore settings afterward.
- **D5 · Timing.** Record transport, test duration, report rate and visible gaps under a repeatable input sequence. These measure report delivery. For a performance comparison follow the [timing protocol](SWIFT.md#evidence-required-for-a-speed-claim) and record game response separately.

## Report template

Copy Diagnostics creates a local summary. Read it before sharing. Leave out raw logs, Bluetooth addresses, device names, custom mappings, personal paths and unrelated screenshots. If requested, include only the relevant redacted lines and the input characteristic suffix, such as `…f8` or `…f9`. Never publish an entire profile.

```text
Build / commit / DMG checksum
Mac model / chip / macOS build
Controller firmware / number of controllers
Installed app or source / fresh install or upgrade
Actual transport / cable or hub / BLE characteristic suffix if known
Automatic connection / Start at Login / keyboard output / DSU
Keyboard layout / emulator version / game / input backend
Test ID and result (Pass, Fail, Blocked, Skipped)
Steps / expected / observed / reproduction count
Held key released? DSU neutral? Reconnected? Needed SYNC?
Redacted diagnostics and any recovery steps
```

Restore your original profile and preferences. Check [existing reports](https://github.com/mlstr0m/switch2bridge-macos/issues) before opening an issue. Report software simulations, physical input and gameplay as distinct results.
