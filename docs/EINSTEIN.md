# Einstein on the air

Einstein is the station's AI assistant. Over a radio chat modem (VARA or ARDOP, HF or FM) it answers other amateurs
at **a call of its own**: your call with another SSID, e.g. `W9XYZ-14` beside your `W9XYZ-7`. Other stations running HAM Sidekick Station list it
under your call, with a 🤖. A plain VARA or ARDOP keyboard program can talk to it too.

## Switching it on

1. Settings → **Einstein & AI**: set the **xAI key** and your **license class**.
2. Set up the data radio's VARA or ARDOP modem for chat (Radio chat and files → Modem setup; [ARDOP.md](ARDOP.md)).
3. In the radio's chat panel, **🤖 Einstein on the air** → **Switch on**. Its call is suggested and kept once it is
   on; change it in the same bar.

**Its call.** The station suggests your call at SSID **-12 to -15** only: 0 to 9 are home stations, digipeaters,
handhelds and mobiles by convention, and -10 and -11 are what gateways and igates use. It is spread by the station's
own SSID so two of your stations on one frequency do not pick the same one (your SSID + 7: -7 → -14, -8 → -15; + 10
for -2 to -4: -3 → -13; otherwise -15, then -14, -13, -12), and it skips any call already heard on the radio. A call
you type yourself is kept, with a warning when it is -11 or lower or has been heard on the frequency.

