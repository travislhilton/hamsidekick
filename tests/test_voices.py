"""station/voices.py: who said what — the voices of one net or conversation and the call each voice gave."""
import copy

import numpy as np

from station import voices

RNG = np.random.default_rng(7)
BASE = {k: v / np.linalg.norm(v) for k, v in ((k, RNG.normal(size=256)) for k in "ABCD")}


def emb(who, noise=0.03):
    v = BASE[who] + RNG.normal(scale=noise, size=256)             # two of one voice: about 0.8 alike; of two: about 0
    return (v / np.linalg.norm(v)).astype(np.float32)


def item(i, who, dur=8.0, call=None, how=None, noise=0.03):
    return {"id": f"t{i}", "start": f"2026-11-30T08:{i:02d}:00", "dur": dur, "emb": emb(who, noise) if who else None,
            "call": call, "how": how}


def conversation():
    """Two people on a repeater: each says a call once, then they just talk (owner 2026-11-30)."""
    who = "ABABBAABABAB"
    its = [item(i, w) for i, w in enumerate(who)]
    its[1].update(call="K7ABC", how="strong")                     # "W9XYZ, this is K7ABC, go ahead"
    its[10].update(call="W9XYZ", how="weak")                      # "…thanks, W9XYZ."
    return who, its


def test_every_transmission_of_a_conversation_gets_its_speakers_call():
    who, its = conversation()
    out = voices.assign(its)
    assert len(out) == len(its)
    for w, it in zip(who, its):
        v = out[it["id"]]
        assert v["call"] == {"A": "W9XYZ", "B": "K7ABC"}[w]
        assert v["n"] == 6 and v["sim"] >= 0.6 and v["lead"] >= 0.2
    assert out["t0"]["v"] == 1 and out["t1"]["v"] == 2            # numbered by when each voice was first heard
    assert out["t3"]["from"] == "t1" and out["t3"]["at"] == its[1]["start"]      # where that voice said its call


def test_a_voice_that_never_said_a_call_is_a_lettered_voice_until_the_operator_names_it():
    who, its = conversation()
    its[10].update(call=None, how=None)
    out = voices.assign(its)
    assert out["t0"]["call"] is None and out["t0"]["label"] == "Voice A" and out["t1"]["call"] == "K7ABC"
    its[4 if who[4] == "A" else 5].update(call="N0CALL", how="operator")      # Who? on ONE of its transmissions
    named = voices.assign(its)
    assert all(named[it["id"]]["call"] == "N0CALL" for w, it in zip(who, its) if w == "A")
    assert all(named[it["id"]]["call"] == "K7ABC" for w, it in zip(who, its) if w == "B")


def test_a_short_or_unclear_transmission_is_left_without_a_voice():
    who, its = conversation()
    its.append(item(20, "C", dur=9.0))                            # a third voice heard once: one transmission is no voice
    its.append(item(21, None, dur=1.2))                           # too short for a voiceprint
    mix = BASE["A"] + BASE["B"]                                   # two people in one recording: neither's
    its.append({"id": "t22", "start": "2026-11-30T08:22:00", "dur": 7.0, "emb": (mix / np.linalg.norm(mix)).astype(np.float32),
                "call": None, "how": None})
    out = voices.assign(its)
    assert "t20" not in out and "t21" not in out and "t22" not in out
    assert len(out) == len(who)


def test_short_transmissions_join_a_voice_only_where_they_clearly_belong():
    who, its = conversation()
    its.append(item(30, "A", dur=2.5, noise=0.04))                # "Roger, back to you."
    its.append(item(31, "B", dur=2.2, noise=0.20))                # the same, in noise: not clearly anybody
    out = voices.assign(its)
    assert out["t30"]["call"] == "W9XYZ" and "t31" not in out


def test_two_stations_that_each_said_this_is_are_never_one_voice():
    v = emb("A")
    its = [{"id": f"t{i}", "start": f"2026-11-30T09:{i:02d}:00", "dur": 8.0, "emb": v, "call": None, "how": None} for i in range(6)]
    its[0].update(call="K7ABC", how="strong"); its[3].update(call="W9XYZ", how="strong")     # alike, but two calls
    out = voices.assign(its)
    assert out.get("t0", {}).get("v") != out.get("t3", {}).get("v") or "t0" not in out
    assert not any(o["call"] == "K7ABC" for i, o in out.items() if i == "t3")


