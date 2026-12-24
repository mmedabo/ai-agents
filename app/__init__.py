"""Settings come from the environment, or from a file .env beside this folder (NAME=value on each line)."""
import os
from pathlib import Path

_file = Path(__file__).parent.parent / ".env"
if _file.exists():
    for _line in _file.read_text("utf-8").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _name, _value = _line.split("=", 1)
            os.environ.setdefault(_name.strip(), _value.strip().strip("\"'"))
