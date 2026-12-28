"""Native, main-thread inspector for one bridge profile. No device I/O here."""
from pathlib import Path

import AppKit as A
import objc
import rumps
import time

import system_status

WIDTH, HEIGHT = 576, 494


def presentation(state, transport, rate, error, watching, wired, bluetooth=None):
    """Transport setup alone does not establish that reports are arriving."""
    if state == "connected":
        source = transport or "Bridge"
        if rate > 0:
            return "Receiving input", f"{source}  ·  {rate:.1f} reports/s over a rolling window", "Disconnect"
        return "Waiting for input", f"{source} connected. Move a stick to check for input.", "Disconnect"
    if state == "idle":
        if not wired and bluetooth == "Denied":
            return "Bluetooth access denied", "Allow Bluetooth in System Settings under\nPrivacy & Security → Bluetooth.", "Settings…"
        if not wired and bluetooth == "Restricted":
            return "Bluetooth restricted", "This Mac restricts Bluetooth access. Contact your administrator.", "Connect"
        if error and not (bluetooth == "Allowed" and error.startswith("macOS refused Bluetooth")):
            if error.startswith("Controller not found"):
                return "Controller not found", "Choose Try Again, then hold SYNC\nuntil the lights flash.", "Try Again"
            if error.startswith("Connected, but no characteristic"):
                return "No readable input", "Choose Try Again and move a stick during setup.", "Try Again"
            return "Connection failed", error, "Try Again"
        if wired:
            return "Ready to connect", "Plug in a USB data cable. If unavailable, the bridge tries Bluetooth.", "Connect"
        if bluetooth == "Not requested":
            return "Ready to connect", "Choose Connect and allow Bluetooth.\nHold SYNC until the lights flash.", "Connect"
        return "Ready to connect", "Choose Connect, then hold SYNC\nuntil the lights flash.", "Connect"
    if state == "stopping":
        return "Stopping…", "Closing the session and releasing held keys.", "Stopping…"
    if state == "connecting":
        return "Connecting…", "Setting up the input channel.", "Cancel"
    title = "Reconnecting…" if state == "reconnecting" else "Searching…"
    if watching and error:
        if error.startswith("macOS refused Bluetooth"):
            return "Retrying…", "Check Bluetooth access in Privacy & Security.", "Cancel"
        return "Retrying…", error, "Cancel"
    hint = "Watching for your controller." if watching else "Keep the controller nearby."
    return title, hint + " Hold SYNC until the lights flash.", "Cancel"


class ActionTarget(A.NSObject):
    @objc.IBAction
    def invoke_(self, sender):
        self.callbacks[sender.tag()](sender)
        self.refresh()


    def toolbarAllowedItemIdentifiers_(self, toolbar):
        return [A.NSToolbarFlexibleSpaceItemIdentifier, "Mapping", A.NSToolbarSpaceItemIdentifier, "Diagnostics"]

    def toolbarDefaultItemIdentifiers_(self, toolbar):
        return self.toolbarAllowedItemIdentifiers_(toolbar)

    def toolbar_itemForItemIdentifier_willBeInsertedIntoToolbar_(self, toolbar, identifier, inserted):
        return self.items.get(identifier)


class StickPlot(A.NSView):
    """Show only fresh calibrated positions. An empty plot means no sample."""
    point = None

    def drawRect_(self, rect):
        A.NSColor.secondaryLabelColor().setStroke()
        A.NSBezierPath.bezierPathWithOvalInRect_(((2, 2), (60, 60))).stroke()
        for start, end in (((2, 32), (62, 32)), ((32, 2), (32, 62))):
            A.NSBezierPath.strokeLineFromPoint_toPoint_(start, end)
        if self.point is not None:
            x, y = self.point
            A.NSColor.controlAccentColor().setFill()
            A.NSBezierPath.bezierPathWithOvalInRect_(((27 + x * 25, 27 + y * 25), (10, 10))).fill()


