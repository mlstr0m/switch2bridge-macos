# Rebuild the Universal 2 disk image

Use an Apple silicon Mac with Xcode and its command-line tools. The release build used macOS 27.3.1 and Xcode 27.3. Start in a clone of the repository with the release tag fetched.

```sh
root=$(mktemp -d /tmp/S2B-release.XXXXXXXX)
git worktree add --detach "$root/src" v1.5.0
cd "$root/src"
bash scripts/universal.sh
```

Keep the temporary worktree and the temporary Python folder printed by the script until verification is complete. The installer is in `dist/Switch2Bridge-Installer.dmg`. Disk image metadata and signatures can vary between builds. Use the published digest to verify the downloaded release.

The recipe verifies the SHA-256 and Apple installer signature of the Python Software Foundation universal2 package. It extracts the framework in isolation and adjusts local library references without installing system software. The Python dependencies are hash-pinned in `scripts/universal.lock`. HIDAPI and libusb compile from source for both targets. The app excludes build-only Cython and unused Tk bindings.

Before ad hoc signing, the recipe drops the build interpreter path and normalizes fixed-width upstream source paths and documentation examples. It checks embedded Python archives, both Mach-O slices, linked libraries, symlinks and deployment targets. Repeat the audit on the mounted app before distribution.

```sh
.venv/bin/python scripts/universal_audit.py "/path/to/Switch2 Bridge.app"
codesign --verify --deep --strict "/path/to/Switch2 Bridge.app"
```

A valid ad hoc signature checks package integrity. It provides no Developer ID identity or Apple notarization. Keep Gatekeeper enabled. Test launches separately from the architecture audit and complete the [controller checklist](HARDWARE.md) on physical devices.
