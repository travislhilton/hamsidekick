# HAM Sidekick Station and the amateur radio rules (47 CFR Part 97)

This page says, rule by rule, how the station keeps its transmissions inside the FCC's amateur rules, where that is
done in the code, which test proves it, what is left to you as the licensee, and what nobody has ruled on yet.

It is the authors' reading of the rules as published in the eCFR (text read 2026-11-30). It is not legal advice and
it is not an FCC ruling. **You, the station licensee, are responsible for everything your station transmits**
(97.103(a)); this page is here so you can check the reasoning yourself.

Outside the United States other rules apply; this page covers only Part 97.

## 1. What transmits, and under which kind of control

Part 97 knows three kinds of control (97.3(a)(6), (31), (39); 97.109). The station uses each one only where the rules
allow it, and decides by one question: **is the control operator at a dashboard right now?** "At a dashboard" means
keyboard, mouse or touch on the station's page within the last 3 minutes.

**An attended test** is the one exception, for a control operator who is at the station but not at its screen (in
the room, listening to the frequency on a radio, able to reach the PC and stop it): for a time they set, at most 60
minutes, the station counts them as present without keyboard or mouse. It can be started only on the station PC
itself (`POST /api/agent/attend {"minutes": n}` from that PC; the station refuses the request from any other
address), it ends by itself, every dashboard shows it in a bar with **End now**, and each start is written to the
log. It is local control (97.109(b)): the operator is at the control point the whole time. It is not a way to run
the station with nobody there, and the responsibility for being there is the operator's
(`sender.attend`, `tests/test_contend.py`).

| What goes on the air | You at this station's dashboard | You at another of your stations ("Control from here") | Nobody at a dashboard |
|---|---|---|---|
| **Voice**: Einstein's spoken check-ins and answers, the read-out, transmit tests | Local control (97.109(b)). Sent after a 3 s countdown you can stop | Remote control (97.109(c), 97.213) | **Never transmitted.** Draft only |
| **Radio chat and files at your call** (W9XYZ-7) | Local control | Remote control | Not by you. With *While I am away, Einstein also answers…* ticked, the assistant answers this call under automatic control, where §3 allows; otherwise the call is not answered |
| **VARA at the assistant's own call** (W9XYZ-14) | Automatic control (97.109(d), 97.221), or local with you watching | same | Automatic control, only where §3 allows |
| **Keep-alive announcements** on a VARA channel, and the answers to **Who's here?** | Local control | Remote control | Only the assistant's, only where 97.221(b) allows (§3) |
| **Winlink Express** using the same VARA modem | Winlink Express is its own program; the station only gets out of its way | | |
| **ARDOP chat and files** ([ARDOP.md](ARDOP.md)): the same rows as VARA, on the station's own copy of the ARDOP TNC | as VARA | as VARA | as VARA |
| **A gateway-frequency modem** (Modem setup; a frequency shared with a gateway) | Einstein's call only, under automatic control as in the last column; the operator's call is never on this modem | same | Einstein's call only, where §3 allows it: answers calls; announces its call each keep-alive period and answers "Who's here?", only after 15 s with nothing heard or sent on the modem; starts no call |
| **ARDOP FM level test** (test tones and reports with one named station, about 25 s) | Local control, only when you press **Level test** and confirm | Remote control | **Never** |
| **Relaying for other stations** (an ARDOP FM digipeater), only when you tick it | Local control: on only while this modem may answer calls for you | Remote control | **Never.** `DIGIPEATER NONE` goes with every `LISTEN FALSE` |
| **The route of a call** (direct, or through digipeaters; `station/routes.py`) | Chosen by the station or fixed by you; it changes only which path a call you caused takes. A call that is not answered is tried once more by another route the station has evidence for, then the usual tries | same | Einstein never opens a link, so it never chooses a route: its answers go on the link the other station opened |

Voice is never automatic: 97.109(d) allows automatic control only for stations "specifically designated elsewhere in
this part", and an ordinary voice contact is not one of them. The station cannot be configured around this.

Three switches sit above everything else, for every kind of control:

* **Transmit** on each radio's card (off by default). Off = that radio cannot be keyed by anything.
* **⏹ Stop** on each radio's card. A stopped radio does not transmit, does not answer on VARA, lets go of its VARA
  modem, and is not woken by a scheduled net. Only your own ▶ Start undoes it, also after a restart.
* **Esc, Stop sends, or any click on the page** while something is being sent drops it at once.

