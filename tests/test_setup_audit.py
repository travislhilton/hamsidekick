"""What the 2026-12-23 audit of setting the station up found, each kept from coming back."""
import re
from pathlib import Path

import pytest

from station import core

ROOT = Path(__file__).resolve().parents[1]


def test_a_settings_file_that_cannot_be_read_says_which_line(tmp_path):
    p = tmp_path / "station.yaml"
    p.write_text("callsign: W9XYZ\nradios:\n  - name: one\n   bad: [\n")
    with pytest.raises(core.ConfigError, match=r"look at line \d+"):
        core.load_config(p)
    p.write_text("- just\n- a list\n")
    with pytest.raises(core.ConfigError, match="callsign: W9XYZ"):
        core.load_config(p)
    p.write_text("callsign: W9XYZ\nradios: yes\n")
    with pytest.raises(core.ConfigError, match="'radios:' must be a list"):
        core.load_config(p)


def test_an_empty_list_and_a_lower_case_callsign_are_taken(tmp_path):
    p = tmp_path / "station.yaml"
    p.write_text("callsign: w9xyz \nradios:\nschedule:\n")
    c = core.load_config(p)
    assert (c["callsign"], c["radios"], c["schedule"]) == ("W9XYZ", [], [])
    assert core.load_config(tmp_path / "none.yaml")["radios"] == []


def test_no_message_sends_the_operator_to_a_settings_tab_that_is_not_there():
    page = (ROOT / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'data-stab="ai">Einstein &amp; AI<' in page and "Station agent</button>" not in page
    wrong = [f.name for f in sorted((ROOT / "station").glob("*.py")) + sorted((ROOT / "station" / "static").glob("*.html"))
             if re.search(r"Settings (→|->|>) (Station agent|Local names|Learned fixes|Full speed)", f.read_text(encoding="utf-8"))]
    assert not wrong, wrong


def test_the_installer_goes_on_without_the_callbook_download():
    ps = (ROOT / "install" / "windows" / "install.ps1").read_text(encoding="utf-8")
    assert "try { Run { & $vpy -m hamkit.fcc update } }" in ps and "does not look like a callsign" in ps
