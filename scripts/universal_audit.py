"""Prepare release metadata before ad hoc signing. Audit both slices and zip members."""

from collections import Counter
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import zipfile


def run(*args):
    return subprocess.check_output(args, text=True)


def scrub(data):
    # Fixed-width upstream CPython source paths in assertion messages and
    # platformdirs documentation examples. Preserve offsets and marshal lengths.
    for old, new in [
        (b"/Users/nad/build_macos_installer-", b"/build/src/build_macos_installer-"),
        (b"/Users/trentm/", b"/sample/userx/"),
    ]:
        assert len(old) == len(new)
        data = data.replace(old, new)
    return data


def check(data, path):
    if any(
        x in data
        for x in (
            b"/Users/",
            b"/private/var/folders/",
            b"/Users/".decode().encode("utf-16be"),
        )
    ):
        raise ValueError(f"Personal path in {path}")


def audit(app, prepare):
    info = app / "Contents/Info.plist"
    meta = plistlib.loads(info.read_bytes())
    assert meta["LSMinimumSystemVersion"] == "13.0"
    if prepare:
        meta["PythonInfoDict"].pop("PythonExecutable", None)
        info.write_bytes(plistlib.dumps(meta))
    counts = Counter()
    for p in app.rglob("*"):
        if p.is_symlink():
            assert p.resolve(strict=True).is_relative_to(app), p
            continue
        if not p.is_file():
            continue
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as src:
                entries = [(i, src.read(i)) for i in src.infolist()]
            if prepare:
                with zipfile.ZipFile(p, "w") as dst:
                    for i, item in entries:
                        dst.writestr(i, scrub(item))
            with zipfile.ZipFile(p) as src:
                for name in src.namelist():
                    check(src.read(name), name)
        data = p.read_bytes()
        if prepare and data != scrub(data):
            data = scrub(data)
            p.write_bytes(data)
        check(data, p)
        if data[:4].hex() not in (
            "cafebabe",
            "cafebabf",
            "cffaedfe",
            "feedfacf",
            "cefaedfe",
            "feedface",
        ):
            continue
        assert set(run("lipo", "-archs", p).split()) == {"arm64", "x86_64"}, p
        # macOS treats Python extensions in Resources as data during deep signing.
        if prepare and p.suffix == ".so":
            run("codesign", "--force", "--sign", "-", p)
        if not prepare:
            run("codesign", "--verify", "--strict", "--all-architectures", p)
        for arch in ("arm64", "x86_64"):
            doc = run("otool", "-arch", arch, "-l", p)
            floor = re.findall(r"\bminos +([0-9.]+)", doc) or re.findall(
                r"LC_VERSION_MIN_MACOSX\s+cmdsize\s+\d+\s+version\s+([0-9.]+)", doc
            )
            assert len(floor) == 1 and tuple(map(int, floor[0].split("."))) <= (
                13,
                0,
                0,
            ), (p, floor)
            counts[arch, floor[0]] += 1
            for line in run("otool", "-arch", arch, "-L", p).splitlines()[1:]:
                lib = line.strip().split(" (compatibility")[0]
                if lib.startswith(("/System/Library/", "/usr/lib/")):
                    continue
                dep = lib.replace(
                    "@executable_path", str(app / "Contents/MacOS")
                ).replace("@loader_path", str(p.parent))
                assert Path(dep).resolve(strict=True).is_relative_to(app), (p, lib)
    assert sum(counts.values()) >= 20
    print("Verified deployment targets", counts)


if __name__ == "__main__":
    audit(Path(sys.argv[1]).resolve(), sys.argv[2:] == ["--prepare"])