Code: `station/ptt.py` (`Transmitter.allowed`), `station/sender.py` (`present`, `can_send`), `station/varalink.py`
(`operator_ok`, `base_ok`, `tx_allowed`), `station/einstein.py` (`auto_ok`). Tests: `tests/test_varalink.py`,
`tests/test_einstein.py::test_with_the_operator_away_only_einsteins_call_answers`,
`tests/test_alerts.py::test_a_stopped_radio_is_not_woken_by_its_net_and_stays_stopped_over_a_restart`.

## 2. Rule by rule

| Rule | What it requires | What the station does | Where |
|---|---|---|---|
| **97.103(a), (b)** licensee responsibility; designating the control operator | The licensee answers for the station and names its control operator | The assistant names the licensee and control operator in its first message on every link. Nothing is hidden from you: every word sent and received is on the dashboard and in the logs (below) | `einstein.disclosure` |
| **97.103(c)** station records available for inspection | | Every voice sending: `data/agent_sends.jsonl`. Every VARA link, message, file, announcement and identification: `data/vara/YYYY-MM.jsonl`. Every assistant link: `data/einstein/` | `sender.py`, `vara._log`, `einstein._log` |
| **97.105(a)** the control operator ensures immediate proper operation | | Voice and your own radio chat go out only while you are at a dashboard, and stop the moment you say so. For automatic operation see 97.109(d) | §1 |
| **97.105(b), 97.301–97.307** license-class privileges | Transmit only where your class allows that emission | Your class is a setting; with it unset nothing transmits. Each sending is checked against the built-in band plan (phone for voice, data for VARA) at the radio's frequency; an unknown frequency refuses rather than passes. Voice is checked in `sender.can_send` itself, the one door a draft, a prepared part and a reply all pass (since 2026-12-23; before, a part prepared ahead was not checked there). The transmit test, into a dummy load, is not band-checked | `bandplan.py`, `sender.can_send`, `varalink.base_ok`; `tests/test_send.py` |
| **97.109(b), (c)** local and remote control: control operator at the control point | | §1. Three minutes without keyboard or mouse = not at the control point. Only a key, the mouse or a touch counts: a page that loads or reloads by itself does not. A radio chat link that is up when that happens (or when the Transmit switch goes off, or the radio is stopped) is dropped 20 seconds later, so the modem does not go on answering with nobody there | `sender.PRESENCE_S`, `varalink.LEFT_GRACE_S`; `tests/test_comms_audit.py` |
| **97.109(d)** automatic control only where designated; must cease when a Regional Director says so | | Automatic control is used only for RTTY/data under 97.221 (§3). To cease: ⏹ Stop on the radio, or switch the assistant off; both hold over a restart. **You must be reachable for such a notice** (your duty) | `einstein.auto_control`, `core.set_stopped` |
| **97.111(b)(2)** brief one-way transmissions to establish two-way communication | | A channel announcement is one VARA CQ frame (ARDOP: one ID frame) carrying a call. Keep-alives are at least 5 minutes apart (10 by default on FM, 15 on HF). An announcement goes out once by each announce route the operator enabled (direct, and at most three through digipeaters; a relayed one every keep-alive or every other), one frame after another, each only into a clear frequency. On ARDOP FM a relayed route is instead one short check-in link per keep-alive to each station the operator named on it (at most four): the two stations' calls and `HERE` lines and nothing else, one call with no retry, only with the operator present. Besides them: joining or **Who's here?** sends one frame, or two a few seconds apart; a station answers such a question with one frame, at most once per asking station in 2 minutes, and not at all when it announced after the question anyway (docs/VARA.md). Their purpose is to let stations find and link to each other. On a link (never alone) each station also says once, with its first ID, which call signs it hears (`HERE`, docs/VARA.md): call signs only, never a place | `varachan.MIN_EVERY`, `varachan.ANSWER_AGAIN_S`; `tests/test_varachan.py` (who's here tests) |
| **97.113(a)(2), (3)** no communications for hire or with a pecuniary interest | | The assistant's replies and every voice draft are checked in code for buying, selling, payment and employer business, and are not sent if they fail. The model cannot override the check | `agent.fcc_check`, `einstein.text_problems` |
| **97.113(a)(4)** no music, no messages encoded to obscure meaning, no obscene or indecent language, no false or deceptive messages or identification | | Same code check: indecent words, cipher-like groups, song lyrics. The assistant never claims to be a person and says it is an automated AI assistant in its first message. The station never sends VARA's `ENCRYPT` command (`_cmd` refuses it; every test run asserts none was sent). Files are plain text, CSV, HTML, XML or GeoJSON (a map Einstein makes, or marks the operator drew and sent on purpose, [MAPS.md](MAPS.md)) with a SHA-256 in the clear. VARA's own compression is a published part of the modem, not a cipher. The owner-key proof (97.113 allows authentication) is an HMAC sent in the clear that hides nothing of any message | `agent.fcc_check`, `vara._cmd`, `docs/VARA.md` |
| **97.113(a)(5)** not regularly a substitute for other radio services | | Not something software can decide. **Your judgment** | |
| **97.113(b)** no broadcasting | | The assistant only answers the station linked to it. It never opens a link and never sends bulletins | `einstein.py` (no `connect`) |
| **97.113(c), (d)** no retransmitting other stations' signals | | Nothing received by radio is retransmitted. Weather and space-weather reports are written from US Government data (NWS, NOAA SWPC), which 97.113(c) permits occasionally | `wx.py`, `hfprop.py` |
| **97.115** third-party communications | A message sent on behalf of someone who is not the control operator | The assistant relays nothing: it cannot e-mail, text, phone or post, and a reply that reads like a relayed message is not sent. The one message it takes is a note for you, the licensee, from the licensed amateur on the link; neither of you is a third party. It answers only licensed amateurs: US calls are looked up in the FCC database on the station, others need a valid country prefix | `einstein._licensed`, `_THIRD` |
| **97.117** international communications limited to amateur purposes and personal remarks | | When the calling station is licensed outside the US the model is told to keep to amateur radio, technical matters and personal remarks, and to take no message for or from anyone else | `einstein._think`; `test_a_station_licensed_abroad_…` |
| **97.119(a)** the call at the end of each communication and at least every 10 minutes during it | | See §4 | |
| **97.119(b)** how the call is sent | By voice in English; by a data emission when the communication is data | Voice: the spoken call (phonetics allowed), never an SSID. VARA: as text in the data stream | `agent.fcc_check`, `vara.send_id` |
| **97.213** telecommand (remote control) of a station | | See §5 | |
| **97.219** message forwarding systems | | The station is not one: it stores nothing for other stations and forwards nothing | |
| **97.221** automatically controlled digital stations | | See §3 | |
| **97.303(h)** 60 m | | The assistant never runs unattended on 60 m | `einstein.auto_control` |
| **97.307(f), 97.309** bandwidth and digital codes | | See §7, "VARA itself" | |

## 3. Automatic control: where the assistant may run with nobody at a dashboard (97.221)

97.221 is the rule that lets a data station transmit with no control operator at the control point. The station
applies it exactly:

| Where the radio is | 97.221 | Answers a station that links to it | Announces itself |
|---|---|---|---|
| 6 m and shorter (50 MHz and up), where your class has data privileges | (b) | yes | yes |
| An HF segment listed in 97.221(b): 28.120–28.189, 24.925–24.930, 21.090–21.100, 18.105–18.110, 14.0950–14.0995, 14.1005–14.112, 10.140–10.150, 7.100–7.105, 3.585–3.600 MHz | (b) | yes | yes |
| Any other HF data frequency, with VARA HF set to 500 Hz | (c) | yes: it is answering a station that called it, in no more than 500 Hz | **no** |
| Any other HF data frequency, wider than 500 Hz | (c)(2) | **no** | **no** |
| 60 m | 97.303(h) | **no** | **no** |

Two things follow from 97.221(c)(1), "responding to interrogation by a station under local or remote control":

* The assistant **never opens a link**. Everything it sends goes on the link the other station opened. An answer
  that is not ready when that link closes waits up to 6 hours for that station's next link.
* Two assistants cannot converse: neither one ever calls.

When the internet (the model) cannot be reached, the assistant's call is taken off the modem, so nobody is answered
by a program that cannot answer.

Limits that keep an unattended station from occupying a frequency: 20 questions an hour and 8 files an hour from one
station, 300 questions a day, 64 KB a file, a link let go after 2 minutes with nothing said.

Code: `einstein.auto_control`, `bandplan.AUTO_DATA`. Test: `tests/test_einstein.py::test_automatic_control_follows_97_221`
(every row of the table above, for each license class).

### Answering your own call while you are away

With *While I am away, Einstein also answers calls to W9XYZ-7* ticked (it is off unless you tick it), a station that links to
**your** call while nobody is at a dashboard is answered by the assistant instead of by silence.

* It is the same automatic control as above: same places, same limits, same rule (97.221). It is not offered where
  the table says "no".
* The call it answers at is your station's own call, so the identification is correct (97.119(a): "its assigned
  call sign"). An SSID such as -7 or -14 is not part of the assigned call; both belong to the same station.
* It is not deceptive (97.113(a)(4)): its first words on such a link are *"W9XYZ-7: the operator is away from this
  station. Einstein here, its automated AI assistant, answering for it; the station's licensee and control operator
  is W9XYZ."*
* Whether you are away is decided once, when the link comes up, and kept until it closes: a link never changes
  hands part-way.
* When you are back at a dashboard, your call is yours again; the assistant goes on answering at its own call.

Test: `tests/test_einstein.py::test_away_einstein_also_answers_the_operators_own_call_for_field_stations`.

## 4. Station identification (97.119)

**Voice.** Every spoken draft is checked for your call when one is due: at the end of an exchange (a check-in, a
reply, a sign-off) and whenever 10 minutes have passed since the last one. A draft without it is not sent. The call
is spoken in English or phonetics; an SSID is never spoken. (`agent.fcc_check`, `ID_EVERY_MIN`.)

**VARA.** On every link, both ways:

1. **At the start**: the first line each station sends is `HSK1 <its call>` in plain ASCII.
2. **At the end**: neither station can know which message will be the last one, so the station's call follows
   *whatever it sends*: after each message, file or receipt goes into the modem, the line `ID <call>` goes in behind
   it. The link is not closed while that line is still waiting to be sent. So the last thing this station
   transmits on any link is its call.
3. **Every 10 minutes**: on a link that stays open, the call is sent again 9 minutes after the last time, whether or
   not anything else was said.
4. The assistant's own text also carries its call: in its first message, and again every 10 minutes.

The call is the one the link is at: yours, or the assistant's. To a plain VARA terminal (a program that is not HAM
Sidekick) the same thing is sent as the text line `de <call>`. A station running a HAM Sidekick older than this
change does not understand the `ID` line, so it is not sent one: such a link is identified at the start only, until
that station is updated.

