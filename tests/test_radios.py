"""Radios…: inputs offered, exact-name device choice, the saved list, the dashboard routes."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from station import radios
from station.server import serve
from tests.test_station import station  # noqa: F401 — the fixture

APIS = [{"name": "MME"}, {"name": "Windows DirectSound"}, {"name": "Windows WASAPI"}, {"name": "Windows WDM-KS"}]
DEVS = [  # a laptop station with two Digirig Lites, one renamed for the net (2026-11-05)
    {"name": "Microsoft Sound Mapper - Input", "max_input_channels": 2, "hostapi": 0},
    {"name": "Digirig Lite NET-REC (USB Audio", "max_input_channels": 1, "hostapi": 0},
    {"name": "Digirig Lite (USB Audio Device)", "max_input_channels": 1, "hostapi": 0},
    {"name": "Speakers (Realtek)", "max_input_channels": 0, "hostapi": 0},
    {"name": "Digirig Lite NET-REC (USB Audio Device)", "max_input_channels": 1, "hostapi": 2},
    {"name": "Digirig Lite (USB Audio Device)", "max_input_channels": 1, "hostapi": 2},
    {"name": "Microphone Array (Intel Smart Sound)", "max_input_channels": 2, "hostapi": 2},
    {"name": "Input ()", "max_input_channels": 2, "hostapi": 3},
]


def test_inputs_one_per_device():
    assert radios.inputs(DEVS, APIS) == ["Digirig Lite", "Digirig Lite NET-REC", "Microphone Array"]


def test_exact_name_wins_so_the_winlink_adapter_is_never_opened_by_mistake():
    assert radios.pick_index("Digirig Lite", DEVS) == 2
    assert radios.pick_index("Digirig Lite NET-REC", DEVS) == 1
    assert radios.pick_index("NET-REC", DEVS) == 1                         # old partial names still work
    assert radios.pick_index("IC-705", DEVS) is None
    names = ["Digirig Lite NET-REC (USB Audio Device)", "Digirig Lite (USB Audio Device)"]
    assert radios.best_endpoint("Digirig Lite", names) == names[1]
    assert radios.best_endpoint("net-rec", names) == names[0]


def test_clean_checks_and_fills_ids():
    out = radios.clean([{"name": "Net radio", "device": "Digirig Lite NET-REC", "gate": "voice", "freq_mhz": "146.94"},
                        {"name": "Net radio", "device": "IC-705", "gate": "voice", "mode": "lsb"}])
    assert [r["id"] for r in out] == ["net-radio", "net-radio-2"] and out[0]["freq_mhz"] == 146.94
    assert out[1]["mode"] == "LSB" and out[1]["freq_mhz"] is None
    for bad, msg in (([{"name": "", "device": "x"}], "name"), ([{"name": "A"}], "sound input"),
                     ([{"name": "A", "device": "x"}, {"name": "B", "device": "X"}], "another radio"),
                     ([{"name": "A", "device": "x", "freq_mhz": "abc"}], "MHz")):
        with pytest.raises(ValueError, match=msg):
            radios.clean(bad)


def test_load_keeps_settings_the_dashboard_does_not_edit(tmp_path):
    base = [{"id": "ftm", "name": "FTM", "device": "NET-REC", "gate": "carrier", "meter": {"low_dbfs": -50}}]
    assert radios.load(tmp_path / "radios.json", base) == base
    radios.save(tmp_path / "radios.json", [{"id": "ftm", "name": "Mobile", "device": "Digirig Lite NET-REC",
                                            "gate": "voice", "mode": "FM", "freq_mhz": None}])
    got = radios.load(tmp_path / "radios.json", base)
    assert got == [{"meter": {"low_dbfs": -50}, "id": "ftm", "name": "Mobile", "device": "Digirig Lite NET-REC",
                    "gate": "voice", "mode": "FM"}]


def test_radio_list_routes(station):  # noqa: F811
    station.no_restart = True
    srv = serve(station, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    post = lambda body: urllib.request.urlopen(urllib.request.Request(
        base + "/api/radio-list", json.dumps(body).encode(), {"Content-Type": "application/json"}))
    try:
        d = json.loads(urllib.request.urlopen(base + "/api/radio-list").read())
        assert d["radios"][0]["id"] == "ftm" and d["from"] == "station.yaml" and d["nets"]["ftm"] == ["Test net"]
        out = json.loads(post({"radios": [{"name": "Other", "device": "IC-705"}]}).read())   # ftm removed:
        assert out["ok"] and station.cfg["schedule"][0].get("radio") is None           # its net stays, no radio
        assert station.nets.statuses()[station.cfg["schedule"][0]["id"]]["kind"] == "none"
        station.nets.update(station.cfg["schedule"][0]["id"], station.cfg["schedule"][0] | {"radio": None})
        out = json.loads(post({"radios": [{"id": "ftm", "name": "Mobile", "device": "Digirig Lite NET-REC",
                                           "gate": "voice"}, {"name": "HF", "device": "IC-705", "gate": "voice",
                                                              "mode": "LSB"}]}).read())
        assert out["ok"] and [r["id"] for r in out["radios"]] == ["ftm", "hf"]
        assert (station.data / "radios.json").exists()
        assert json.loads(urllib.request.urlopen(base + "/api/radio-list").read())["from"] == "dashboard"
        # 2026-12-07: a Save with nothing changed restarted a station mid VARA file: now it does not restart
        same = json.loads(post({"radios": out["radios"]}).read())
        assert same["ok"] and same["unchanged"] and same["restarting"] is False
    finally:
        srv.shutdown()


def test_a_restart_waits_while_a_net_a_signal_or_a_vara_link_would_be_cut(station):  # noqa: F811
    """2026-12-07: saving the radios restarted a station in the middle of its Einstein's map file going out."""
    station.schedule_now = lambda: {"current": {"name": "Test net"}}
    assert station.restart_busy() == "a net is on the air"
    states = {k: r.get("state") for k, r in station.radios.items()}
    for r in station.radios.values():                    # owner 2026-12-17: "the Sidekick radios are stopped": a net
        r["state"] = "paused"                            # nobody here is recording does not hold a restart
    assert station.restart_busy() is None
    for k, r in station.radios.items():
        r["state"] = states[k]
    station.schedule_now = lambda: {"current": None}
    assert station.restart_busy() is None
    rid = next(iter(station.radios))
    station.radios[rid]["carrier"] = True
    assert "is receiving" in station.restart_busy()
    station.radios[rid]["carrier"] = False

    class V:
        def state(self):
            return {"session": "connected", "sending": None, "receiving": {"name": "map.geojson"}}

    class M:
        vara = V()
    station.vara.modems["d1"] = M()
    assert station.restart_busy() == "a VARA link is up"
    del station.vara.modems["d1"]
    assert station.restart_busy() is None