**Beside a gateway.** On a frequency a Winlink gateway uses (even on the gateway's own radio and PC), tick
**Gateway frequency: Einstein only** in Modem setup, on an ARDOP FM modem by default. The modem is then Einstein's
alone: your own call is never on it and it starts no call; its introduction names you as licensee and control operator
without an "at amateur station" call, since no operator's call is on that modem; Einstein answers calls to its own call, announces every
15 minutes and answers "Who's here?", each only after the modem has heard and sent nothing for 15 seconds. With
Einstein off the modem sends nothing. A small PC that only does this can be installed with `install.ps1 -DataOnly`
(no speech models). Details: [ARDOP.md](ARDOP.md#gateway-frequency-einstein-beside-a-gateway). Tried on the air
2026-12-16: a station linked to the assistant on a gateway's 70 cm frequency and got its introduction.

It switches on only from a dashboard with transmitting allowed (the radio's Transmit switch on, your license class
with data privileges at its frequency). **Off grid** (no internet, or no xAI key) its call stays on the air for what
the station's code answers by itself: **PACK** (your band plan and nets, to install on theirs), **HELP**, and your
owner-key commands; any other question gets "No internet here right now…" and questions come back by themselves
with the internet.

## What other stations can ask

Anything: radio, emergency communications, technical questions, general knowledge. Type **HELP** to it for its
list. Files arrive after its answer and open with **View** (a form as the form, a CHIRP file as a table):

| Ask for | It sends |
|---|---|
| "Local EMCOMM CHIRP file (2m/70cm/ad hoc)" | one CHIRP file for a handheld: per band (2 m, then 70 cm) the FM voice repeaters, then simplex, from the local plans you chose (ARES, RACES, ICS-205, club) and the plan channels you kept, then the national calling channel, then your reserved ad hoc channels. Never packet, APRS, Winlink gateways, D-Star / DMR or weak-signal channels |
| "CHIRP file of the 2 m simplex channels for a Baofeng" | a CHIRP memory CSV: your radio list, the band plan's channels, your ad hoc channels, or channels the asker lists |
| "The band plan for 70 cm for my license" | the area band plan for that band as a page (a table: ranges, channels with offset and tone, whose plan, and what the asker's license allows on each row; their class from the FCC database) |
| "Weather for Springfield, IL as an ICS-213" | an ICS-213 General Message from the US National Weather Service (Open-Meteo outside the US), with active alerts; plus Winlink Express form data when Express is on the station PC |
| "HF band conditions" | solar flux, K index and NOAA scales from NOAA SWPC, in words, optionally as an ICS-213 |
| "An ICS-205 of the ad hoc channels for the drill" | an ICS-205 Incident Radio Communications Plan |
| "An ICS-309 log of this session" | an ICS-309 Communications Log of the conversation |
| "When are this station's nets?" | the nets on your schedule and when they meet next |
| **📦 Send your station's band plan**, **📅 Send your station's nets** (quick buttons; send `PACK PLAN`, `PACK NETS`; `PACK` sends both) | this station's **station pack**, one file of a few KB: the local plans read here (ranges and channels), kept channels, ad hoc channels and the net schedule, as you chose in Settings → Einstein & AI → **PACK shares** (your own members-only files only when ticked). Answered by the station's code, never the AI, at most 3 times an hour to one station. On HAM Sidekick Station the file shows **📦 Review and install…**: what is new to them is ticked, nothing of theirs is deleted |
| "Your net schedule as a calendar file" | two files: a calendar (.ics, each meeting of the next 8 weeks: any phone or computer calendar opens it) and a HAM Sidekick net file (.hsnets: their station shows **📅 Add N nets…**, previews them and adds them like Share settings: never deletes, waits in Nets for a radio). Only the nets' name, frequency, offset, tone, times, repeat rule, cancellations and net control travel |
| Anything current or specific: "What is the latest in the news today?", "When does the next solar cycle peak?", "What does this page say: example.org/…" | the whole internet when the station has it: a live search of the web and X (and any page named), answered in a few lines with the sources named (AP, Reuters, ARRL, the maker…), neutral, no links; never something else in its place (weather is not news). Each search is in Settings → AI costs as *Einstein web search* (about half a cent per search) |
| "Which roads into the canyon are closed? Send me a map with GPS coordinates" | one small GeoJSON map file: each road looked up by name on the station's offline area map (its real line and centre, 5 decimals, county, nearest town), with status and notes; places it could not find are said so, and coordinates the asker gave are marked approximate. The asking station puts it on its 🗺 Map by itself ([MAPS.md](MAPS.md)) |
| "Look up K7ABC" | the public FCC (or country) entry: name, class, city, state (never a street address) |
| `MSG your note` (or "Leave a message for the operator: …") | a note in **✉ Notes** on your VARA panel (the only message it takes) |
| library questions | only when you tick "Einstein may search this station's library" |

## Command words: answered without the AI (owner 2026-11-24)

The quick buttons send these words; anyone can type them in plain radio chat too. The station's code answers them,
never the AI: the same answer every time, no cost, a reply in a second or two instead of 5–30, and **off grid** (no
internet, no xAI key) for all but WX and HF, which need the internet (not the AI). A word followed by a long sentence
("CHIRP file of every 2 m repeater for my mobile with tones") goes to the AI when it can be reached.

| Word | Sends |
|---|---|
| `PACK` | the station pack (band plan + nets, to review and install) |
| `CHIRP`, `CHIRP 2M`, `CHIRP 70CM` | one CHIRP file of the area's EMCOMM channels for a handheld: repeaters, simplex, calling, ad hoc, with the band plan's radio aliases |
| `BANDPLAN 70CM` (any band: 2M, 440, 40M…) | the band plan page, with what the asker's license allows on each row |
| `ICS205` | an ICS-205 radio plan of the reserved ad hoc channels |
| `ICS309` | an ICS-309 log of this session |
| `NETS` | the nets with frequency and next time, as text |
| `CALENDAR` | the nets as a calendar file (.ics) and a HAM Sidekick net file |
| `CALL K7ABC` | the station's callbook (FCC database, country list) |
| `MSG your note` | a note for the control operator |
| `ALERTS` [place or grid] | every urgent alert there, from five public feeds asked at once: **official warnings** most severe first (US National Weather Service: weather, flood, tsunami, and the civil ones authorities issue through it — Hazardous Materials, Radiological Hazard, Nuclear Power Plant, Civil Danger / Emergency, Evacuation, Shelter In Place), **earthquakes** M3+ within 100 mi in 24 h (USGS), **wildfires** within 50 mi (NIFC; no prescribed burns), **volcanoes** at raised alert within 300 mi (USGS), **air quality** when unhealthy. It says what it checked and found clear, names a feed it could not reach, and says that no feed reports a chemical or biological release unless an authority issued an alert. **Then a second message, the local news check**: the AI searches local news and local officials' pages for anything urgent in the last 24 hours that the feeds do not carry (a spill, gas leak, evacuation, boil-water notice, outbreak, large outage, road closure), each item with its source, marked as news reports and not official alerts; with no AI the first message says the news was not searched — needs the internet |
| `WX`, `WX213` [place] | forecast and alerts (as an ICS-213) — needs the internet |
| `HF`, `HF213` | space weather and what it means for HF (as an ICS-213) — needs the internet |
| `HELP` | all of these |

The quick requests on the asking station, in groups (owner 2026-12-07: "things that are similar are worded
appropriately and ... sorted meaningfully"); the list shows each group's heading:

* **Help**: **What can you do?** (`HELP`).
* **Install on my station**: **📦 Your band plan** (`PACK PLAN`), **📅 Your net schedule** (`PACK NETS`).
* **My area** (each sends your grid square from Settings → Station, so the answer is for where you are):
  **Emergency alerts** (`ALERTS`), **Weather forecast** (`WX`), **Weather forecast as an ICS-213** (`WX213`),
  **Nets on the air**, **Ham repeaters (map)** and **MeshCore repeaters (map)**. The last three are questions
  for the AI, which searches the internet. The repeater requests come back as a list (amateur: call, output
  frequency, offset, tone, site; MeshCore: node name, site and radio settings) **and a map file** that goes on your
  🗺 Map. MeshCore is a LoRa mesh under Part 15, not amateur radio: Einstein only tells you about it.
* **On the air**: **HF band conditions** (`HF`).
* **★ Yours**: your own requests (＋ Add or edit mine…).

Each shows how it is answered: "sends now · no AI · works off grid", "needs the internet at their station" (🌐), or
"their AI searches the internet" (🤖).

**"Near me" is where the asker is** (owner 2026-11-25: an operator with no internet asks the other station for what
they cannot get). When a HAM Sidekick station links to an AI station it sends its grid square (`LOC`; the channel
bar's Settings has the tick box *Tell AI stations my grid square*). Einstein is told where the asker is and that
"local", "near me" and "my area" mean there: for anything local to them (nets, repeaters, clubs, events, road or
outage news) it searches the web for that area, and adds what its own station knows only when it is the same area.
With no grid sent: on **VARA FM** the asker is taken to be in this station's area (they are within radio range); on
**VARA HF** they may be anywhere, so it goes by the town on their FCC licence and says so, or asks. The quick requests
**🤖 Nets on the air**, **🤖 Ham repeaters (map)** and **🤖 MeshCore repeaters (map)** send the question with your
grid square.

**Your own quick requests** (owner 2026-11-25). After the built-in buttons come yours, marked ★: **＋ Add or edit
mine…** opens *My quick requests* (what is sent, an optional button label, "send at once" or put in the box to finish,
↑ ↓ to order, ✕ to remove, one-tap suggestions for the command words that have no button, fill-ins `{grid}` `{name}`
`{me}` `{them}`; up to 12). Quicker still: **☆** on any question you have sent an AI station makes it a quick request
in one tap. They are kept on the station, with your quick messages.

Replies are laid out for people (owner 2026-11-25): the answer on the first line, then one point per line; a long
reply that still comes as one paragraph is split into one sentence per line before it goes out.

## Watching it work

On the station running Einstein, a question shows under the 🤖 bar the moment it comes in: who asked, what, and
Einstein's step as it goes (reading the question, thinking, the tool it is using, writing, sending the answer and its
files) with a running clock; then the outcome and how long it took, or why it turned the question away. The last
questions fold below. The asking station sees "… is working on your question…" in the chat.

## Serving the field from a station with internet (an EOC, a shelter)

The case (owner 2026-11-28): one station sits at an EOC or shelter that has internet and runs Einstein. You, and
other operators, are in the field with no internet. Everyone in VARA range can ask that station's Einstein
anything, and it needs nobody at its keyboard.

**At the EOC station (once):**

1. Settings → Einstein & AI: the xAI key and your license class. The data radio's **Transmit** on, its frequency
   set, its VARA modem set up for chat.
2. The radio's VARA panel → **Join the channel**, then **🤖 Einstein** → **Switch on**.
3. Optional: tick **While I am away, Einstein also answers calls to W9XYZ-7** if field operators know only the
   station's own call. It is off unless you tick it (2026-11-30): the assistant has a call of its own, W9XYZ-14, and
   answers there always; give the field that call.
4. Use a VHF/UHF data frequency (6 m or shorter): there Einstein may answer and announce itself with nobody
   present (97.221(b)). Tell the field which frequency, and VARA FM narrow or wide.
5. Leave the PC on and signed in. After a restart of the PC or the station it answers again by itself; nobody
   needs to touch it.

**What the field then has:**

| The operator in the field | Does this |
|---|---|
| Runs HAM Sidekick Station, no internet | Tunes the VARA radio to the frequency. The EOC station and its Einstein appear in the channel's list when their announcement is heard (or **Add a station** by call). Click it, type the question or tap a quick request. In the dashboard's own Einstein chat, a question that gets no answer (no internet) shows **📡 Ask Einstein at W9XYZ-15**: one click sends the same question by radio |
| Runs any VARA or ARDOP keyboard program | Connects to `W9XYZ-7` (the call they know) or `W9XYZ-14` and types. `HELP` lists the command words |
| Is you, at another of your stations, under your call with or without an SSID | The same; with the owner key on both stations you may also send STATUS, MESSAGES, PAUSE, RESUME |

Who gets which call:

* **`W9XYZ-14`, Einstein's own call**: always Einstein, whether you are at the EOC station or not.
* **`W9XYZ-7`, the station's call**: you, while you are at one of its dashboards. While you are away, Einstein:
  its first line says so ("W9XYZ-7: the operator is away from this station. Einstein here, its automated AI
  assistant, answering for it…"), it answers, and `MSG a note` leaves you a note. Who called while you were away
  is under **Notes** in the 🤖 bar. A link Einstein took stays Einstein's until it closes; a link that began
  with you present, or that you opened, is never taken over.

**One station at a time.** VARA links two stations. While Einstein works for one, another's call waits: HAM Sidekick Station keeps the
question queued and calls again (three tries, then **Retry**). Einstein lets a link go 2 minutes
after the last word; what was said is kept for an hour, so the next link carries on. A long answer still being
written when the link closes goes out on that station's next link.

**Voice is different.** A voice transmission may not be sent under automatic control (97.109(d)): a station
that speaks needs its control operator at a control point. So an operator with only a voice radio cannot get an
answer from an unattended station. At an EOC, any licensed amateur you designate who sits at that station's
dashboard is its control operator, and Einstein can then answer by voice on a net as it does today. From the field
you can be its control operator only over a network link to its dashboard (**My stations**, 97.213), which a
field station with no internet does not have.

**One assistant, one Einstein.** The assistant answers at its own call always, and at the operator's call while the
operator is away (only when *While I am away, Einstein also answers calls to …* is ticked; it is off unless you tick
it). The list shows it once: the row at its own call is the 🤖 Einstein and says whose it is (*W9XYZ-14 🤖 Einstein ·
at W9XYZ-7*). The operator's row stays a plain operator's row, with no 🤖 (owner 2026-12-07), except a small "🤖 answers
when away" note when the operator's call is answered by the assistant while the operator is away. (Whether the
operator is away is only as fresh as the last link, so the list does not depend on it.) Only when the assistant's own
call is not on the list is the operator's row marked as the Einstein.

With its operator away a station announces only the assistant's call (the operator's own keep-alives need the
operator). Its own row does not fade for that: it stays listed for as long as its assistant is heard, and says
*operator away · W9XYZ-14 answers here*.

**Seeing it on the list.** A station that has only heard another station's announcements knows its call and nothing
more (a VARA announcement carries no other words); what a station is comes with the first link. So an AI assistant
heard this way is shown as **🤖 Einstein?** (your own name for it when it is another of your stations) under its operator's call when its call is that call's SSID + 7 (W9XYZ-7 →
W9XYZ-14, the call HAM Sidekick suggests; + 10 for -2 to -4). An assistant whose operator's station is not on the air
beside it (one beside a gateway) is recognised when it is one of your own: your callsign at -12 to -15. It is a guess until you send it a message: the link then names it
(🤖 Einstein), or removes the mark if it is a person's station. Linking once to the operator's own call does the same.

## Part 97, in code

The model cannot talk its way past these: the station checks them before anything is sent. The full account, rule by
rule, with what is left to you and what is not settled, is in [PART97.md](PART97.md).

* **Identification and disclosure.** Its first message in every session says it is an automated AI assistant at
  your station and names you as licensee and control operator; its call goes out every 10 minutes, and the station's call follows
  everything sent on a link, so each link ends with it (97.119).
* **Automatic control only where allowed** (97.109(d), 97.221). With you at a dashboard (here, or at another of
  your stations: see below) both calls answer. With you away, only Einstein answers (at its own call; at yours too only if you ticked
  *While I am away, Einstein also answers calls to …*), and only:
  * on 6 m and shorter where your class has data privileges: answers, and announces itself with your keep-alives;
  * in the HF automatic-control data segments of 97.221(b): answers and announces;
  * elsewhere on HF: only answering a station that calls it, on VARA HF 500 Hz (97.221(c)); never on 60 m. It
    does not announce there.

  It never opens a link: what it sends goes on the link the other station opened. An answer not ready when that
  link closes waits (6 hours) for that station's next link.
* **Content** (97.113): no indecent words, codes or ciphers, business (buying, selling, payment), music; it never
  claims to be a person.
* **No third-party traffic** (97.115): it never relays a message; it only takes notes for you.
* **Licensed amateurs only**: US calls are checked in the FCC database on the station, others by their prefix.
* **Emergencies**: anyone in danger is told at once to call 911 or a local emergency net, and you get an alert.
* **Limits**: 20 questions an hour from one station, 8 files an hour, 300 questions a day, 64 KB a file.
* Everything it hears and sends is in the VARA panel's conversation and in `data/einstein/` (monthly logs).

## You, at another of your stations

**Talking to it over the air.** From W9XYZ-8, link to W9XYZ-7's Einstein (`W9XYZ-14`) like any station. With the
same **owner key** on both stations (Settings → Einstein & AI → Einstein on the air: **Make a new key** on one,
type it on the others), the asking station proves it holds the key (an HMAC in the clear, like Winlink's secure
login; the key never goes on the air) and you may also send:

| Command | Does |
|---|---|
| `STATUS` | its state, frequency, questions in 24 h, unread notes, who is linked |
| `MESSAGES` | the unread notes stations left for you |
| `PAUSE` | stop answering (when this link closes) |
| `RESUME` | answer again |

**Being its control operator from here** (remote control, 97.213). Settings → Einstein & AI → **My other
stations**: their dashboard addresses (LAN or Tailscale, e.g. `http://192.168.1.20:8091`). Then **My stations**
(top of the dashboard) shows each one: its radios, frequencies, Transmit switches, VARA links, Einstein. Tick
**Control from here** and, while you use this dashboard, that station counts its control operator as present:
its radio chat, its voice Send (Einstein speaking on a voice net needs a present control operator: there is no
automatic control of voice, 97.109(d)) and both of its calls work as if you were at it. Stop using this dashboard
for 3 minutes and it stops transmitting by itself. **⏹ Stop it transmitting** drops any transmission and VARA link
there at once. The tick lives in this browser only, never on the server: it is you, at this keyboard. You must be
able to monitor that station's transmissions: for voice, that means its audio too.

## Where it lives

`station/einstein.py` (the rules, the tools, the session), `station/forms.py` (ICS-213 / 205 / 309 pages and
Winlink Express form data), `station/wx.py` (weather, space weather), `station/remote.py` (my other stations),
`station/vara.py` / `varalink.py` / `varachan.py` (several calls on one modem, who may transmit for which call, the
AI rows and the asker's side). Protocol additions: [VARA.md](VARA.md). Tests: `tests/test_einstein.py`.