def test_one_misheard_spelling_does_not_split_or_rename_a_voice():
    who, its = conversation()
    its[3].update(call="K7ABD", how="weak")                       # the same station, one character off
    its[5].update(call="K7ABC", how="weak")
    out = voices.assign(its)
    assert {out[it["id"]]["call"] for w, it in zip(who, its) if w == "B"} == {"K7ABC"}
    assert voices.near("KD7QZ", "KD7QQZ") and voices.near("KZ7QQQ", "KZ7QQP") and not voices.near("K7ABC", "W9XYZ")


def test_two_calls_said_about_as_often_name_nobody():
    who, its = conversation()
    its[1].update(call="K7ABC", how="weak"); its[3].update(call="N0CALL", how="weak")
    out = voices.assign(its)
    assert out["t1"]["call"] is None and out["t1"]["label"].startswith("Voice ")


def test_a_net_of_many_calls_is_held_to_the_stricter_gate():
    who, its = conversation()
    for i, c in enumerate(["K7NET", "N7YPX", "KD7QQZ", "KZ7QQQ", "WB6DQW", "KF7AQT"]):
        its.append({"id": f"c{i}", "start": f"2026-11-30T08:{30 + i}:00", "dur": 3.0, "emb": None, "call": c, "how": "weak"})
    o = RNG.normal(size=256); o -= (o @ BASE["A"]) * BASE["A"]; o /= np.linalg.norm(o)
    v = 0.655 * BASE["A"] + (1 - 0.655 ** 2) ** 0.5 * o           # about 0.63 like voice A: enough in a conversation, not in a net
    its.append({"id": "t40", "start": "2026-11-30T08:40:00", "dur": 4.0, "emb": v.astype(np.float32), "call": None, "how": None})
    plain = voices.assign([x for x in its if not x["id"].startswith("c")])
    assert 0.60 <= plain["t40"]["sim"] < 0.65 and "t40" not in voices.assign(its)


def test_the_voice_decides_between_two_calls_in_a_weak_statement_only():
    v = {"call": "W9XYZ", "v": 1}
    assert voices.prefer("K7ABC", "weak", ["K7ABC", "W9XYZ"], v)             # "K7ABC, W9XYZ": the voice is W9XYZ
    assert not voices.prefer("K7ABC", "strong", ["K7ABC", "W9XYZ"], v)       # "this is K7ABC" stands
    assert not voices.prefer("K7ABC", "operator", ["K7ABC", "W9XYZ"], v)
    assert not voices.prefer("K7ABC", "weak", ["K7ABC"], v)                  # the voice's call was not said here
    assert not voices.prefer("W9XY", "weak", ["W9XY", "W9XYZ"], v)           # the same call, misheard: nothing to decide
    tx = {"id": "1", "text": "K7ABC, W9XYZ.", "callsigns": ["K7ABC", "W9XYZ"], "speaker": "K7ABC", "speaker_how": "stated"}
    assert voices.who(tx, v) == {"call": "W9XYZ", "how": "voice"}
    assert voices.who(tx, None) == {"call": "K7ABC", "how": "stated"}
    assert voices.who(dict(tx, text="This is K7ABC, W9XYZ are you there?"), v) == {"call": "K7ABC", "how": "stated"}
    assert voices.who(dict(tx, speaker_set="N0CALL"), v) == {"call": "N0CALL", "how": "operator"}
    assert voices.who({"id": "2", "text": "Yeah, we fuse it.", "callsigns": []}, v) == {"call": "W9XYZ", "how": "voice"}
    assert voices.who({"id": "2", "text": "Yeah.", "callsigns": []}, {"call": None, "label": "Voice A"}) is None


def test_the_grouping_is_the_logs():
    t = lambda i, start, f=442.1, **k: {"id": str(i), "radio": "r", "status": "final", "start": start, "freq_mhz": f, **k}
    g = voices.groups([t(1, "2026-11-30T08:00:00"), t(2, "2026-11-30T08:10:00"), t(3, "2026-11-30T08:40:00"),
                       t(4, "2026-11-30T08:41:00", f=146.52), t(5, "2026-11-30T08:42:00", f=146.52, status="live"),
                       dict(t(6, "2026-11-30T08:43:00"), radio="other")], "r")
    assert [[x["id"] for x in s] for s in g] == [["1", "2"], ["3"], ["4"]]


class Ready:
    """Voiceprints that are already made (the station's worker makes them from the recordings)."""
    on = True
    on_ready = None

    def __init__(self, vecs):
        self.vecs = vecs

    def ready(self, tx):
        return self.vecs.get(tx["id"])

    def queue(self, tx):
        pass


