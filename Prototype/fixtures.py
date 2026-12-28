"""Run from Prototype. Use the current bridge decoder with inert output sinks."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root.parent))
import Switch2Bridge as bridge

buttons = []
probe = SimpleNamespace(
    calibration=bridge.StickCalibration(), packet_count=0, dsu=None,
    mappings=SimpleNamespace(buttons={}, left_stick={}, right_stick={}),
    report_rate=SimpleNamespace(observe=lambda: None),
    _set_stick_key=lambda *_: None,
    _set_key=lambda label, key, down: buttons.append(label) if down else None,
)


def decode(body):
    buttons.clear()
    probe.input_sample = None
    bridge.ControllerBridge._on_data(probe, None, bytes(body))
    sample = probe.input_sample
    return dict(body=body, buttons=buttons.copy(), axes=list(sample[4:]) if sample else None)


neutral = [0, 0, 0, 0, 0, 0, 8, 128, 0, 8, 128]
cases = [neutral[:i] for i in range(12)]
for bit in range(24):
    data = neutral.copy()
    data[2 + bit // 8] = 1 << (bit % 8)
    cases.append(data)
cases.extend([[255] * 11, [0] * 11, list(range(19)), [0, 0, 2, 0, 16, 0, 12, 128, 0, 8, 64]])
(root / "Tests/ReportKitTests/reports.json").write_text(
    "[\n" + ",\n".join("  " + json.dumps(decode(body)) for body in cases) + "\n]\n"
)
