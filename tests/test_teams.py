import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "teams"))
import make_app


def test_manifest():
    m = make_app.manifest("hr.example.com", "Example Company")
    assert m["staticTabs"][0]["contentUrl"] == "https://hr.example.com/?teams=1" and m["validDomains"] == ["hr.example.com"]
    assert m["id"] == make_app.manifest("hr.example.com", "Other")["id"]
    with pytest.raises(SystemExit):
        make_app.manifest("https://hr.example.com/", "Example Company")