With its call each station also sends its signal report for the other (`RPT`: S/N and speeds as VARA measured
them on this link). It is a short protocol line inside a link that is already up, like a file receipt.

Announcements identify themselves: a CQ frame is a call and nothing else. On VARA HF the station also switches on
VARA's own CW identification.

Two limits to know:

* Identification cannot be put inside a file while it is being sent. A file is preceded by the call (the handshake or
  the last `ID` line) and followed by it, and a file that has not finished within 10 minutes is abandoned by the
  station's watchdog, so the gap stays within the rule.
* If you are no longer allowed to transmit (you left, or switched Transmit off), nothing more is sent, the call
  included. Stopping transmitting always wins.

Code: `station/vara.py` (`send_id`, `id_due`, `ID_EVERY_S`), `station/varachan.py` (`_ident`). Tests:
`tests/test_vara.py::test_the_call_follows_whatever_is_sent_and_repeats_on_an_open_link`,
`::test_a_plain_terminal_reads_the_call_as_text`,
`tests/test_varachan.py::test_the_call_goes_out_after_what_the_channel_sends`.

## 5. Remote control: you at another of your stations (97.213)

*My stations → Control from here* makes you, at one dashboard, the control operator of another of your stations.

| 97.213 | Requirement | How it is met |
|---|---|---|
| (a) | A control link sufficient for the control operator's duties; a link over another telecommunication service counts as wireline | The link is your own network (LAN or VPN). Over it you see that station's transmit state, its VARA link and its heard text, and you have its Stop |
| (b) | Transmission limited to 3 minutes if the control link fails | That station counts you as present only while your dashboard's heartbeat reaches it. Three minutes without one and it stops voice sending and your radio chat by itself |
| (c) | The station protected against unauthorized transmissions | The dashboard port is opened by the installer only to the PC's own subnet and the VPN range, never to the internet. **The network is the lock: see "Your part" below** |
| (d) | A copy of the station license, and a label with the name, address and telephone number of the licensee and a control operator, posted at the station | **Your part.** Software cannot do this |

