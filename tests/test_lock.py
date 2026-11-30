"""requirements.txt is the lock compiled from requirements.in, and
requirements-dev.txt the one compiled from requirements-dev.in: every pin in
the .in file appears in its lock at the same version, and every line of a
lock carries a hash — the image and CI install them with --require-hashes."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PIN = re.compile(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s\;]+)")


def _pins(path: Path) -> dict[str, str]:
    pins = {}
    for line in path.read_text().splitlines():
        m = PIN.match(line.strip())
        if m:
            pins[m.group(1).lower().replace("_", "-")] = m.group(2)
    return pins


LOCKS = pytest.mark.parametrize("stem", ["requirements", "requirements-dev"])


@LOCKS
def test_the_lock_is_compiled_from_requirements_in(stem):
    wanted = _pins(ROOT / f"{stem}.in")
    locked = _pins(ROOT / f"{stem}.txt")
    assert wanted, f"{stem}.in has no pins"
    for name, version in wanted.items():
        assert locked.get(name) == version, f"{name}=={version} from {stem}.in is not in the lock"


@LOCKS
def test_every_locked_package_has_a_hash(stem):
    text = (ROOT / f"{stem}.txt").read_text()
    for name in _pins(ROOT / f"{stem}.txt"):
        block = text[_pin_line(text, name).start() :]
        assert "--hash=sha256:" in block.split("\n\n")[0], f"{name} has no hash"


def _pin_line(text: str, name: str) -> re.Match:
    """Where `name` is pinned in a lock: any case, `-`, `_` or `.` between its
    parts, and extras such as `cachecontrol[filecache]==` that pip-compile
    writes when a package needs one of them."""
    parts = "[-_.]".join(re.escape(part) for part in name.split("-"))
    m = re.search(rf"^{parts}(?:\[[^\]]*\])?==", text, re.IGNORECASE | re.MULTILINE)
    assert m, f"{name} is not pinned in the lock"
    return m


def test_a_pin_with_extras_is_found():
    lock = "boolean-py==5.0 \\\n    --hash=sha256:aa\ncachecontrol[filecache]==0.15.0 \\\n    --hash=sha256:bb\n"
    assert lock[_pin_line(lock, "cachecontrol").start() :].startswith("cachecontrol[filecache]==")
    assert _pin_line(lock, "boolean-py").start() == 0
