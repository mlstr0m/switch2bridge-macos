"""A short, optional first-run prompt. The app owns all permissions and I/O."""
from pathlib import Path

import AppKit as A
import objc


class WelcomeTarget(A.NSObject):
    @objc.IBAction
    def choose_(self, sender):
        self.connect_requested = bool(sender.tag())
        sender.window().close()

    def windowWillClose_(self, notification):
        # The title bar's close button and Escape both defer the connection.
        owner = self.owner
        if owner is not None:
            self.owner = None
            notification.object().orderOut_(None)
            owner.app.finish_welcome(self.connect_requested, bool(owner.auto.state()))


class Welcome:
    def __init__(self, app):
        self.app = app
        self.target = WelcomeTarget.alloc().init()
        self.target.owner = None
        self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (432, 396)), A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable,
            A.NSBackingStoreBuffered, False,
        )
        window = self.window
        window.setTitle_("Switch2Bridge")
        window.setReleasedWhenClosed_(False)
        window.setDelegate_(self.target)
        window.setTitlebarAppearsTransparent_(True)
        window.center()
        view = window.contentView()

        image_path = Path(A.NSBundle.mainBundle().resourcePath()) / "controller.png"
        if not image_path.exists():
            image_path = Path(__file__).parent / "docs" / "controller.png"
        image = A.NSImageView.alloc().initWithFrame_(((134, 273), (164, 123)))
        image.setImage_(A.NSImage.alloc().initWithContentsOfFile_(str(image_path)))
        image.setImageScaling_(A.NSImageScaleProportionallyUpOrDown)
        image.setAccessibilityElement_(False)
        view.addSubview_(image)

        def label(text, frame, size=13, bold=False, centered=False, muted=False):
            field = A.NSTextField.wrappingLabelWithString_(text)
            field.setFrame_(frame)
            weight = A.NSFontWeightSemibold if bold else A.NSFontWeightRegular
            field.setFont_(A.NSFont.systemFontOfSize_weight_(size, weight))
            if centered:
                field.setAlignment_(A.NSTextAlignmentCenter)
            if muted:
                field.setTextColor_(A.NSColor.secondaryLabelColor())
            view.addSubview_(field)

        label("Switch 2 Pro Controller", ((16, 233), (400, 31)), 23, bold=True, centered=True)
        label("Choose Connect and allow Bluetooth.\nHold SYNC until the player lights flash.",
              ((20, 182), (392, 42)), 14, centered=True)
        label("Connect automatically", ((30, 134), (308, 20)), bold=True)
        label("Search at launch and reconnect after a drop.",
              ((30, 111), (320, 21)), muted=True)
        self.auto = A.NSSwitch.alloc().initWithFrame_(((358, 121), (44, 23)))
        self.auto.setAccessibilityLabel_("Connect automatically")
        self.auto.setAccessibilityHelp_("Search at launch and reconnect after a drop.")
        view.addSubview_(self.auto)

        divider = A.NSBox.alloc().initWithFrame_(((32, 99), (368, 1)))
        divider.setBoxType_(A.NSBoxSeparator)
        view.addSubview_(divider)
        label("Enable keyboard output from the menu bar.",
              ((30, 65), (372, 21)), muted=True)
        self.later = A.NSButton.buttonWithTitle_target_action_("Later", self.target, "choose:")
        self.connect = A.NSButton.buttonWithTitle_target_action_("Connect", self.target, "choose:")
        for tag, (button, key, x) in enumerate(((self.later, "\x1b", 186), (self.connect, "\r", 296))):
            button.setTag_(tag)
            button.setKeyEquivalent_(key)
            button.setControlSize_(A.NSControlSizeLarge)
            button.setFrame_(((x, 13), (110, 40)))
            view.addSubview_(button)
        self.auto.setNextKeyView_(self.later)
        self.later.setNextKeyView_(self.connect)
        self.connect.setNextKeyView_(self.auto)
        window.setInitialFirstResponder_(self.connect)

    def show(self):
        if self.target.owner is None:
            self.auto.setState_(int(self.app.mappings.auto_connect))
            self.target.connect_requested = False
            self.target.owner = self
        self.window.makeKeyAndOrderFront_(None)
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