For voice you must also be able to monitor the frequency. The station shows you the text it hears; it does not carry
that station's audio to you. Arrange to hear it (a receiver where you are, or a control operator at that station)
before you use remote voice.

## 6. Your part as licensee

Software can refuse to transmit; it cannot take your responsibilities. These stay with you:

1. **Set your license class and call correctly.** Every privilege check depends on them.
2. **Know that you answer for what the assistant sends** (97.103(a)). Read its conversations (the VARA panel, or
   `data/einstein/`). If it says something it should not, switch it off and tell us.
3. **Be reachable, and be able to stop it.** Automatic control must cease on notice from the FCC (97.109(d)). ⏹ Stop
   on the radio's card does it, from any of your dashboards.
4. **Keep the dashboard off networks you do not control.** Anyone who can open the dashboard can transmit with your
   call (97.213(c)). On a shared network (an emergency operations center, a shelter, a club) put the station PC
   behind your own router or on a VPN, or keep the Transmit switches off when you step away.
5. **Remote control: post the license copy and the contact label at the station** (97.213(d)), and arrange to hear
   the frequency for voice.
6. **Listen first and choose frequencies with care.** The station holds a transmission while it hears a signal on
   the radio, and VARA waits for a clear channel. After the frequency clears, a radio chat modem waits a short
   random time before it sends, so that stations which all waited do not key up together (`station/contend.py`,
   `tests/test_contend.py`; this changes when the station transmits, never what). But the choice of frequency and following the local band plan are
   yours (97.101).
