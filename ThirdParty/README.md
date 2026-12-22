# Third-party components

Switch2Bridge source is MIT. The packaged app dynamically links libusb
(LGPL-2.1-or-later). The pinned official 1.0.30 source archive and notices
are included in the app and DMG. Rebuild with scripts/build_libusb.sh using
the official archive, SHA-256 verified before compilation. Licenses from
the runtime Python distributions hidapi, pyusb, pynput, bleak and rumps
are copied from their package metadata by scripts/collect_notices.py.
See the included files for terms, authors and notices.
Protocol references: Kenneth Reitz's MIT fork, SDL (zlib) and Switch2Connect
(protocol observations only), credited in README and usb_transport.py.
