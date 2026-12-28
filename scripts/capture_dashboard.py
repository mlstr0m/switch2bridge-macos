"""Render the actual AppKit window with an isolated default profile on a Mac."""
from pathlib import Path
import sys
import tempfile

import AppKit as A

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Switch2Bridge as bridge

if __name__ == "__main__":
    ns = A.NSApplication.sharedApplication()
    ns.setActivationPolicy_(A.NSApplicationActivationPolicyAccessory)
    ns.finishLaunching()
    ns.activateIgnoringOtherApps_(True)
    with tempfile.TemporaryDirectory() as profile:
        bridge.CONFIG_DIR = Path(profile)
        bridge.MAPPINGS_FILE = Path(profile) / "preview.json"
        app = bridge.Switch2BridgeApp()
        app._started = True
        try:
            app._show_dashboard(None)
            window = app.dashboard.window
            for mode, name, page in (
                ("light", "NSAppearanceNameAqua", 0), ("dark", "NSAppearanceNameDarkAqua", 0),
                ("options", "NSAppearanceNameAqua", 2), ("test", "NSAppearanceNameDarkAqua", 1),
            ):
                app.dashboard.tabs.setSelectedSegment_(page)
                app.dashboard.change_page(app.dashboard.tabs)
                app.dashboard.refresh()
                window.setAppearance_(A.NSAppearance.appearanceNamed_(name))
                deadline = A.NSDate.dateWithTimeIntervalSinceNow_(0.5)
                while deadline.timeIntervalSinceNow() > 0:
                    event = ns.nextEventMatchingMask_untilDate_inMode_dequeue_(
                        A.NSEventMaskAny, deadline, A.NSDefaultRunLoopMode, True)
                    if event:
                        ns.sendEvent_(event)
                    ns.updateWindows()
                print(mode, "active:", ns.isActive(), "key:", window.isKeyWindow())
                window.display()
                view = window.contentView().superview()
                bounds = view.bounds()
                rep = view.bitmapImageRepForCachingDisplayInRect_(bounds)
                view.cacheDisplayInRect_toBitmapImageRep_(bounds, rep)
                png = rep.representationUsingType_properties_(A.NSBitmapImageFileTypePNG, {})
                (ROOT / "docs" / f"dashboard-{mode}.png").write_bytes(bytes(png))
        finally:
            app._shutdown()