def test_keep_awake_is_a_dashboard_setting(station):  # noqa: F811
    assert station.operator()["keep_awake"] == "traffic"                       # the default since 2026-11-05
    assert station.set_operator({"callsign": "W9XYZ", "keep_awake": "listening"})["keep_awake"] == "listening"
    assert station.awake_mode == "listening"
    with pytest.raises(ValueError, match="keep awake"):
        station.set_operator({"callsign": "W9XYZ", "keep_awake": "sometimes"})


def test_how_long_history_is_kept_is_a_dashboard_setting(station):  # noqa: F811
    assert station.operator()["keep_weeks"] == 6                              # owner 2026-11-12: 6 weeks by default
    calls = []
    station.sweeper = type("S", (), {"soon": lambda self: calls.append(1)})()
    assert station.set_operator({"callsign": "W9XYZ", "keep_weeks": "10"})["keep_weeks"] == 10
    assert calls == []                                                       # longer: nothing to delete now
    assert station.set_operator({"callsign": "W9XYZ", "keep_weeks": 4})["keep_weeks"] == 4
    assert calls == [1]                                                      # shorter: sweep soon
    for bad in (0, 500, "long"):
        with pytest.raises(ValueError, match="keep history"):
            station.set_operator({"callsign": "W9XYZ", "keep_weeks": bad})


def test_a_driver_update_that_renamed_the_input_is_explained():
    from station.radios import why_missing
    eps = [{"name": "Digirig Lite NET-REC", "port": "USB\\A", "present": False},
           {"name": "Microphone", "port": "USB\\A", "present": True},
           {"name": "Digirig Lite", "port": "USB\\B", "present": False}]
    msg = why_missing("Digirig Lite NET-REC", eps)
    assert "Rename that input to 'Digirig Lite NET-REC'" in msg and "'Microphone'" in msg
    assert why_missing("Digirig Lite", eps) == "the input 'Digirig Lite' is not plugged in"
    assert why_missing("Nothing", eps) == ""


def test_an_input_that_is_back_is_not_reported_missing():
    from station.radios import why_missing
    eps = [{"name": "Digirig Lite NET-REC", "port": "USB\\A", "present": False},
           {"name": "Digirig Lite NET-REC", "port": "USB\\A", "present": True}]
    assert why_missing("Digirig Lite NET-REC", eps) == ""


def test_fresh_inputs_reads_a_new_list_in_a_child_process():
    from station.radios import fresh_inputs
    assert isinstance(fresh_inputs(), list)                 # [] on a machine with no audio inputs, never None


def test_a_virtual_com_port_only_in_the_registry_is_offered(monkeypatch):
    """Icom Remote Utility's CI-V port is in Windows' SERIALCOMM list but not a Plug and Play device."""
    from station import radios as rmod
    monkeypatch.setattr(rmod, "_registry_ports", lambda: [("COM11", "RSBA1VCP0"), ("COM4", "USBSER000")])
    ports = rmod.serial_ports()
    assert [p["port"] for p in ports if p["port"] in ("COM4", "COM11")] == ["COM4", "COM11"]
    assert any(p["port"] == "COM11" and "Virtual" in p["desc"] for p in ports)


def test_fresh_outputs_reads_a_new_list_in_a_child_process():
    from station.ptt import fresh_outputs
    assert isinstance(fresh_outputs(), list)                # [] on a machine with no audio outputs, never None


def test_the_radio_type_is_chosen_on_the_dashboard_and_station_yamls_stays_until_then(tmp_path):
    out = radios.clean([{"name": "D74", "device": "USB Audio", "gate": "voice", "model": "dstar", "mode": "d-star"},
                        {"name": "HT", "device": "Digirig", "gate": "voice"}])
    assert out[0]["model"] == "dstar" and out[0]["mode"] == "D-STAR" and "model" not in out[1]
    with pytest.raises(ValueError, match="radio type"):
        radios.clean([{"name": "A", "device": "x", "model": "walkie"}])
    base = [{"id": "ic", "name": "IC", "device": "IC-705", "gate": "voice", "model": "hf"}]
    radios.save(tmp_path / "radios.json", [{"id": "ic", "name": "IC", "device": "IC-705", "gate": "voice", "mode": "FM"}])
    assert radios.load(tmp_path / "radios.json", base)[0]["model"] == "hf"
    radios.save(tmp_path / "radios.json", [{"id": "ic", "name": "IC", "device": "IC-705", "gate": "voice",
                                            "mode": "FM", "model": "ic705"}])
    assert radios.load(tmp_path / "radios.json", base)[0]["model"] == "ic705"