class Dashboard:
    def __init__(self, app):
        self.app = app
        self.target = ActionTarget.alloc().init()
        self.target.callbacks = []
        self.target.refresh = self.refresh
        self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (WIDTH, HEIGHT)),
            A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable | A.NSWindowStyleMaskMiniaturizable,
            A.NSBackingStoreBuffered, False,
        )
        w = self.window
        w.setReleasedWhenClosed_(False)
        w.setTitle_("Switch2Bridge")
        self.copied_until = 0
        self.target.items = {}
        for identifier, title, symbol, callback in (
            ("Mapping", "Button Mapping", "keyboard", app._show_mapping),
            ("Diagnostics", "Copy Diagnostics", "doc.on.doc", self.copy_status),
        ):
            item = A.NSToolbarItem.alloc().initWithItemIdentifier_(identifier)
            item.setAutovalidates_(False)
            item.setLabel_(title)
            item.setPaletteLabel_(title)
            item.setToolTip_(title)
            item.setImage_(A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, title))
            item.setTarget_(self.target)
            item.setAction_("invoke:")
            item.setTag_(len(self.target.callbacks))
            self.target.callbacks.append(callback)
            self.target.items[identifier] = item
        self.copy = self.target.items["Diagnostics"]
        self.toolbar = A.NSToolbar.alloc().initWithIdentifier_("BridgeToolbar")
        self.toolbar.setDelegate_(self.target)
        self.toolbar.setDisplayMode_(A.NSToolbarDisplayModeIconOnly)
        w.setToolbarStyle_(A.NSWindowToolbarStyleUnified)
        w.setToolbar_(self.toolbar)
        w.setContentSize_((WIDTH, HEIGHT))
        w.center()
        self.view = w.contentView()
        application = A.NSApplication.sharedApplication()
        if application.mainMenu() is None:
            menu = A.NSMenu.alloc().init()
            app_menu = A.NSMenu.alloc().initWithTitle_("Switch2Bridge")
            item = menu.addItemWithTitle_action_keyEquivalent_("Switch2Bridge", None, "")
            item.setSubmenu_(app_menu)
            app_menu.addItemWithTitle_action_keyEquivalent_("Close Window", "performClose:", "w")
            app_menu.addItemWithTitle_action_keyEquivalent_("Quit Switch2Bridge", "terminate:", "q")
            application.setMainMenu_(menu)
        self.controls = []

        icon = A.NSImageView.alloc().initWithFrame_(self.rect(22, 20, 190, 143))
        source = Path(A.NSBundle.mainBundle().resourcePath()) / "controller.png"
        if not source.exists():
            source = Path(__file__).parent / "docs" / "controller.png"
        icon.setImage_(A.NSImage.alloc().initWithContentsOfFile_(str(source)))
        icon.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
        icon.setAccessibilityElement_(False)
        self.view.addSubview_(icon)
        self.label("Switch 2 Pro Controller", 226, 20, 318, 31, 22, bold=True)
        self.status_icon = self.symbol("circle", 226, 54)
        self.heading = self.label("", 249, 56, 287, 22, 14, bold=True)
        self.hint = self.label("", 226, 78, 318, 38, 13, muted=True)
        self.action = self.button("Connect", 222, 117, 130, self.primary_action)
        self.action.setControlSize_(A.NSControlSizeLarge)
        self.action.setKeyEquivalent_("\r")
        self.action.setFrame_(self.rect(222, 117, 130, 40))

        self.tabs = A.NSSegmentedControl.segmentedControlWithLabels_trackingMode_target_action_(
            ["Overview", "Input Test", "Settings"], A.NSSegmentSwitchTrackingSelectOne,
            self.target, "invoke:")
        self.tabs.setFrame_(self.rect(126, 179, 324, 31))
        self.tabs.setSelectedSegment_(0)
        self.tabs.setTag_(len(self.target.callbacks))
        self.target.callbacks.append(self.change_page)
        self.view.addSubview_(self.tabs)
        self.controls.append(self.tabs)
        self.testing = False
        self.timer = rumps.Timer(self.update_sample, 1 / 20)
        self.pages = []
        root = self.view
        self.panel(32, 218, 512, 176)
        self.page(root)
        self.values = {}
        self.permissions = {}
        for index, (key, symbol, title, privacy) in enumerate((
            ("bluetooth", "dot.radiowaves.left.and.right", "Bluetooth access", "Bluetooth"),
            ("controller", "gamecontroller", "macOS gamepad", None),
            ("keyboard", "keyboard", "Keyboard output", "Accessibility"),
            ("dsu", "waveform.path", "DSU server", None),
        )):
            y = 218 + 44 * index
            if index:
                self.line(76, y, 452)
            self.symbol(symbol, 48, y + 11)
            self.label(title, 76, y + 13, 132, 21, 13)
            self.values[key] = self.label("", 210, y + 13, 210, 21, 13, muted=True)
            if privacy:
                button = self.button("Privacy…", 437, y + 6, 95,
                                     lambda _, pane=privacy: self.settings(pane))
                button.setAccessibilityLabel_(f"Open {privacy} privacy settings")
                self.permissions[key] = button
            elif key == "dsu":
                self.dsu = self.toggle("Enable DSU server", y + 11, app._toggle_dsu)
            else:
                self.values[key].setToolTip_("Checks for a matching HID device across all players.")
        self.note("Bluetooth can work even when macOS doesn’t list a gamepad.")

        self.page(root)
        self.plots = []
        for x, side in ((50, "Left"), (304, "Right")):
            plot = StickPlot.alloc().initWithFrame_(self.rect(x, 232, 64, 64))
            plot.setAccessibilityElement_(False)
            self.view.addSubview_(plot)
            self.plots.append(plot)
            self.label(side + " stick", x + 76, 245, 145, 21, 13, bold=True)
        self.left = self.label("", 126, 266, 156, 24, 13, muted=True)
        self.right = self.label("", 380, 266, 156, 24, 13, muted=True)
        self.line(50, 310, 476)
        self.label("Buttons held", 48, 323, 220, 22, 13, bold=True)
        self.pressed = self.label("", 48, 344, 480, 43, 13, muted=True)
        self.note("Keys stay muted after testing. Enable Keyboard Output to resume.")

        self.page(root)
        self.usb = self.toggle("Prefer wired USB", 237, app._toggle_usb)
        self.auto = self.toggle("Auto-connect on launch", 297, app._toggle_auto)
        self.label("Prefer wired USB", 48, 228, 400, 20, 13, bold=True)
        self.label("Experimental. Pinned Bluetooth profiles skip USB.", 48, 248, 430, 20, 13, muted=True)
        self.line(50, 278, 476)
        self.label("Auto-connect on launch", 48, 288, 400, 20, 13, bold=True)
        self.label("Search at launch and reconnect after a drop.", 48, 308, 430, 20, 13, muted=True)
        self.line(50, 338, 476)
        self.button("Show Mappings File", 44, 350, 169, app._reveal_mappings)
        self.button("Reload Mappings", 221, 350, 164, app._reload_mappings)
        self.button("Open Logs…", 393, 350, 139, app._open_logs)
        self.note("Mapping changes take effect when you reload the file.")
        self.view = root
        self.line(32, 434, 512)
        self.symbol("keyboard", 48, 449)
        self.mute_title = self.label("Keyboard Output", 76, 451, 250, 21, 13)
        self.mute = self.toggle("Keyboard Output", 449, app._toggle_mute)
        self.mute.setToolTip_("Send mapped keys to the focused app while receiving input.")
        self.change_page(self.tabs)
        for current, following in zip(self.controls, self.controls[1:] + self.controls[:1], strict=True):
            current.setNextKeyView_(following)
        w.setInitialFirstResponder_(self.action)

    def page(self, root):
        frame = self.rect(0, 214, WIDTH, 216)
        self.view = A.NSView.alloc().initWithFrame_(frame)
        self.view.setBoundsOrigin_(frame[0])
        self.pages.append(self.view)
        root.addSubview_(self.view)

    def change_page(self, sender):
        selected = sender.selectedSegment()
        for index, view in enumerate(self.pages):
            view.setHidden_(index != selected)
        self.testing = selected == 1
        mute_label = "Keyboard Off During Test" if self.testing else "Keyboard Output"
        self.mute_title.setStringValue_(mute_label)
        self.mute.setAccessibilityLabel_(mute_label)
        if self.testing:
            self.app.bridge.set_keyboard_muted(True)
            self.app._mute_item.state = 0
            self.update_sample(None)
            self.timer.start()
        else:
            self.timer.stop()

    def update_sample(self, timer):
        if timer and self.window.isMiniaturized():
            return
        if timer and not self.window.isVisible():
            self.timer.stop()
            self.testing = False
            self.app._refresh_menu()
            return
        sample = self.app.bridge.input_sample
        if not self.app.bridge.is_connected or not sample or time.monotonic() - sample[0] > 0.5:
            for plot in self.plots:
                if plot.point is not None:
                    plot.point = None
                    plot.setNeedsDisplay_(True)
            self.left.setStringValue_("—")
            self.right.setStringValue_("—")
            self.pressed.setStringValue_(
                "Waiting for input" if self.app.bridge.is_connected else "Connect a controller to test inputs."
            )
            return
        _, b2, b3, b4, lx, ly, rx, ry = sample
        names = ("B A Y X R ZR + RS", "↓ → ← ↑ L ZL − LS", "Home Capture GR GL C")
        pressed = [name for byte, group in zip((b2, b3, b4), names, strict=True)
                   for bit, name in enumerate(group.split()) if byte & (1 << bit)]
        for plot, point in zip(self.plots, ((lx, ly), (rx, ry)), strict=True):
            if point != plot.point:
                plot.point = point
                plot.setNeedsDisplay_(True)
        self.left.setStringValue_(f"X {lx:+.2f}    Y {ly:+.2f}")
        self.right.setStringValue_(f"X {rx:+.2f}    Y {ry:+.2f}")
        self.pressed.setStringValue_("   ".join(pressed) or "None")

    @staticmethod
    def settings(pane):
        url = A.NSURL.URLWithString_("x-apple.systempreferences:com.apple.preference.security?Privacy_" + pane)
        A.NSWorkspace.sharedWorkspace().openURL_(url)

    @staticmethod
    def rect(x, y, width, height):
        return ((x, HEIGHT - y - height), (width, height))

    def panel(self, x, y, width, height):
        box = A.NSBox.alloc().initWithFrame_(self.rect(x, y, width, height))
        box.setBoxType_(A.NSBoxCustom)
        box.setTitlePosition_(A.NSNoTitle)
        box.setCornerRadius_(12)
        box.setBorderWidth_(1)
        box.setBorderColor_(A.NSColor.separatorColor())
        box.setFillColor_(A.NSColor.controlBackgroundColor())
        self.view.addSubview_(box)

    def line(self, x, y, width):
        box = A.NSBox.alloc().initWithFrame_(self.rect(x, y, width, 1))
        box.setBoxType_(A.NSBoxSeparator)
        self.view.addSubview_(box)

    def label(self, text, x, y, width, height, size, bold=False, muted=False):
        field = A.NSTextField.wrappingLabelWithString_(text)
        field.setFrame_(self.rect(x, y, width, height))
        field.setFont_(A.NSFont.systemFontOfSize_weight_(size, A.NSFontWeightSemibold if bold else A.NSFontWeightRegular))
        if muted:
            field.setTextColor_(A.NSColor.secondaryLabelColor())
        self.view.addSubview_(field)
        return field

    def note(self, text):
        self.label(text, 32, 404, 512, 21, 12, muted=True)

    def symbol(self, name, x, y):
        image = A.NSImageView.alloc().initWithFrame_(self.rect(x, y, 22, 22))
        image.setImage_(A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None))
        image.setContentTintColor_(A.NSColor.secondaryLabelColor())
        image.setAccessibilityElement_(False)
        self.view.addSubview_(image)
        return image

    def button(self, text, x, y, width, callback):
        button = A.NSButton.buttonWithTitle_target_action_(text, self.target, "invoke:")
        button.setFrame_(self.rect(x, y, width, 31))
        return self.bind(button, callback)

    def toggle(self, title, y, callback):
        switch = A.NSSwitch.alloc().initWithFrame_(self.rect(484, y, 44, 23))
        switch.setTarget_(self.target)
        switch.setAction_("invoke:")
        switch.setAccessibilityLabel_(title)
        return self.bind(switch, callback)

    def bind(self, control, callback):
        control.setTag_(len(self.target.callbacks))
        self.target.callbacks.append(callback)
        self.view.addSubview_(control)
        self.controls.append(control)
        return control

    def primary_action(self, sender):
        if self.open_bluetooth_settings:
            self.settings("Bluetooth")
        else:
            self.app._on_action(sender)

    def copy_status(self, sender):
        if self.app._copy_diagnostics(sender):
            self.copied_until = A.NSProcessInfo.processInfo().systemUptime() + 2

    def show(self):
        self.change_page(self.tabs)
        self.refresh()
        self.window.makeKeyAndOrderFront_(None)
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)

    def refresh(self):
        copied = A.NSProcessInfo.processInfo().systemUptime() < self.copied_until
        self.copy.setImage_(A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            "checkmark" if copied else "doc.on.doc", "Copied" if copied else "Copy Diagnostics"))

        app = self.app
        bridge = app.bridge
        state = app._current_state()
        values = system_status.snapshot().copy()
        rate = bridge.report_rate.snapshot()[0]
        title, hint, action = presentation(state, bridge.transport, rate, app._idle_note,
                                           app.mappings.auto_connect, bridge.usb_allowed(), values["bluetooth"])
        needs_ble = state == "idle" and not bridge.usb_allowed()
        self.open_bluetooth_settings = needs_ble and values["bluetooth"] == "Denied"
        restricted = needs_ble and values["bluetooth"] == "Restricted"
        self.heading.setStringValue_(title)
        self.hint.setStringValue_(hint)
        if self.hint.cell().cellSizeForBounds_(self.hint.bounds()).height > self.hint.bounds().size.height:
            self.hint.setStringValue_("Check Bluetooth and the controller. Hover here for details.")
        self.hint.setAccessibilityLabel_(hint)
        self.hint.setToolTip_(hint)
        self.action.setTitle_(action)
        if state == "idle":
            self.action.setKeyEquivalent_("\r")
        else:
            self.action.setKeyEquivalent_("\x1b" if action in ("Cancel", "Stop") else "")
        active = state == "connected" and rate > 0
        warning = state == "idle" and title != "Ready to connect"
        symbol = "checkmark.circle.fill" if active else "exclamationmark.triangle" if warning else (
            "circle" if state == "idle" else "clock")
        self.status_icon.setImage_(A.NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, None))
        self.status_icon.setContentTintColor_(A.NSColor.systemGreenColor() if active else
                                             A.NSColor.systemOrangeColor() if warning else A.NSColor.secondaryLabelColor())
        for key, button in self.permissions.items():
            hidden = values[key] == "Allowed"
            if key == "bluetooth":
                hidden = hidden or values[key] in ("Not requested", "Restricted") or self.open_bluetooth_settings
            button.setHidden_(hidden)
        self.action.setEnabled_(state != "stopping" and not restricted)
        values["dsu"] = "Could not start" if app.mappings.dsu_enabled else "Off"
        if app.dsu.running:
            count = app.dsu.client_count()
            values["dsu"] = f"Port {app.dsu.port}  ·  {count} client{'s' if count != 1 else ''}"
        if values["controller"] == "No HID match":
            values["controller"] = "Not detected"
        if bridge.keyboard_muted:
            values["keyboard"] = {"Allowed": "Muted", "Not allowed": "Muted · Needs Accessibility"}.get(
                values["keyboard"], "Muted · Access unknown")
        elif values["keyboard"] == "Not allowed":
            values["keyboard"] = "Needs Accessibility"
        self.mute.setState_(int(not bridge.keyboard_muted))
        self.mute.setEnabled_(not self.testing and (not bridge.keyboard_muted or active))
        self.usb.setEnabled_(app.mappings.ble_address is None)
        self.usb.setToolTip_("Pinned Bluetooth profiles skip USB." if app.mappings.ble_address else "Applies on the next connection.")
        for key, label in self.values.items():
            label.setStringValue_(values[key])
        self.dsu.setState_(int(app.mappings.dsu_enabled))
        self.usb.setState_(int(app.mappings.prefer_usb))
        self.auto.setState_(int(app.mappings.auto_connect))