def _station(tmp_path, mode="FM"):
    from station import engine
    from station.core import Station
    from tests.test_station import CFG
    cfg = copy.deepcopy(CFG); cfg["voice_hints"] = False
    st = Station(cfg, lambda: engine.FakeEngine(), data_dir=tmp_path)
    rid = cfg["radios"][0]["id"]
    who, its = conversation()
    words = {1: ("W9XYZ, this is K7ABC, go ahead.", ["W9XYZ", "K7ABC"], "K7ABC"), 10: ("Thanks, W9XYZ.", ["W9XYZ"], "W9XYZ")}
    for i, it in enumerate(its):
        text, calls, spk = words.get(i, ("Yeah, we fuse it. We have a machine for that.", [], None))
        st.tx.append({"id": it["id"], "radio": rid, "start": it["start"], "status": "final", "mode": mode, "freq_mhz": 442.1,
                      "duration_s": it["dur"], "text": text, "callsigns": calls, "speaker": spk,
                      "speaker_how": "stated" if spk else None})
    st.voice = Ready({it["id"]: it["emb"] for it in its})
    return st, rid, who, its


def test_the_station_tells_the_dashboard_each_transmissions_voice_and_speaker(tmp_path):
    from station.server import with_who
    st, rid, who, its = _station(tmp_path)
    q = st.bus.subscribe()
    out = st.voices_refresh(rid)
    assert len(out) == len(its)
    kind, ev = q.get(timeout=2)
    assert kind == "voices" and ev["radio"] == rid and len(ev["tx"]) == len(its)
    assert ev["tx"]["t3"] == {"voice": out["t3"], "who": {"call": "K7ABC", "how": "voice"}}
    assert ev["tx"]["t1"]["who"] == {"call": "K7ABC", "how": "stated"}                    # said in this one: not "by voice"
    pub = with_who("snapshot", st.snapshot(), st.voice_of)["tx"]
    assert {t["id"]: (t["who"] or {}).get("call") for t in pub} == {it["id"]: {"A": "W9XYZ", "B": "K7ABC"}[w] for w, it in zip(who, its)}
    assert all(t["voice"]["v"] in (1, 2) for t in pub)
    st.voices_refresh(rid)                                         # nothing changed: nothing is sent again
    assert q.empty()
    st.set_speaker("t0", "N0CALL")                                 # Who? on one transmission of the other voice
    while not q.empty():
        q.get()
    st.voices_refresh(rid)
    kind, ev = q.get(timeout=2)
    assert ev["tx"]["t2"]["who"] == {"call": "N0CALL", "how": "voice"} and "t3" not in ev["tx"]
    assert st.voice_of(st._find("t0"))["call"] == "N0CALL"


def test_the_log_file_and_the_forms_never_take_a_call_from_a_voice(tmp_path):
    from station import ics, speaker
    st, rid, who, its = _station(tmp_path)
    st.voices_refresh(rid)
    t3 = st._find("t3")
    assert "voice" not in t3 and "speaker_voice" not in t3 and speaker.best(t3) == (None, None)
    assert ics.view(t3)["speaker"] is None


def test_hf_sideband_gets_no_voices(tmp_path):
    st, rid, who, its = _station(tmp_path, mode="LSB")
    assert st.voices_refresh(rid) == {}
    st2, rid, who, its = _station(tmp_path / "b", mode=None)       # logged before a transmission kept its mode
    for t in st2.tx:
        t["freq_mhz"] = 7.262
    assert st2.voices_refresh(rid) == {}
    for t in st2.tx:
        t["freq_mhz"] = 449.1
    assert len(st2.voices_refresh(rid)) == len(its)


def test_the_page_shows_voices():
    from pathlib import Path
    page = (Path(__file__).parent.parent / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'es.addEventListener("voices"' in page and 'if("voice" in t)voSet(t.id,t.voice);' in page
    assert 'data-v="${vo.v}" style="--vc:${voColor(vo.v)}"' in page                   # one colour per voice
    assert 'class="spkr inf vun" data-who="${esc(t0.id)}"' in page                    # "Voice A": click = Who?
    assert "${castHtml(rid,s)}" in page and 'data-vf="${esc(key)}" data-v="${e.v}"' in page   # chips: only that voice
    assert 'rows.forEach(x=>x.classList.toggle("vhide",!!v&&x.dataset.v!==String(v)))' in page
    assert "by voice, not said in this transmission" in page and 'id="whoVo"' in page
