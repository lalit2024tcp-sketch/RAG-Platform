import sys
from pathlib import Path


def test_project_python_minor_pin_matches_running_interpreter() -> None:
    project_root = Path(__file__).resolve().parents[2]
    python_pin = (project_root / ".python-version").read_text(encoding="utf-8").strip()

    assert python_pin == "3.12"
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == python_pin