7. **Emergencies come first** (97.101(c)). The assistant keeps silent on voice during emergency or priority traffic
   unless net control calls it, tells anyone in danger to call 911 or a local emergency net, and alerts you.

## 7. What is not settled

Said plainly, so you can decide with your eyes open:

* **AI-written transmissions.** Part 97 does not mention them, and we found no FCC statement or ARRL guidance about
  an AI assistant composing what an amateur station sends. The rules that exist are met as described above: a
  licensed control operator is responsible, automatic control is used only where 97.221 allows it, the station says
  what it is, and the content rules are enforced by code and not left to the model. If the FCC speaks to this, this
  page and the code will follow.
* **VARA itself.** On HF, 97.307(f)(3) allows only the digital codes of 97.309(a), with any technique "whose
  technical characteristics have been documented publicly" (97.309(a)(4)) and a bandwidth of no more than 2.8 kHz.
  VARA is a proprietary modem whose author publishes a specification; it is in wide daily use, including by Winlink.
  Whether a given VARA mode meets 97.309(a)(4) is a question about the modem and applies to every VARA user alike;
  the station sets VARA HF no wider than VARA offers (2750 Hz at most). Above 50 MHz, 97.307(f)(5)–(6) and 97.309(b)
  also allow unspecified codes, which may not be used to obscure meaning and not with a country that has no
  agreement with the US permitting them.
* **ARDOP.** ARDOP is a published protocol (its specification is public, which is what 97.309(a)(4) asks for on
  HF); the Burst Mode and ARDOP FM modes of the current ARDOP_Win are its maintainers' newer work, in daily use by
  Winlink. The station sets ARDOP no wider than 2400 Hz on HF, and you can choose 500 Hz there (Modem setup), which
  is what 97.221(c) asks of an automatically controlled station outside the 97.221(b) segments. The TNC adds its own
  ID frame and a Morse ID (`CWID TRUE`) to what the station sends as text (§4). No grid square is given to the TNC,
  so its ID frames carry none. Two modems on one radio (VARA and ARDOP listening together) never transmit at once:
  the second waits for the first (`varalink.Modem.air_taken`,
  `tests/test_varalink.py::test_one_radio_one_transmission_the_other_modem_waits`).
* **How VARA identifies on its own.** We could not find a published statement of which of VARA's own frames carry
  the call sign. That is why §4 does not depend on it: the station sends its call as text.
* **Announcements under automatic control.** We read an occasional CQ frame from a 97.221(b) station as a data
  transmission that 97.221(b) permits and 97.111(b)(2) describes. It is the same practice as packet and APRS
  stations. There is no separate switch yet to keep the assistant answering while never announcing; ask for one if you want it.
* **Not everything has been tried on the air.** The unit tests cover every rule above. Section 8 says what has been
  seen working between real stations.

## 8. How this is checked

* **In code, before sending.** A reply or draft that fails a check is kept and shown as "would not send", with the
  rule. The model is told the rules as well, but the code check is what decides.
* **By the test suite**, on every change: the tests named in each section above, and
  `tests/test_einstein.py::test_part_97_in_code`.
* **On the air.** Chat, files and cancelling between two stations on VARA FM: seen working (2026-11-20). The away
  greeting of §3 and the identification line of §4, both ways, on a real VARA FM link: seen working (2026-11-30).
  HF: not yet seen on the air.

## 9. The rule text

Read the rules themselves at <https://www.ecfr.gov/current/title-47/chapter-I/subchapter-D/part-97>. Sections this
page relies on: 97.3(a) (definitions), 97.101, 97.103, 97.105, 97.109, 97.111, 97.113, 97.115, 97.117, 97.119,
97.213, 97.219, 97.221, 97.301–97.309.
