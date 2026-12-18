# HAM Sidekick Station — the manual

Every feature of the station in detail. New to it? Start with the [README](../README.md): install, first steps,
[running a net](../README.md#running-a-net) and the quick reference card. How it works inside:
[TECHNICAL.md](TECHNICAL.md).

## On a laptop

Measured on a 2026 Intel Core Ultra laptop with Modern Standby and an OLED screen): such laptops
slow themselves to about a fifth of their speed whenever the screen is dark, even on mains power with sleep set to
never. So while the station is transcribing (by default: during a scheduled net, while a transmission is received or
transcribed or the accurate pass has work, and for 10 minutes after the last transmission) it saves your own
Windows power plan and power mode, switches to the installer's **HAM Sidekick Station** plan (screen on, no sleep, lid does
nothing, USB / Wi-Fi / PCIe power saving off, Intel graphics at maximum) with Best performance, and holds the screen
on; when it is done it puts your plan and mode back (also at its next start, if it stopped mid-net). Your own plan
can favour the battery. Measured: the station's hold brought the laptop out of Modern Standby by itself, and the
same work took 0.5 s instead of 6 s. The hold starts at a transmission's first moment, so a dark screen between
nets costs nothing. **Settings → Full speed and screen on**: *during nets and traffic* (the default, `traffic`), *the
whole time a radio listens* (`listening`: with a radio always on and no schedule, that is around the clock — the
owner's laptop stayed lit all evening that way), *always*, *never* (`off`); `keep_awake:` in `station.yaml` is the
starting value, `keep_awake_quiet_min:` (10) the minutes after traffic. The header shows **⚡ Performance mode** while it holds and **○ Performance off** otherwise
(hover for why). **Click it to turn performance mode off to save the battery**: the radios keep listening on your own power plan, screen and sleep settings, the header shows **🔋 Saving battery**, and it stays off (also during nets and after a restart) until you click it and choose **Turn performance mode back on**; your Settings choice is kept for then. Transcription can be several times slower with the screen dark. The same box has **This PC settings…**. With every radio paused it finishes the accurate
pass at full speed, then lets go on every choice and your own plan and mode come back.
**Settings → This PC** (`station/pccheck.py`) says what the station changes and whether it is holding right now (and
why), shows the speeds this PC measured and the processor's speed while it measured, lists the power settings that
slow it (on battery, Best power efficiency, hibernate on mains power, Modern Standby, a graphics driver over 18 months
old, a processor held back even at full power = the maker's quiet / fan profile, with the maker's app named) and has
**Measure this PC again** (between nets; the station restarts to use the result). The installer measures with the
screen and system held awake on the HAM Sidekick power plan (`python -m station.pccheck measure`), asks the *Full speed and
screen on* question once (`-KeepAwake traffic|listening|always|off` answers it unattended) and ends with the same
**This PC** list. The dashboard shows a one-time notice of what the station changes, and a warning when live
transcription runs over 4× slower than measured (screen off, battery, a quiet profile).
**While the dashboard is open in a browser** (any tab, and for 2 minutes after the last one closes) the default
also holds the whole time a radio listens, and the station checks its live engine: when a transmission of 3 s or more
comes back as one word or nothing, it re-reads a recent transmission that read well; if the engine cannot read that
any more, it loads a fresh one and reads the transmission again (logged as "live engine: … reloading it"; at most
once per 5 minutes). The same check runs when a dashboard is opened. Measured on the test laptop: after Modern
Standby between transmissions, its live engine wrote "The." for every transmission until it was reloaded.
With "Listen only during nets" on a radio, the HAM Sidekick power plan is on only during nets. Between nets the station keeps
running in Modern Standby (it answered every 30 s with the screen off). The NPU is not used: with OpenVINO 2026.4 its Whisper pipeline refused the
station's callsign prompt and the large models did not finish compiling for it; at full speed the graphics did the
final text at 0.07x real time anyway. Set once on the laptop itself:
- the maker's performance profile to **Performance** (ASUS: MyASUS → Fan Profile; a quiet profile capped the whole
  processor to ~0.5 GHz);
- Settings → System → Power & battery → Presence sensing: **Turn off my screen when I leave** off;
- in your own plan, never **hibernate** while plugged in (a hibernated PC cannot start the station for a net).

## Using it, feature by feature

After installing, the station starts by itself whenever you sign in to Windows. Open the
**HAM Sidekick Station** shortcut on the desktop, or browse to `http://localhost:8091/` on the station PC,
or `http://<station-name>:8091/` from another PC or phone on your home network or Tailscale. On a phone, press
**Open on phone** at the top of the dashboard and point the phone's camera at the code.

The dashboard has one column per radio, with everything about that radio in it. The top of each column is
one set of tabs, **Radio** (meters, waterfall, frequency) | **Coach** |
**Stations heard**, all the same height, so the log always fills the space below
and never moves when you switch tabs. A dot on "Coach" means it has guidance (red: urgent).
On the Coach and Stations heard tabs, drag the bar between the tabs and the conversation to
give either one more room (remembered per radio; double-click the bar to reset).
On a wide screen the page itself never scrolls; the conversation and the tab contents scroll on their own.
On a phone (or any window under 900 px wide) the radios are tabs under the header, one radio at a time; a
radio tab's dot turns green while that radio is receiving (red for emergency traffic), and the last radio
you chose is remembered. Each column shows:
- **Radios** (any number at once, each its own stream): frequency and band, **RX** while a station is
  transmitting, a live **Signal** meter (green = level in bounds; yellow = low or hot; red = clipping or
  almost no audio; the tick is the peak), an **SNR** meter while receiving (FM: noise quieting; SSB/AM:
  voice over the noise floor; green 20 dB+, yellow 10–20, red under 10), and a **waterfall** of the
  receiver's audio on the current frequency (the PC gets audio, not RF, so this is the audio passband,
  like WSJT-X/fldigi). Bounds can be changed per radio in `station.yaml` (`meter:`).
- **⚙ Settings…** (on each radio card): opens that radio's settings: name, sound input, audio source, mode,
  frequency, CAT and Transmit (PTT). **Radios…** in the header lists every radio, one line each: click a line to
  open it, **+ Add a radio** for a new one. Saving restarts the station (about 15 s).
- **Set level…** (on each radio card): sets the audio level just right, once per radio and cable. Step 1, *radio
  volume*: a handheld's amplifier adds hiss and hum as its volume goes up and distorts near the top, so for each knob
  position (1/8 … 7/8 of a turn) the station measures squelch-open hiss (after setting the Windows level) and the
  squelch-closed floor; the *margin* between them, and the hiss's crest factor (clean ≈ 10–11 dB, a clipping
  amplifier < 8), pick the cleanest position: the lowest one within 1.5 dB of the best undistorted margin. Step 2,
  *noise*:
  FM — open the squelch (MONI) for steady hiss (a data jack always has it); SSB/AM — a quiet frequency. The meter
  shows the level against a green target band (hiss -30 to -20 dBFS; band noise -45 to -32) with advice in words,
  the Windows **input volume** of that input (Windows 11: Settings → System → Sound → Input → the input → Input
  volume; same as the old panel's Levels → Microphone) with −/+ buttons, and **Adjust automatically**, which measures, sets
  the Windows level and measures again until the hiss is in the band (or says to turn the radio's volume, when
  Windows' range is not enough). Step 3, *voice*: close the squelch and let someone talk; peaks should stay
  between -12 and -3 dBFS. A handheld's speaker/earphone jack is very loud: set the radio's volume low and leave
  it, and let the Windows level do the fine adjustment (`station/levels.py`).
  When you retune a radio, press **Change** on its card and enter the new frequency and mode (the **▾** beside
  the frequency lists the frequencies you set there by hand before, newest first, up to 12: pick one, then Save.
  What the scan, a net or CAT tuned is not in that list); every
  transmission after that is logged with it (kept across restarts in `data\operator.json`).
- **Pause / Resume** (on each radio card): stop listening to that radio. Its sound input is closed and
  nothing is recorded or transcribed until you press Resume; a transmission in progress is finished first.
  **A scheduled net is always recorded:** a paused radio is resumed 1 minute before each of its nets and paused
  again 5 minutes after it (if you press Pause or Resume during the net, your choice stands). "Skip this net" on
  the pre-net alert is the way to not record one occurrence.
  Remembered across restarts.
- **⏹ Stop / ▶ Start** (on each radio card): take a radio out of use altogether, for as long as you say. Where
  Pause is undone by the next scheduled net, Stop is undone only by you:
  - it is not listened to: nothing is recorded or transcribed;
  - **its scheduled nets do not wake it**: no resume, no pre-net alert, no tuning by CAT, no scan. Its nets stay on
    the schedule, are marked **radio stopped** in the Today strip, and are not counted as "not heard";
  - **nothing transmits on it**: Einstein's voice, the transmit test, radio chat and files, and Einstein on the air
    are all refused ("this radio is stopped") whatever its Transmit switch says;
  - on a data radio **its VARA modem is let go**: a link that is up is dropped at once, no call is answered, and
    the station disconnects from VARA (Winlink Express can use that VARA meanwhile). The chat log and received
    files stay.
  The card shows **STOPPED** and what will not be recorded next. It stays stopped across restarts and updates.
  **▶ Start** puts everything back: the radio listens, a net on the air now is recorded (and tuned to by CAT),
  the VARA modem connects again, and transmitting follows the radio's Transmit switch as before. Other radios
  are never affected.
- **Clear log…** (on each radio card): clears that radio's log and stations heard from the screen. The day's
  log file and the recordings stay on the station PC (`data\logs`, `data\recordings`); nothing is deleted.
- **More room for the log on a phone:** tap the open tab (or **▴ Hide**) to fold the radio panel down to its tab
  bar; **▾ Show** or any tab brings it back (remembered per radio). The folded bar still shows the frequency and
  mode the radio is on, left of **▾ Show** (also on a radio chat column, whose radio card folds the same way). Each net's header folds too (tap its title; open
  by default, remembered).
- **The log** (under each radio's card, one per radio), arranged by what is happening now:
  - **On the air** at the top: the net or conversation going on now (heard within the last 15 minutes and not
    closed by net control), open, its header pinned while you scroll its transmissions, newest first. The tag says
    **on the air**, **running over** (past its scheduled end) or **closing** (net control closed it; recording the
    73s). Click the header to fold it: its transmissions are hidden with it, so the completed nets and
    conversations below are within reach. Recording goes on while it is folded, the header's count keeps rising,
    and opening it shows every transmission. The fold is remembered.
  - When nothing is on the air, one line instead: the scheduled net in its time now, still waiting for its first
    transmission (**on the air**, or **radio paused**: press Resume to record it), else **up next**: the next net
    on this radio with its day, time, frequency and a countdown. Tap it to open the net in Nets.
  - **Completed**: every earlier net and conversation, one line each under a day heading (Today, Yesterday, …):
    time, name, Closed/Ended, ✓ accurate (or the accurate pass's progress), frequency, transmissions and stations.
    They start collapsed; open one for its Minutes, Winlink messages, close and accurate-pass status and every
    transmission (the ones you open stay open in this browser). A net moves here when it is closed or 15 minutes
    after it goes quiet. After a restart the log still holds yesterday's nets as well as today's; older ones are in
    Nets → History and Search.
  - A paused radio folds its meters and waterfall away, leaving more room for the log.

  Each transmission: grey words appear while the station is still
  talking; the final text replaces them about 2–3 seconds after they unkey. Callsigns are buttons (rest the
  mouse on one for its callbook card; click for the full lookup and the nets it takes part in), Q-codes
  and prowords are underlined with their meaning below (untick **Explain radio terms** at the top to hide the
  meanings; on by default, remembered per browser), and ▶ plays the recording.
- **Who is talking** (first on each transmission): the speaker's callsign when it is known, in bold when the
  station said it on the air ("this is K7ABC", "K7ABC here", "de K7ABC", "…K7ABC, over/clear", a check-in such as
  "K7ABC, Springfield, no traffic", "W9XYZ, K7ABC, go ahead"). A callsign that is only being spoken TO is never taken
  for the speaker ("K7ABC, thank you", "you're in the log", "roger K7ABC", "go ahead K7ABC", "number 12, K7ABC").
  When nobody identified but the words are net control's (acknowledging, logging) and the schedule names net
  control (`ncs:`), it shows **≈ K7NET (net control)** in grey. Otherwise it shows nothing rather than guess.
  **Who?** lets you pick one of the callsigns in the transmission or type any callsign; your choice always
  wins (marked ✎), is kept in the day's log (`data\logs\<date>.jsonl`, survives restarts and the accurate
  pass) and goes into the ICS-309; **Automatic** forgets it. Measured on a fast HF check-in net (3.915 MHz,
  189 transmissions): 22 state their own station, 37 more are net control's words (shown when `ncs:` is in
  the schedule); the rest need a Who?. A list of callsigns (net control reading back the check-ins), a question
  ("K7ABC, do I have it right?") or net control's welcome is never taken as the first station's own; two stations
  checking in together ("K7ABC and K7ABD") are the first one's. An answer closed with a call in a sentence of its own ("K7ABC. Welcome, great
  signal. K7NET.") is that station's (net control signing), and a check-in said twice still counts.
  **Who said what, by voice** (FM and digital voice; not HF sideband): people give their call when they start,
  every ten minutes and when they leave, and in between they just talk. The station groups the transmissions of
  one net or conversation into **voices** by how they sound, and a voice takes the callsign it stated. A
  transmission that names nobody then shows **≈ K7ABC (voice)** in grey: the same voice said that call elsewhere
  in this conversation (hover: when, and how alike). Each voice has a colour: a bar on its transmissions, a dot
  before the call, and a chip in the net's header (**Voices** K7ABC 17 · W9XYZ 20); click a chip to see only what
  that station said, again (or **Show everyone**) for all. A voice that never said a call the station caught is
  **Voice A**, **Voice B**: click it (or **Who?** on any of its transmissions) and say who it is once, and all
  its transmissions follow. When the words name two calls without "this is" ("K7ABC, W9XYZ") the voice decides
  which one was talking. A call that was said in the transmission itself, and your Who?, always stand. Voice
  calls are on the screen only: the day's log file, the minutes and the ICS-309 keep what was stated or what you
  set. Shown only when it is clear (alike to the rest of that voice, well ahead of the next voice, and at least
  10 s of that voice to compare with; stricter in a net of more than 6 calls); otherwise nothing rather than a
  guess. Measured on three weeks of FM (203 transmissions saying "this is …", each hidden in turn): conversations
  36 of 39 right (92 %), nets 25 of 28 (89 %); on one day of a repeater the speaker went from known on 30 of 241
  transmissions to 184. Not across days (a station sounds different from another radio or place), not for a
  recording with two people in it, and a transmission under 2 s has no voiceprint.
  **Who? suggests a voice** for a transmission that names nobody: "Sounds like K7ABC, the voice that said it at
  19:42 in this net", pre-filled, with ▶ buttons to compare the two recordings. Only voices of stations that stated
  their call (or that you set with Who?) earlier in the **same net** count, and only when the closest voice clearly
  beats the next one; otherwise it says so and suggests nothing. It is never written to the log or the ICS-309
  until you save it. Measured on FM nets: right 15 of 17 times (88 %) for about half of the transmissions whose
  voice was known in the net; across different days a voice is no better than chance, so it never looks there.
  Voiceprints (WeSpeaker ResNet34, 26 MB, CPU, 2 threads, transmissions of 2 s or more) are made in the background
  and kept in `data\voice\`; the installer downloads the model (`-SkipVoice` leaves it out; no model = no
  suggestions). `voice_hints: false` in `config\station.yaml` turns it off.
- **Correcting a line** (**✎ Fix** on any finished transmission, in the log and in a net's Minutes → Transcript):
  the words open in place, ready to edit, with ▶ to listen while you type. **Enter** (or Save) keeps it, **Esc**
  (or Cancel) leaves it. Your text then wins everywhere: the log, search, the minutes and attendance, the ICS-309 /
  ICS-213 and the Winlink messages (your text, then the accurate pass, then the live text), and the callsigns and
  speaker are read again from it. A corrected line shows **✎ corrected**; tap it to change it again or
  **Undo correction**. It is kept as an update line in the day's log (survives restarts, the accurate pass and a
  rebuild of the history), other open dashboards update at once, and it works for a net from any day.
  **Not speech** (in the same editor) marks noise, an open squelch or a station's tail: no words, no callsigns, no
  speaker; it leaves search, the minutes, attendance and stations heard, is not scored or learned from, and the
  line shows **· not speech** with **Undo**.
  - **Learned fixes** (Settings): when the same words are corrected the same way in two transmissions ("shelby
    ville" → Shelbyville), or once into a callsign, the station proposes it as a fix-up. Nothing changes until you
    press **Accept**: accepted ones go to `data\fixups_learned.yaml` (the `fixups:` format of `config/vocab.yaml`)
    and correct what the station hears from then on; **Ignore** hides a proposal, **Remove** takes one back out.
    The number on the Settings button is how many are waiting.
  - <a id="local-names"></a>**Local names** (Settings): your area's clubs, repeaters and web sites. A club whose
    name is said as a word ("SARC", said "sark") comes out of Whisper as an ordinary word: "the Sark Link repeater",
    "SarkNet", "go to SarkOnline". Each entry has the **name**, what it **means**, whether it is **said** as a word
    or letter by letter, how **Whisper writes it** (sound-alikes), an optional **web site** (said aloud: "Sark online
    dot com" → sarconline.com), **also heard** phrases (`Sarkowitz Repair = SARC Link repeater`) and, optionally, the
    **nets** it belongs to (by name; empty = every net). The station repairs the text in the log, search, the
    minutes and the Winlink messages (the heard words are kept, like the other fix-ups) and the ICS-213 lists the
    names said on that net under **Local terms** ("SARC: Springfield Amateur Radio Club (sarconline.com)"), for a
    reader outside the area. A plain word is changed only when it reads as a name: written with a capital
    mid-sentence, or with a radio word right beside it ("the sark net"); "we met at the park after the net" stays.
    Saving re-checks the nets of the last two days; an older day: `python -m tools.consensus <date>` with the
    station stopped. **Export area pack** saves the list (no callsigns, nothing personal) for other operators in
    your area; they **Import** it (a file or an https address) or put it beside `install.cmd`
    (`install.ps1 -AreaPack <file or address>` also works). Kept in `data\local_names.json`.
  - **Share settings with another station** (Settings → the section of that name; `station/portable.py`): **Export
    settings…** saves one file with this station's **net schedule**, **Einstein's choices** and **local names**. A net
    names its radio by a hint (the radio's name, band and mode), because a radio's id means nothing on another PC.
    Tick *include my Einstein identity* to take the on-air name, your check-in line, first name and region too (leave
    it off for a file you give to other people). On the other station choose the file and press **Preview import…**:
    it lists what would be added or updated, suggests which of that station's radios each radio becomes (the same
    name, else the only one of the same band and mode; pick another or *none*), and **Import these settings** applies
    it. A net left on *none* stays on the schedule and is not recorded until you give it a radio (Nets). Never in the
    file: keys, call sign, radios, sound inputs, PTT, history, which radios Einstein is on, whether it is switched on.
    Importing never deletes (a net with the same name and start time is updated and keeps its clash settings), and the
    files it replaces are first copied to `data\settings_backups\<time>\`. For a whole-PC backup (including keys) use
    `tools\settings_bundle.ps1 -Backup` instead.
  - **Accuracy (from your corrections)** (in **Test transcription…**, under the test history): the word error rate
    of the live text, the accurate pass and the consensus text against everything you corrected, per radio, mode
    and net, with how many lines it is based on (under 20 is a rough guide; your eye starts from the text shown).
    The same from a terminal: `python -m tools.accuracy` (or `--data data` with the station stopped).
- **Coach** (per radio, the tab was "What you can do now" until 2026-11-09): step-by-step help and example phrases when someone asks for a relay,
  calls emergency or priority traffic, opens a net, takes check-ins or passes formal traffic, plus a
  reminder when your own 10-minute identification is due.
- **Net board** (per radio, a tab above the log): the net on the air on that radio, for net control and anyone
  logging it. Who is in, numbered in order (net control first), with name, town and time; **heard once** in grey
  italics (about half the calls the station hears only once are mis-heard: ask again); **traffic** on stations that
  said they have some ("with one piece of traffic"; "no traffic" is not); **Ask again** (the calls heard once);
  **Heard, not checked in** (named on the air, not acknowledged by net control); **Regulars not heard yet** (from
  the net's history); and **net control's ID timer**: when net control last said its call, amber at 9 minutes and
  red at 10 (97.119(a)). It refreshes after each transmission. **Review check-ins & minutes ›** opens the net's
  minutes; once the net has closed the button turns blue and says how many check-ins are left to review. The same
  attendance as the minutes, the ICS-309 and Winlink messages.
- **Review the check-ins** (Nets → the net's minutes → Attendance; or the Net board's button after the net): every
  call that took part, with ▶ (the transmission where the station heard it), **✓** (right), **✎** (the call is
  wrong: type the right one) and **✗** (not in this net). Calls heard once are marked **heard once** until you
  check them; the minutes text marks them **(?)**. ✎ and ✗ take the call out of the attendance (and the ICS-309 and
  Winlink messages); **undo** puts it back. Each mark is also kept in `data\review_log.jsonl` with what the station
  had (times heard, role): the first human truth for how well the station hears calls (before, every accuracy figure
  was an estimate).
- **Stations heard** (per radio, a tab above the log; the same calls as the log: your corrections, then the
  net-wide agreement, then the accurate pass, then the live text): one line per callsign (city, state, country · name, how
  often, and the date and time last heard — the most recently heard first); tap a line for the license, grid, zones and address (FCC, QRZ.com and the country file). Click any callsign for its card (with
  the nets that station takes part in: how many times and when last).
- **Net type** (a badge on each radio card): the kind of net being heard (ARES/RACES, SKYWARN, exercise, check-in, traffic, DX…),
  with a red banner if it sounds like a real emergency.
- **Search everything** (the box at the top): every transmission ever heard (live and accurate text), callsigns and
  callbook names, nets, and the minutes, in one list grouped as **Stations**, **Nets**, **Minutes** and
  **Transmissions**, with the words highlighted, ▶ to play and **Show in context ›** (today's log, or the net's
  minutes with the transmission lit up). Several words must all match; "quotes" for an exact phrase. Narrow it by net,
  radio, dates or callsign, and **Look in** nets and conversations, nets only, or conversations only (anything heard
  outside a net). **Search this log** on a radio's card opens it for that radio; **/** anywhere opens it; **Show more**
  pages past the newest 50. Searching 100,000 transmissions takes about a tenth of a second.
- **Nets** (on each radio card): the nets scheduled on that radio, the one running now in green, the next date of the
  others.
  A transmission belongs to a net only when the radio is on the net's frequency (the frequency on the radio's card —
  read by CAT, or what you entered with **Change** — is taken as what the radio is on). Off it, it is filed as a
  conversation, not as the net. A day already filed wrongly: `python -m tools.refile_nets YYYYMMDD --radio R --from
  HH:MM --to HH:MM` shows the moves, `--apply` writes them (station stopped).
- **Nets** (top of the page; **Nets…** on a radio card opens it for that radio). One window, full screen on a phone, with
  five tabs and a **Net** picker:
  - **Schedule**: one list of nets for this PC, each as a card in plain words ("Every 1st and 3rd Sunday at 19:00,
    146.940 MHz FM, 60 min"), its next date, net control and alert. **Each net is assigned to a radio**: click the
    radio on a net to move it to another (or to **No radio**: kept, not recorded). Every net says whether it will be
    recorded: **Records** (a CAT radio tunes itself, or the radio is already on the frequency), **You tune** (the alert
    asks you), **Clash** (the same radio has another net at that time: pick **Record this one when they meet**, or
    move one), **Can't hear** (the radio's band, mode or antenna can't receive it, or it is kept for Winlink) or **No
    radio**; the ones that need you are listed first, with one-click fixes (move to a radio that can, switch the
    antenna). A net that can't be heard, or loses a clash, is not listened to or tuned for. What a radio can hear
    comes from its model (2 m / 70 cm FM, IC-705, HF transceiver, or other: not checked; guessed from its name), its
    card's **Antenna: HF | VHF/UHF** (a one-socket multi-band radio such as the IC-705; HF at first) and **Used for:
    Nets | Data (Winlink / VARA)**. Removing a radio in **Radios…** keeps its nets, with no radio. **Add a net** / **Edit**: name, radio, start time, minutes, frequency and
    mode, net control, **Alert, minutes before** (5 by default, 0 = none), **Emergency or priority net** (keeps an
    Urgent board), and **Repeats** like Outlook: **Once**, **Daily**, **Weekly** (every N weeks on chosen days),
    **Monthly** (on day 1–31 or the last day, or on the 1st/2nd/3rd/4th/5th/last chosen weekday, any mix such as
    1st and 3rd Sunday), **Yearly** (a month plus a day or an nth weekday), every N, starting on a date, ending never,
    on a date or after N times. A day a month lacks (the 31st, the 5th Sunday) means its last day / is skipped. While
    you type, the rule is said in words with its **next 5 dates**; on a saved net each date has **Skip** (cancelled,
    **Restore** brings it back) and **Move…** (another day, time or frequency for that one date only). Changes apply
    at once on every open browser. The schedule starts as the `schedule:` list in `config\station.yaml`; the first
    change made here is saved to `data\schedule.json`, which from then on is the schedule (station.yaml is never
    rewritten; delete schedule.json to start again from station.yaml). Old entries with `days: [Tue, Thu]` keep
    working: they are read as a weekly rule and saved in the new form the next time they are edited.
  - **History**: every time each net met, newest first by month: date, time, stations, transmissions, accurate pass
    done, minute items, urgent issues and whether its Winlink messages went out. Tick **Include conversations** for
    what was heard outside any net. Tap one for its minutes. Kept in `data\history.db`, built from `data\logs` the
    first time the station starts (older logs included) and kept up to date as transmissions are logged.
  - **Analysis** (per net; **Who takes part** on a net's card opens it): times met, stations on average, the **stations each time** chart (a table too), last
    time's **newcomers** and **regulars not heard**, the **regulars** with the rule written under them (took part in
    at least half of the last 8 times, and at least twice), the **net control** rota, and every station that ever took
    part: times, of the last 8, first and last time, and streak. Taking part = spoke, checked in, or was
    acknowledged by net control; a callsign only mentioned does not count.
  - **Summary** at the top of the minutes (owner 2026-11-14), so nothing needs scrolling: lines written by the
    station (who took part, net control, newcomers to this net, check-ins heard once, how long it ran, and the
    first one or two urgent matters, traffic, announcements, events, action items and decisions, with how many more)
    and **Jump to** links for each section. With the xAI key and Settings → **AI summary at the top of each net's
    minutes** on (the default), a 3–5 sentence paragraph is written about 10 minutes after the net ends, from the
    minutes and the transcript (station/netsummary.py; well under a cent a net, at most 30 an hour), marked
    *AI-drafted*, and written again when the text changes (the accurate pass, your fixes). **Edit** keeps your words
    (never written over by itself), **Rewrite** asks for a new one, **Remove** drops it. The Summary leads the .md /
    text export and the **ICS-213** message (before the stations heard). Off, or offline: the station's lines only.
  - **Minutes** (per time the net met; also **Minutes** on each net's header in the log): drafted from the
    transcript by rules as the net runs, offline: **attendance** in check-in order with net control, **urgent**
    issues, **announcements** (with the date or place they are about), **schedule** (events), **action items**
    (who, due), **decisions** and **traffic**, each linked to the transmission it came from. Items the station drafted
    say *suggested*: tick **done**, **Edit**, or **Not right** (hidden, and not drafted again). On a net that is not
    an emergency net, a lone alarm word ("fire", "ambulance", "crash") is urgent only with something reported
    ("there's a fire on Main", "we need an ambulance at…") or a place; a fire station called by its name
    ("Springfield Fire, go ahead") and check-in talk never raise the Urgent banner. Add items, add or remove
    a station from the attendance, set net control, write **Notes**. Your changes are a layer of their own and never
    overwritten when the net is drafted again. Open action items and traffic carry forward to the next time. **‹ ›**
    step to the time before/after. **Download .md** or **Copy as text**; **Winlink messages…** puts the minutes in
    the ICS-213.
  - **Still open** (per net or for all): what net control may read out: urgent issues not handled, announcements still
    valid (until their date passes, or 4 weeks when undated), coming events, open action items and traffic not yet
    handled. Shown again with the pre-net alert and when the net starts.
- **A net that runs over**: past its scheduled end, a net still being heard keeps recording and keeps its
  transmissions (header and Nets today: **running over**) until net control closes it, it is quiet for 5 minutes
  (`overrun_quiet_min`), or 1 minute before the next net on that radio; at most 3 hours over (`overrun_max_min`).
  Then the usual end of a net: the final accurate pass, the minutes, and the radio paused if the station resumed it.
- **Not heard** (owner 2026-11-13): a net listened to 3 times in a row with nothing heard (counted after 3 minutes of
  listening) is taken off the schedule into **Not heard**, under the list in Nets → Schedule, with when it moved and
  why. It is no longer listened for. **Put back on the schedule** restores it as it was (the count starts again);
  **Forget** drops it. An **emergency net** is never moved by itself: it is flagged *Not heard 3× in a row* with
  **Move to Not heard** / **Keep it**. **Find nets** lists a found net that matches a Not heard one (same frequency and
  start, or same name) apart, under "not heard here", and adds it only with **Add anyway** (it then leaves Not heard).
  Kept in `data/nets_unheard.json`.
- **Settings** (header → Settings; on a phone ☰ Menu → Settings) has seven tabs: Station, Nets, Winlink, Einstein & AI,
  AI costs, This PC, Share. A tab with several sections shows them as rows: the first is open, the others are closed
  with a line saying what is inside; click a row to open it, and it stays open in that browser. Each section says how
  it saves ("Save below", "Save below, or its own button", "changes at once"; **Save** at the bottom also saves a section that has its own button, such as the station agent form with your license class, a pasted key, the voice or the AI budget, and the bar names what is unsaved). Every reference card (Help) has a QR code to the
  project page on its front ("New here? Get the station") and one to its own PDF on its back ("Share this card").
- **Radio chat over ARDOP** (2026-12-16): the same chat and files run over **ARDOP HF / ARDOP FM** as well as VARA.
  On a data radio: **Modem setup…** → the **ARDOP** tab → **Add this modem**. The station starts its own copy of the
  ARDOP TNC that comes with Winlink Express (own ports 8525/8526, sound card and PTT copied once from the ARDOP setup
  in Winlink Express, so test ARDOP there first). A radio can have both modems: both listen, they never transmit at
  once, and the chat's head has a **VARA | ARDOP** switch (the other one shows its unread count). Give the chat
  modem its own call (W9XYZ-7) so it and Winlink Express's ARDOP (W9XYZ) can both be open; with the same call choose
  **Shared with Winlink Express** and they take turns. ARDOP FM: paths through up to two digipeaters, and **Relay for
  other stations** makes this station a digipeater while you are at it. HF: choose the bandwidth (500 to 2400 Hz).
  **Gateway frequency: Einstein only** (Modem setup) is for a frequency shared with a gateway: only Einstein uses
  the modem, at its own call, and announces only into a channel clear for 15 s ([ARDOP.md](ARDOP.md)). Two stations chat only when both use the same modem. **Audio level** in Modem setup has the drive level (copied
  from the ARDOP setup in Winlink Express, else 50) and, on FM, **Level test** with the station you want to reach:
  ARDOP sets the drive level for you. Setup steps and details: [ARDOP.md](ARDOP.md).
- **Radio chat looks after a link that goes wrong** (2026-12-17, from tests on the air):
  - *A call gets no answer:* with the route on **Auto** the next try goes the other way (through the relay the
    station knows, or direct), and when both have failed they take turns until the message's three tries are used.
  - *A link comes up but nothing gets through:* after a minute (two through a relay) the station drops the link and
    tries the message again, instead of holding the frequency.
  - *"ARDOP has heard the frequency busy for … min"* on the radio's card: nothing is sent while ARDOP says the
    frequency is busy. If nobody is transmitting, check the radio's volume (too loud clips) and squelch. After five
    minutes the station restarts its own ARDOP so it learns the receiver's static again; this covers a station
    whose radio or modem was switched on in the middle of someone else's transmission. With **Shared with Winlink
    Express** using Express's own ARDOP, restart that copy yourself.
- **Radio chat and files** (owner 2026-11-15; several modems 2026-11-16): on a radio's card set **Used for** to
  **Data (Winlink / VARA)**. The radio's column then becomes its **VARA workspace**: instead of the nets strip, the
  Coach / Net board tabs and the voice log, **Radio chat and files** sits under the radio's card (the stations on the
  channel, the chat with the one you pick, files), and **Modem setup…** there opens the modem's own window (ports,
  your call, what it is used for, a link by hand). Each data radio has **one VARA modem** (a copy of VARA HF or
  VARA FM with that radio's sound card and PTT, at its own TCP ports), used for one job:
  - **Chat & files**: this station only; Winlink Express uses a different modem.
  - **Shared with Winlink Express**: they **take turns**. While Express is open and no chat is under way the station
    lets go of the modem; it takes it back when Express closes. **Hand to Winlink Express now** / **Take it back** do
    the same by hand.
  - **Winlink Express only**: the station never connects to it; listed so the station's plan is complete.
  - **Call** (2026-11-17, Modem setup at the bottom of the VARA window, or click the call at its top): the call this
    VARA uses on the air, typed whole as in Winlink Express: W9XYZ-7 at one station, W9XYZ-8 at another, so your own
    stations can reach each other. Empty = the station's callsign. It is kept apart from the Winlink account (Settings →
    Winlink → Send as) and from the station's callsign in Settings (net logs, Einstein, spoken IDs), which do not
    change. The station gives VARA this call (MYCALL) each time it connects; the window shows it ("VARA FM as W9XYZ-8").

  **A data-only station** (2026-12-16): `install.ps1 -DataOnly` (or `python -m station --data-only`) runs the
  station for radio chat modems and Einstein only, with no speech engine: nothing is transcribed and no radio's audio
  input is opened. It is meant for a small PC that runs a gateway or only data radios; the dashboard, modems,
  Einstein on the air and the band plan work as usual. **Power:** a data-only station keeps the PC from going to
  sleep (its modems listen around the clock) and changes nothing else: the screen turns off by your own Windows
  power plan (Settings → System → Power → Screen and sleep), and the PC stays at your own power mode, so a small
  PC is not held at full speed with its fans running. (There is no Performance mode on such a station.)

  **Looking at a station from another PC.** The dashboard opens in any browser on your network (`http://<station-name>:8091/`), and that is the way to watch or run a station from elsewhere. To see the station PC's own desktop (the modem windows, Winlink Express, a gateway program), use a remote viewer that shows **the desktop already on its screen** (RustDesk, VNC and the like), with its audio forwarding off. **Do not use Windows Remote Desktop**: it moves the desktop into a remote session where the PC's sound cards do not exist, so every modem on it (VARA, ARDOP, the station's and a gateway's alike) loses its sound card for as long as you are connected, and after you disconnect until someone signs in at the PC again (seen 2026-12-16 on a gateway PC: about four minutes off the air; switching audio redirection off did not prevent it).

  **Einstein on the air** (owner 2026-11-21; [EINSTEIN.md](EINSTEIN.md)): the panel's **🤖 Einstein on the air** bar
  switches the AI assistant on for this radio, at a call of its own (yours with another SSID, e.g. W9XYZ-15). The station suggests one from -12 to
  -15 only (0 to 9 are home stations, digipeaters, handhelds and mobiles by convention, 10 and 11 gateways and igates),
  skips any heard on the radio, keeps it once Einstein is switched on, and warns when the one typed may collide. A
  station that has only heard an assistant announce lists it as 🤖 Einstein? (a guess) when its call is its operator's
  SSID + 7 or + 10, or your own callsign at -12 to -15; the first link confirms it. Other
  amateurs link to that call and ask it anything; it sends CHIRP files, the band plan, weather / HF conditions as an
  ICS-213, an ICS-205, an ICS-309, and takes notes for you (**✉ Notes**). **Serving the field** (owner 2026-11-28): a
  station at an EOC or shelter with internet answers operators in the field who have none; with you away Einstein also
  answers calls to the station's own call if you tick the box in the 🤖 bar (off unless ticked, since 2026-11-30), says you are away and notes who
  called, and a field station's own Einstein chat offers **📡 Ask Einstein at …** by radio when it has no internet;
  set-up for both ends in [EINSTEIN.md](EINSTEIN.md); how the rules are met, and your part as licensee, in
  [PART97.md](PART97.md). With you away it answers only where Part 97
  allows automatic control (6 m and up; the HF automatic segments; elsewhere HF 500 Hz answering only) and never
  opens a link; with no internet it stays on the air for its command words (PACK, CHIRP, BANDPLAN, NETS…: answered by
  the station without the AI) and questions in words come back with the internet. AI stations heard show **🤖** under
  their operator's call, labelled *🤖 Einstein · at W9XYZ-7* (the operator's own row carries no 🤖, only *🤖 answers
  when away* when that station's Einstein also answers the operator's call). Choose one for its **⚡ Quick requests**,
  in groups with a heading each: **Help** (What can you do?) · **Install on my station** (📦 Your band plan, 📅 Your
  net schedule) · **My area**, each sending your grid square (Emergency alerts, Weather forecast, Weather forecast as
  an ICS-213, Nets on the air, **Ham repeaters (map)**, **MeshCore repeaters (map)**) · **On the air** (HF band
  conditions) · **★ Yours**. The two repeater requests come back as a list (call or name, frequency, offset, tone or
  LoRa settings, site) and a map file that goes on your **🗺 Map**. Files received open with **View** (forms as forms, a CSV as
  a table, no script). **My stations** (top) lets you be the control operator of your other stations from this one
  (Settings → Einstein & AI → My other stations; tick **Control from here**; ⏹ Stop).
  **The channel** (owner 2026-11-16; Help → Radio chat and files, side 2): **Join the channel** announces your call (a
  VARA CQ frame), answers calls, and repeats the announcement every **10 min** (VARA HF 15; choose 5–60) while you are
  at the PC. **Who's here?** (2026-12-06; joining asks too) asks who else is on the frequency: every HAM Sidekick
  station on the channel answers with its own announcement within about a minute (FM; HF up to 1½ min), each in its
  own slot, and the bar says who answered; each answer also updates how well you hear that station (▼ S/N, from
  VARA's measurement of the announcement; ▲ still needs a link). A station whose operator is away answers only through its assistant, where
  the assistant may announce; one on an older build does not answer and shows at its next keep-alive. Every link also says who each station hears (2026-12-08): a station you cannot hear yourself, only the station you linked to, is listed muted as *heard by W9XYZ-7 · 3 min ago*, with **Try via W9XYZ-7** under its Path (a link through W9XYZ-7 works only if its VARA FM is a digipeater). The left of the
  window lists the stations heard: **● here**, **○ quiet** (grey: no keep-alive heard for
  the interval plus 3 min, so it may have left), **Earlier** after three intervals, **🔗** the one linked now, **⏳**
  waiting, **⚠** not sent. Click a station to chat with it (Enter sends, Shift+Enter a new line; 📎 a file; **quick
  messages** fill the box, with {me} {them} {name} {grid} filled in; **Edit** them. **Reply to a message**: **↩ Reply** under it (the message you answer shows above the box; ✕ or Esc puts it away), then type and send. Your reply is shown with that message quoted, here and at the other station; tap the quote to see the original. Each thread has its own number and colour (**🧵 1**, **🧵 2**) on the left edge of every message in it; tap the number to show only that thread, and again for all. **Signal reports are automatic**: on every link each station tells the other how it receives it, and each station's row in the list carries a badge such as **▼+14.9 ▲+15.9**: ▼ how well you hear them, ▲ how well they hear you (S/N in dB from your last link, on green from +10, amber from +3, red below; hover for the words and speeds). Click the badge for [how to read it and fix a weak figure](SIGNAL.md). Nobody needs to ask, so the quick messages no longer include "how copy?" and its answer (2026-11-30). A message can also carry VARA's own figures for the link, put in as it goes out: **{report}** writes them all ("VARA FM here: S/N +12.3 dB, receiving 1415 bit/s (VARA level 4), sending 2100 bit/s (VARA level 5)"), {sn} {rx} {tx} one each. They are your station's side of the link, as VARA measures it). Tick several, or **Select
  everyone here**, to send one message to each. **VARA links one station at a time**, so nothing is "connected" to
  several stations at once: each message waits its turn (⏳), goes out over a short link when the frequency is clear
  (**testing with nobody at the screen:** when you are at the station but not at its dashboard, an *attended test*
  counts you as present for a time you set, at most 60 minutes; it is started on the station PC, shown in a bar on
  the dashboard with **End now**, and ends by itself: see the Part 97 page)
  (after someone else's transmission the station waits a few seconds, a different random time at each station, so
  that everyone who was waiting does not transmit at once; on a frequency that has been quiet it goes at once)
  (✓ sent, ✓✓ delivered when VARA confirms it), and the link is let go after 20 s of quiet (**Keep the link open** for a
  back-and-forth). Replies come back the same way. A station that does not answer is called 3 times, then ⚠ **Retry**.
  **Send a file:** choose the station, then **📎 Send a file…** beside Send and pick the file (up to 5 MB). You are
  told about how long it should take, and it goes out by itself like a message: ⏳ waiting, ↗ sending, ✓✓ delivered
  (the other station checked it whole) with the time it took and its average speed (bps). **Receive a file:** nothing to press. It appears in
  the chat with that station as a 📎 link, and under **Files received**; it is kept in the modem's `inbox` folder.
  In the browser on the station PC, **Open** opens it with its usual program (it asks first: the file came over the
  air) and **Show in folder** opens the folder with the file selected; from a phone or another PC, click the name to
  download it. A program file is given a `.blocked` ending and is never opened from the dashboard. The other station needs this
  program for files (a plain VARA terminal gets chat only).
  While a file is on its way, both stations show it at the top of the VARA panel (whatever station is chosen),
  with about how long the frequency stays in use. The receiver's numbers run a little behind the sender's: VARA
  hands data over a block at a time. Both stations show a progress bar: percent, KB of the size, the transfer rate, the
  time left and the time so far. **Cancel** stops it (VARA can only stop by dropping the link; the part already
  sent is thrown away); a cancelled file is not sent again unless you press Retry. A cancelled or broken transfer is written in the chat
  on both stations: the receiver sees "cancelled: not received" (or "not received" when the link closed) with how
  much had arrived, and the sender first sees "the link closed before the receipt", then, a few
  seconds later, "cancelled by the operator at W9XYZ-7 after 61% had arrived: not a link failure" with Retry. (The
  receiver cannot say so while the file is flowing, so after dropping the link its station calls the sender back
  for a moment with that note.)
  **Routes and digipeaters (VARA FM and ARDOP FM; redesigned 2026-12-16).** When two stations cannot hear each
  other directly, a digipeater in between relays the link (at most two on a path). You do not set a path station by
  station: **the station works out each station's route and you only override it.**
  - **A station's route** is shown in its row when it is not plain direct (*via W9XYZ-4*, 📌 when you fixed it) and in
    **Link tools → 🛰 Route to …**, with the reason. On **Auto** the station uses **direct whenever it is good
    enough**: the station was heard directly in the last hour, no direct call has failed since, and a direct link was
    not measured weak (below **direct needs at least … dB** in the channel's Settings, 3 dB to start with, in either
    direction; coming back from a relay to direct needs 3 dB more, so a marginal path does not flip back and forth).
    Otherwise it goes through a digipeater it has evidence for, in this order: the way that station last reached you
    (its announcement's or its call's path, backwards); a station that says on a link that it hears it *and* says it
    relays; and, only after a direct call has just failed, a digipeater you added under **Digipeaters you know**.
    The moment the station is heard directly again at a good level, the route goes back to direct, and a line says so
    (*🛰 K7ABC is now reached direct*). One exception: after a direct call that got no answer, hearing the station
    is not enough for half an hour (you can hear a station that cannot hear you); a direct link with it, opened from
    either end, brings direct back at once.
  - **One try the other way.** A call that gets no answer marks that route as failed; if Auto then has another route,
    what is waiting is tried once more that way (it shows *no answer direct: trying via W9XYZ-4*) without using up
    one of the message's three tries.
  - **Overriding.** In **🛰 Route to …** choose **Always direct**, **Always via** a digipeater from the list, or type
    one or two calls (the one nearest to you first) and **Use**. A route you fix is never changed by the station;
    **Auto** hands it back. **Try via** on a station only *heard by* another fixes the route through that station.
  - **Your announcements go out by a list of routes** (the channel bar's **Settings → Announce by**): **direct**, and
    up to three through digipeaters, each one on or off, **every keep-alive** or **every other**. Use it when a hill
    splits your operators: direct for those who hear you, through the hilltop digipeater for the rest. Each
    keep-alive is one frame per route, one after the other, each into a clear frequency; **Who's here?** uses every
    route that is on, and a question that reached you through some other digipeater is answered through it as well.
    Every route is more time on the air (a relayed frame is sent twice: by you, then by the digipeater). A station
    that hears you both ways lists you as direct; one heard only through a digipeater is given twice the keep-alive
    time before it greys out.
  - **ARDOP FM** cannot send an announcement through a digipeater (its ID frame names none). A relayed route there
    is a **check-in link**: at each keep-alive the station makes one short link through the digipeater to each
    station you name on that route (up to four), says nothing on it beyond the two calls and who each hears, and lets
    it go. It proves the path both ways, and from then on both stations route through that digipeater by themselves.
    Only while you are at the station. To be seen across an obstruction by announcement alone, VARA FM is the better
    modem.
  - **Being a digipeater.** ARDOP FM: tick **Relay for other stations (digipeater) while I am here** in Modem setup;
    the station switches its own ARDOP's digipeater on while you are present. VARA FM relays by itself when a
    Digipeater call is set in VARA's own setup (VARA FM → Settings → VARA Setup → Digipeater, a call with its own
    SSID such as W9XYZ-4; it needs VARA's licence key); the station cannot switch that on, so in Modem setup type
    that call and tick **This VARA FM relays for other stations**. Either way your station then tells the others on
    each link that it relays and at which call, which is what lets theirs route through it by themselves.
  A link through a digipeater is about half as fast per hop, and the station waits longer for the answer. A link
  test is kept per route, and **Link tools** shows both when both were tested.
  **The chat as a workspace** (owner 2026-11-25). The conversation has a fixed height: the messages scroll inside it
  and the message box and quick requests stay in view. **⤢ Focus** (top of the panel) gives the chat the whole
  window; **Esc** or **✕ Close focus** goes back, and the choice is remembered. The Einstein bar and the channel bar
  are one line each, with their settings behind **Setup · about** and **Settings**; the path, the link speed test,
  📦 Share and Forget are in **Link tools**. Messages are laid out in lines and lists; an AI station's
  identification line is small above its answer; **📋** copies a message and any text in one can be selected. On the
  station running Einstein, what it is doing for a station shows in that station's conversation, where its question
  came in.
  **Test link speed** (owner 2026-11-18), in **Link tools** under the message box: sends random test data to that station for
  30, 60 or 120 s (it is thrown away there) and measures the real speed. VARA starts slow and steps its speed up as
  data flows, so the result gives the average, the speed reached, VARA's speed level and S/N, and a table of **how
  long a file of 1 KB to 1 MB would take** (calling the station included). The last result is kept per station:
  it shows beside the station, under the chat, and in the question asked before a file goes. It runs only when you
  press it, and uses the frequency for that long: check the frequency is clear first. A longer test shows more of
  the step-up. Text files usually go faster than the table says (VARA compresses them).
  **Which modem for a file** (measured on the air 2026-12-18, FM narrow on 70 cm, files of random bytes, the worst
  case; text goes faster):

  | File and path | Modem | Call to checked receipt | Sender keyed | Receiver keyed |
  |---|---|---|---|---|
  | 10 KB, direct, 20 to 25 dB | VARA FM | 56 to 64 s | 29 to 39 s (about half) | 14 to 17 s (a quarter) |
  | 10 KB, direct, 15 dB | ARDOP FM | 53 s | 28 s (half) | 7 s (an eighth) |
  | 5 KB, through one digipeater, 10 dB | ARDOP FM | 94 s | 22 s (a fifth) | 11 s (a tenth) |
  | 10 KB, through one digipeater, 9 dB | VARA FM | 165 s | 58 s (a third) | 6 s |

    - **A small file (up to about 20 KB): either modem; ARDOP FM is the safer choice.** It starts at full speed (VARA
      starts slow and steps up), and through the digipeater it was about twice as fast for its size as VARA FM
      (which stays at its slowest speed through a relay).
    - **A large file (50 KB and up): VARA FM, on a good direct path** (about 10 dB or better both ways). Once it has
      stepped up it is several times faster: 140 KB went in about 5 minutes on 2026-11-18 (3.8 to 4.9 kbit/s), and a
      good link reports 7 to 8.5 kbit/s. Rule of thumb: 100 KB about 4 minutes, 1 MB 35 to 45 minutes. ARDOP FM has
      not been measured above 10 KB.
    - **A weak or uneven path, or through a digipeater: ARDOP FM, and keep the file small.** Every burst through a
      digipeater is sent twice: 10 KB took almost three times as long through one on VARA FM as direct.
    - **The limit is 5 MB, but the real limit is time on the frequency.** Nobody else can use it while a file goes.
      Press **Test link speed** first for anything large, and send text or a compressed file when you can.
  **Sending files from a handheld** (owner 2026-12-18: "how to not burn out an HT"). A handheld is built for short
  voice transmissions; its final amplifier has almost no heat sink. In a file transfer the sending radio is keyed
  about half the time, in bursts of up to 10 to 14 s, for as long as the file takes; the receiving radio is keyed a
  tenth to a quarter of the time, in bursts of 1 to 3 s. A rule of thumb (the radio's own manual has its rating, and
  that comes first):
    - **Low power.** 1 W, or the radio's low setting, reaches across a town to a station with a good antenna and
      makes a fraction of the heat. Never high power for a file.
    - **Keep a file to about 20 KB** (roughly a minute of the radio being keyed), then **let it rest 5 minutes** before
      the next one. Chat messages and receiving files are light: no rest needed.
    - **A large file goes from a mobile or base radio,** not a handheld; or ask the other station to send while the
      handheld only receives.
    - **A handheld is a poor digipeater:** a relay is keyed for both stations' bursts.
    - **Feel the radio.** Warm is normal; too hot to hold comfortably means stop: **Cancel** on the file, and let it
      cool. Take it out of a case or pouch, keep it out of the sun, and do not charge it while it transmits. A sagging
      battery also distorts the signal: start a file on a full charge.
  All of this is under the radio on the dashboard (owner 2026-11-18), so the stations on the channel and the chat
  stay in view beside your net radios; a message you are typing is kept while the list updates. The status line
  there shows your call on this modem (click it to change it). After each announcement it says whether **VARA
  keyed the transmitter** and when it last heard a signal on the frequency: "⚠ VARA did not say it keyed the
  transmitter" points at VARA's PTT setting. With two copies of VARA on one PC (Winlink Express's and a second for
  chat), each copy keys **its own** radio: a copied VARA folder keeps the first copy's RA-Board (PTT) device, so
  the second copy's tones go to its radio while the first radio is keyed. The window and the card then say "VARA FM 2
  keys the radio of VARA FM": in VARA FM 2, Settings → PTT → RA-Board, choose the device of its own sound card, then
  close and reopen it.
  Keep-alives, listening and waiting messages pause when you leave the PC. The old controls (Connect, Call CQ, Answer
  calls, the log) are under **Direct link**. Details: `docs/VARA.md`.

**🗺 Map** (owner 2026-12-06; [MAPS.md](MAPS.md)). The station builds by itself an offline map of the counties
around your grid square (Settings → Station) and every county bordering them, from OpenStreetMap, the USGS and the US
Census. **🗺 Map** in the header opens it: roads, tracks, trails, towns, hospitals, fire, police, terrain. Type in
*Find a road, town or place* to go there. **Settings → Maps** lists the counties, adds any you type and rebuilds it
(**Update the area map**). A map file that arrives over VARA (.geojson, .gpx, .kml) is kept and announced:
* one that answers what you asked that station (you wrote to it within the hour) goes on the map by itself
  (*🗺 Map from … on your map*, **Show on map**);
* any other waits: *… sent you a map. Accept it?* with **Accept and show**, **Preview** (in blue, not kept) and
  **Decline**; the 🗺 Map button shows how many wait. Changed your mind? **🗺 Show on map** on the file in the VARA
  chat brings a declined or removed map back, waiting for you to decide again.

Received maps are magenta over the area map; **Fade map** dims the area map. Ask an Einstein station "send me a map
of the closed roads": it finds each road on its own map (never a guessed coordinate) and sends one small GeoJSON
file. Dashed or hollow places are *approximate*: the sender typed them, its map did not have them.

**Your own marks** (2026-12-07): **✏ Mark** above the map → **📍 A place** (click where it is), **〰 A line** or
**⬠ An area** (click each point, **Undo last point** if one is wrong, then **Finish**). Give it a name, a status if
it has one (closed, open, caution, staging, shelter, hazard) and a note, then **Save**. Your marks are orange and
stay on this PC. Click one on the map, or use **My marks** in the side panel, to **Edit**, **Move / reshape** or
**Delete** it. **Move / reshape** shows its points as handles: drag a place or a point; drag the small point between
two to add one; right-click or long-press a point (or **Remove points**) to take one away; **Move all** drags the
whole shape; **Undo**, **Cancel** or **Esc** to put it back, **Save** to keep it. Tick the
ones to send (none ticked = all), **Send to a station…**, pick or type the call: they go as one map file over VARA,
like any file you send (when the link is free, and only while you are at the dashboard). The other station accepts
it before it goes on its map.

  Several modems run at once, each with its own log and received files (`data/vara/radios/<radio>/`); each data radio's
  column has its own chat, and the Modem setup window has a tab per data radio. **One digital radio for Winlink and chat (recommended):** one VARA at 8300/8301 (Winlink Express's default) → Shared, and an ARDOP modem beside it on the same radio: while Winlink Express holds VARA, chat goes over ARDOP. The usual station is this digital radio plus one voice radio for the nets; an EOC adds a third, voice-only radio that is not connected to the PC.
  **Separate radios (only when you want one radio for Winlink and another for chat):** radio A's VARA FM at 8300/8301 → Winlink Express only; a **second copy of VARA in its own
  folder** (e.g. `C:\VARA FM 2`), its VARA Setup → TCP port **8310** (data 8311), the second radio's sound card and
  PTT → radio B → Chat & files. A third: 8320/8321. Adding a modem fills in the next free pair, and two modems can never
  share ports. VARA HF and VARA FM are licensed separately: check VARA's terms for a second copy. Ham practice: a COM
  port opens in one program only (if the station tunes a radio by CAT, give VARA another PTT: RTS on another port,
  the interface's second port, or VOX); two 2 m radios side by side desense each other (use different bands, or
  well-separated antennas).

  Type a callsign and **Connect** (VARA FM can go via a digipeater), or **Call CQ**; tick **Answer calls** to accept
  calls. Type and press Enter to chat; **File** sends a file (up to 5 MB, checked on arrival). A modem transmits only
  when its radio's Transmit switch is on (Radios…), you are at the dashboard, and your license class (Settings →
  Einstein & AI) has data privileges at that radio's frequency; the window says why when it will not. **Abort** drops
  the link at once. **Band plan → Ad hoc VARA → Use** sets a chat modem's radio to an open range (one button per
  modem that fits). "VARA is not answering" means that copy of VARA is not open on those ports, or another program
  (Winlink Express?) holds it. Files received are listed under the chat; the station opens one only when you press Open on the station PC.
  Chat with another HAM Sidekick Station gets files too; any other VARA keyboard program gets plain chat.
- **Band plan for your area** (header → **Band plan**, owner 2026-11-15; its own card: Help → Band plan for your
  area): one table per band of where you may transmit and what each frequency is for. Built in: the FCC rules for
  your license class and the ARRL band plan. In Nets → Plans → **Plans and documents**, tick **In the band plan** on
  each plan you want in it (your state coordinator's band plan, ARES / RACES / ICS-205 / club plans; a file you add
  goes in when you add it): the plan is saved on this PC if need be and read into its ranges and channels (one xAI
  call, a few cents), then merged in. Nothing is read until you tick it; untick to leave a plan out (ticking it
  again is free). Nothing is offered twice (owner 2026-11-16): a plan that is the same document as another (the
  same address, or the same file) says so and has no tick; a frequency already kept, or already listed, is not offered
  again; reading a plan again replaces its channels; a kept channel and the plan it came from are one row. The state coordinator's words come first, then local plans, then your kept
  channels, then the ARRL's; the FCC rules decide the **You** column and are never outranked. **⚠** marks what to
  check: two plans that disagree, a channel in a range set aside for another use, a kept channel outside your
  privileges. **Plans read** lets you mark a plan as the state coordinator's or a local plan, leave it out, or read
  them all again. **Print** prints the table. **Full spectrum** (owner 2026-11-16) is one table of every stretch and channel (what it is allocated for, by whom, your privileges) with two more columns: what is open there for **ad hoc voice** and for **ad hoc VARA** (VARA HF on HF and 6 m below 51 MHz, VARA FM above), unplanned stretches marked green. On FM (10 m 29.5+, 6 m 51+, 2 m and up) the ad hoc lists give **free simplex channels** on the usual steps (20 kHz; 25 kHz on 70 cm), neighbours in one row, each at least 15 kHz (25 on 70 cm) from any plan's channel; VARA FM channels say **narrow only** or **narrow & wide** (wide, the 9600-baud data port, needs about 25 kHz: 35 on 70 cm), and a VARA FM modem's **Width** (its setup, the same as in VARA FM) decides which get **Use**. **VARA FM on 2 m, 1.25 m and 70 cm** (owner 2026-11-16): data is legal on all of 2 m above 144.1 MHz, 1.25 m and
70 cm (97.305(c)); the band plans decide where. Offered as data: where a plan sets data or packet aside (ARRL 2 m
145.01–145.09, 1.25 m 223.52–223.64, or your coordinator's digital stretches). Offered as **shared** (voice, links
and experiments use it too: listen first, stay off calling channels): ARRL "miscellaneous and experimental" (2 m
145.5–145.8) and "local option" stretches (1.25 m 223.71–223.85, 70 cm 445–447, the only 70 cm FM simplex). Never:
FM voice simplex (2 m 146.40–146.58 and 147.42–147.57, 1.25 m 223.40–223.52 stay voice), repeater, link, ATV,
satellite, weak-signal and beacon stretches. **A coordinator's band plan decides its area**: where it covers a
stretch, the ARRL's words are shown but no longer decide; a stretch it limits to some areas ("except …") is not
offered, since the station cannot tell which side of the line it is on. Channels follow the band's grid (2 m below
146 MHz odd 20 kHz channels such as 145.510; 146 and up, 1.25 m even ones; 70 cm 25 kHz). A channel on a segment's
edge is left out where the next segment is not open, and **wide** is offered only where a 25 kHz signal stays
inside the stretch. Coordinated digital channels (a Winlink gateway's, a link's) are never offered ad hoc: put an
ARES or club plan that names digital simplex channels in Plans and they are offered too.

**Your reserved ad hoc channels** (owner 2026-11-16). Its own card: **Help → Ad hoc channels** (`docs/HAM_Sidekick_Ad_Hoc_Channels_Quick_Reference_Card.pdf`). In **Ad hoc VARA** and **Ad hoc voice** every VHF/UHF FM range
is split into its channels: click **☆ 445.525** to reserve it (VARA FM narrow or wide as the channel allows; FM voice
in Ad hoc voice), again to release it. **★ My ad hoc … channels** at the top lists them. Each has a **name** (any
length: what it is, asked when you reserve it) and a **radio alias** (what the radio's display shows: **8 characters,
A–Z 0–9 space . / -**, suggested VARA1, VARA2 … / TAC1, TAC2 …; owner 2026-11-17: the Baofeng and Quansheng radios show
8. An older Baofeng UV-5R shows 7: CHIRP keeps the first 7 when it imports, and the 💾 Radio channels tab names two
aliases that would then read the same, so change one of those); change either there, change a VARA channel's width (a **wide** reservation keeps 25 kHz from your other reserved channels on 2 m and 1.25 m, 35 kHz on 70 cm: reserving wide next to one reserves it narrow and says so, and a wide one set too close is marked ⚠ naming the neighbour), **Use** it on a VARA radio. In the band plan, the full spectrum and the
printout a reserved channel is a **★ my ad hoc** row (purple). It stays on the ad hoc list (marked ★) instead of being
cut out, a voice reservation is not offered to VARA, and one the plans no longer leave open (a plan read later, a new
gateway, or another operator's set on a station with different privileges) is marked ⚠ with why. A ⚠ "no longer open" on one
station and not another usually means the two stations read a plan differently (a newer read of the same document
found more channels): Nets → Plans names when each was read; read it again, or share the newer one with 📦.

**A radio alias for every band-plan channel** (owner 2026-11-24). Every channel in the Band plan tab (repeaters,
simplex, nets, gateways) shows its radio alias beside **💾+**: a smart 8-character one from the plan's own words (a
callsign, TAC1, 2M CALL, the site in its fewest letters: HILLTOP, SPRNGFLD, CMD NET2), else S / R + its frequency,
unique in the whole plan (the same name on two bands gets the band, SPRNG 2M / SPRNG 70; on one band the frequency's
last digits). Type your own (bold when it is yours): it is kept by frequency and offset through every new plan
search, the 💾 Radio channels list and every CHIRP export use it, and clearing it brings the smart one back.
**Sharing**: **Export my set** saves a file (`ad-hoc-channels.json`, VARA FM and voice together); the other operator
uses **Import a set…** (adds and renames; tick **Import replaces my set** to replace). Tick **with my 💾 radio
channels** before exporting to send those too (off by default). Connected over VARA, **★ Send my ad hoc channels** (VARA window, or **★ Send
over VARA** in the band plan) sends them as a `.hsadhoc` file; the other station's VARA window shows **★ Install N ad hoc
channels from <call>** beside it: one click adds them. The file is only ever read as data (every channel checked),
never run.
**📦 Share with <call>…** (owner 2026-11-24; the VARA panel, a station chosen): everything another operator needs to set
their station up for your area, in one file (`<CALL>-station-pack.hspack`, a few KB, compressed): your **band plan** (the
local plans you read, as read: their ranges and channels, so the other station needs no xAI key or internet; Winlink
gateway lists never go, your own members-only files only when you tick them), your **kept channels**, your **ad hoc
channels** and your **net schedule** (no check-in lists or alerts); tick **also a calendar file** for a phone or a station
without HAM Sidekick. Their station shows **📦 Review and install…** on the file (in the chat and under Files received):
each plan says *new to you* (with how many of its channels they do not have), *you have it, the same*, or *read
differently* (which reading is newer); each net *new*, *changed* or *you have it*. What adds something is ticked;
**Install N selected** backs up their band plan and schedule first and never deletes. An installed plan is listed in
Band plan → Plans read as *via <call>*, with the usual **in the table** tick to leave it out. If the pack was made for
another 4-character grid square the review says so.
**💾 Radio channels → CHIRP** (owner 2026-11-17): in the **Band plan** tab every channel row has **💾+**: it puts that
frequency on your radio list, with a suggested alias (a repeater's or gateway's callsign, R + the frequency for a
repeater, else the frequency) you can change beside it; **💾** again takes it off. The **💾 Radio channels** tab lists
your ★ ad hoc channels and every 💾 channel, in memory order (**↑ ↓**), with name and alias, and a mark that the band
plan no longer lists is flagged ⚠ (never dropped). Choose **Radio** (*Handheld, 2 m + 70 cm FM*: the rest are left out
and named, or *Any radio*) and the **First memory**, then **Export for CHIRP**: repeaters carry their offset and access
tone, the name goes in CHIRP's Comment, and two memories with the same alias are named. In CHIRP: **Radio → Download
from radio** (keep a copy of that image), **File → Import** → the CSV → **Radio → Upload to radio**. A Baofeng handheld has no 9600-baud data port, so use VARA FM **narrow** through it. **Ad hoc voice** and **Ad hoc VARA** (owner 2026-11-16) list the ranges
  where you can start a contact or a VARA session: inside your privileges, set aside by no plan for anything else
  (VARA: where a plan sets data aside or no plan names any use, never the CW stretches), clear of every channel in
  the table, your local plans' and the Winlink gateways' included (3 kHz either side on HF, 15–25 kHz on VHF/UHF),
  with room for the whole signal. **Unplanned** (green) marks ranges no plan names any use for; ranges shared with
  automatic Winlink stations say so. **Tuned now** (2026-11-16) at the top names every radio's frequency (and its VARA modem); the row it sits in (a channel, else the range) is highlighted with the radio's name, in the table and the Ad hoc views, and follows the radio as it is retuned; click a name to jump to its row. On **Ad hoc VARA**, **Use** sets your VARA radio (the Winlink radio set up for
  Radio chat) to the middle of a range that fits its modem (VARA HF or VARA FM): a CAT radio is tuned, otherwise its
  card is set and you set the radio. Both lists run from the highest band down, as the table does. Listen first.
- **Plans** (Nets → Plans, owner 2026-11-15): the **band plan** is built in (your privileges for phone, data and CW
  by license class, set in Settings → Einstein & AI → Station agent, and what the ARRL band plan sets each segment aside for) and
  works with no internet. **Find local plans** searches for the clubs and EMCOMM groups within the distance you set,
  your state coordinator's band plan, and the public ARES, RACES and ICS-205 plans, and lists the frequencies they
  assign with a link to each source. Tick the ones that are right and **Keep** them: a kept channel names a radio's
  frequency on its card ("County ARES primary"), and a plan's regular net can be added to the schedule. Public plan
  documents are saved on this PC (download them from the list) so they are there in an outage. Plans that are
  members-only are never fetched: add your copy with **Add a plan you have** and its frequencies are read and offered
  the same way (the file stays on this PC). Search again now and then: it marks new frequencies and kept channels
  their plan no longer lists. A search costs about $0.20–0.50 of xAI. It also finds the area's **Winlink gateways**
  on VHF/UHF (VARA FM, packet): they go into the band plan as one entry under Plans and documents (untick to leave
  them out), so the Ad hoc lists keep clear of them.
- **Winlink gateways from Winlink Express** (owner 2026-11-16): when Winlink Express is on this PC, the station also
  reads Express's own RMS channel list (`<Express folder>\<callsign>\Data\RMS VHF Channels.dat` and
  `RMS Channels.dat`; refresh it in Express: Open Session → Channel Selection → **Update Table Via Internet**, with
  service codes **PUBLIC EMCOMM**). It keeps only **VARA** channels (VARA FM, VARA FM wide; VARA HF, 500, 2750) with the
  service codes PUBLIC or EMCOMM, and measures each gateway's distance from its **grid square** to the station (its
  place in station.yaml, else your grid in Settings, else your license ZIP). Two entries appear under Plans and
  documents, nearest first, with distance, direction, grid, hours and an EMCOMM mark: **VARA FM gateways within**
  the search distance (in the band plan at first) and **VARA HF gateways within 370 mi** (offered: tick to add). A new
  list from Express, a new distance or a new station place rebuilds them; costs nothing (no search, no xAI).
  When Express is on this PC but a list has **never been downloaded** (a new Express) or is **more than 10 days old**,
  the Plans tab and the band plan ask you to update it (which list, how old, and where in Express); **Remind me in a
  week** hides the note for 7 days. Each list's reminder is **optional** (not using VARA FM, VARA HF or Winlink at
  all): **I don't use VARA HF Winlink** on the note, or **Settings → Winlink → Winlink gateway lists**, turns it off or on. Update the list in Express **whenever you like**: the station checks it every
  minute and an open band plan or Plans tab refreshes by itself.
- **"Niner" for 9** (owner 2026-11-16): whenever the station says a digit on its own (a call phonetically, "Whiskey
  Niner…"; a frequency's digits, "point niner four"; a clock time, "zero niner zero five"; a signal report, "five
  niner") the 9 is **Niner**; Einstein is told the same. Counts stay words ("nineteen", "ninety"). A call heard with
  "Nine" is still recognised, and still counts as an ID.
- **Digital voice nets (D-STAR, Fusion, DMR)** (owner 2026-11-27). Its own card: **Help → Digital voice**
  (`docs/HAM_Sidekick_Digital_Voice_Quick_Reference_Card.pdf`).
  - **How it works.** The radio decodes the voice; the station records and transcribes the speech the radio plays,
    as it does FM (live text, the roll, the minutes, the home server's second pass). The station has no codec and
    never decodes the digital signal.
  - **Radio type** (Radios… → Radio type) says what each radio can hear, so a net is only offered on a radio that
    covers its band and mode: *2 m / 70 cm FM* (FM only); *D-STAR handheld or mobile* (FM and D-STAR: TH-D74 / D75,
    ID-52, ID-5100); *Yaesu Fusion handheld or mobile* (FM and C4FM: FT5D, FT-70D, FTM-500D); *DMR handheld or
    mobile* (FM and DMR); *Icom IC-705* (all analog modes and D-STAR); *HF transceiver* (analog); *Other (any band,
    any mode: not checked)*. Left on **Work it out**, the station guesses from the radio's name and sound device; `model:` in
    `config/station.yaml` is used until the dashboard chooses one. Saving the Radios window restarts the station.
  - **Audio.** Take the radio's audio from its speaker / earphone jack, or its USB audio, and set **Audio from** to
    *Speaker / earphone jack, or SSB*. A data jack carries the digital signal undecoded: the Radios window warns
    (⚠), and a digital net is not offered on that radio ("audio comes from a data jack…").
  - **Finding nets.** Nets → Find nets asks for digital voice nets only in the modes a radio here decodes through a
    speaker jack or USB audio; a radio left on *Other (any)* does not count. A found net carries what to set on the
    radio (📡 in the list). A digital net in a mode no radio decodes is left out; P25, NXDN and M17 are never
    offered. Nets found before the radio type was set are not added afterwards: search again.
  - **Adding a net by hand.** In the net editor, **Mode** lists D-STAR, C4FM (Fusion) and DMR under *Digital voice
    (the radio decodes it)*, and **On the radio** (up to 80 characters) takes what you set besides the frequency:
    a reflector and module (REF030 C), a room or reflector and DG-ID (DG-ID 00), or a talkgroup, time slot and color
    code (TG 3100 TS2 CC1). It is shown in the net list and in the alert before the net.
  - **Before the net.** A hand-tuned radio: "You tune it to 442.100 D-STAR (REF030 C)". An IC-705 with CAT tunes
    itself and switches to D-STAR (CI-V mode 0x17), and back after; "You set the rest on the radio". The station
    never links a reflector, picks a room or DG-ID, or selects a talkgroup.
  - **When something is wrong.** "can't decode D-STAR": the radio's type has no D-STAR (Radio type, or another
    radio). No digital nets found: the type is *Other (any)* or was worked out as FM. Noise and no text: the radio is
    not decoding (its mode, DG-ID, talkgroup or color code), or the cable is on a data jack.
  - **Not yet tried on the air** (2026-11-28): an IC-705's USB audio carrying decoded D-STAR speech; a D-STAR or
    Fusion handheld as a station radio; a real Find nets search for digital voice nets. The rules above are covered
    by tests (`tests/test_fit.py`, `tests/test_netfind.py`, `tests/test_radios.py`, `tests/test_schedule.py`,
    `tests/test_cat.py`).
- **Find nets around the world** (owner 2026-11-14): in Nets → Find nets, **What you can hear around the world today**
  lists, for your antenna, height, power and today's solar flux, each part of the world (Japan, China, Russia,
  Europe, South America, Antarctica, the Pacific…) with the bands and the hours (your time) you hear it at least 60%
  of the time, worked out with no search and no cost. **Also search worldwide** adds a search for DX, international,
  national-society, maritime, Antarctic / expedition and IARU emergency nets in exactly those regions, bands and
  hours, and keeps a net only when you hear it at least half the time when it next meets; the others are listed under
  "left out" with their figure. Long paths are worked out hop by hop (each hop's own sun, the weakest hop's highest
  usable frequency, daytime and auroral absorption, and the long path round the other side). HF distance for the
  regional search can now be set up to 20,000 km.
- **How you hear the radio** follows Radios → **Audio from**: a cable in a handheld's speaker / earphone jack turns
  the radio's speaker off, so turn on Windows Sound → Recording → that input → Properties → Listen → **Listen to this
  device**; a data jack (FTM-150R DATA) or a USB radio (IC-705) leaves the radio's speaker on.
- **Nets on each radio**: each radio's column opens with its own nets: the one on the air and the next one
  (**N more today** / **Next 2 days** opens more, **This week…** opens Nets for that radio), each with its time,
  frequency and state (**on the air**, **You tune**, **Clash**, **Can't hear**, **not recorded** when it loses a clash).
  **Drag a net onto another radio's column** (a computer with a mouse): while dragging, every column says what would
  happen there (Records / You tune / Clash / Can't hear; a Winlink-only radio takes none), and on the drop you choose
  **Every time** or **Just Tue Nov 10** (that date only; the next time it is back on its own radio). **Undo** on the
  note that follows; when the radio can't hear it, the note offers to switch its antenna. Without a mouse (a phone),
  click a net in the column: the same menu moves it every time or just that date, or opens it in Nets. The same
  menu has **Skip today** (or Skip Mon Nov 16): that date only is not listened to, recorded or alerted, and a net on
  the air stops at once (the radio goes to the next net); **Don't skip today** takes it back. Above the
  columns, a red line counts the nets that can't be recorded (no radio, or the radio can't hear them).
- **HF scan** (a radio the station tunes by CAT, with its HF antenna on): **Scan Off / On / Auto** on the radio's
  card. **On** scans in the gaps between nets; **Auto** also scans while a scheduled net has been quiet for 3
  minutes. A net always comes first (scanning stops 5 minutes before one starts). Each pass picks a band open at this
  hour (night 80/40/160 m, morning 40/80/20, midday 20/17/15/40/12/10, late afternoon 20/40/17/15, evening 40/80/160/20)
  among the bands the antenna works on (**Inverted V…** on the card: its name and bands), tries frequencies
  remembered for this hour first, then sweeps the band's phone segment — cut to your license class's phone
  privileges (Settings → Einstein & AI → Station agent → license class; a General scans 3.800–4.000, 7.175–7.300, 14.225–14.350,
  21.275–21.450, and all of 160/17/12 m and 28.300–28.850) — in 3 kHz steps reading the S-meter, parks on
  anything about 2 S-units over the noise for 30 s, and stays while speech is transcribed there (until 2 minutes
  quiet). **A signal with no words is left at once** (2026-11-30): a data mode, a digital voice or a carrier can be
  strong and clear and still give nothing to write down, so after 20 seconds of signal with no words the scan moves
  to the next frequency without waiting for the signal to end, says so on the card ("a signal with no words
  (data?); skipped for 30 min"), and does not try that frequency (within 4 kHz) again for 30 minutes. Where a
  conversation was already heard, it takes a minute of wordless signal, since a weak station's overs give no words
  either; that frequency is not skipped. **Find another ›** on the scan line (shown while the scan is parked on a
  signal or a conversation) leaves that frequency and goes on to the next one: what was recorded stays in the log,
  the spot stays remembered, and the frequency is not tried again for 30 minutes. Frequencies with conversations are **remembered** (hours, days, count, calls heard; Pin or Hide them) in
  `data\scan_spots.json`. The scan has its own two-sided card (**Help → HF scan**, the link in the scan box, or
  `/help/scan`; `docs/HAM_Sidekick_HF_Scan_Quick_Reference_Card.pdf`). Turning the dial yourself pauses the scan for 30 minutes; when it stops, the radio goes
  back to where it was. Receive only: the only CAT commands are frequency, mode and the S-meter read.
- **Einstein, the station agent (Draft mode)**: an optional AI operator's assistant. Its own two-sided card (using it; its card, sending, set up) opens from **Help → Einstein, the AI assistant**, **Settings → Einstein & AI → Station agent → Einstein card**, from **Card** on Einstein's card, or at `/help/sidekick`; the PDF is `docs/HAM_Sidekick_Assistant_Quick_Reference_Card.pdf`. Its on-air name is yours to
  choose (**Settings → Einstein & AI → Station agent → On-air name**, default **Einstein**); a name that is a phonetic-alphabet word
  (Echo, Victor…), a number or a procedure word (Portable, Mobile, Break, Over) is refused, because it is said right
  after the call and listeners would hear it as part of the call. **Off by default**: the operator turns it on in
  **Settings → Einstein & AI → Station agent → Enable the station agent**; then each radio's card has an Off / Draft switch, also Off
  until chosen. Switch it to **Draft** on a radio's card: after each transmission (once the frequency has been quiet
  1.2 s) it decides whether your station should speak and drafts exactly what it would say and how long it would
  wait, shown at the top of that radio's column; **What would you say now?** asks on demand, 👍/👎 rates a draft,
  **▶ Hear it** plays the draft in Einstein's voice in your browser. Draft never transmits; only **Send** (below), on a
  radio whose Transmit switch you turned on, says anything on the air.
  - **Its turn, read by the station.** Like an operator on a net, Einstein has a turn only when net control opens
    check-ins to a station like yours, when someone calls it by call or name, or when it holds an answer and the floor
    opens. Outside those the station drafts "silent" itself, at once, without asking a model; when it asks, the model
    is offered only the moves that turn allows (replays of four real nets: the quick model, offered every move, tried
    to check in on 29 turns of one roll call).
  - **Chat & prepared…** (the link on Einstein's card) opens a window with four tabs:
    - **Chat**: ask Grok anything, privately; nothing in the chat is transmitted. It is told this radio's frequency,
      band and your license privileges, the net on now (net control, who checked in with names and towns, traffic,
      regulars not heard yet), the last transmissions heard, the last session of the same net, Einstein's Library and,
      when you name two of your Sites, the terrain path between them. Tick **Think** for analysis (the thinking model,
      up to a minute). Ask it for words to say and it writes them for the air, checked against Part 97: **▶ Hear**
      them, then **Save to Prepared**.
    - **Prepared**: words ready to say. **New talk…** writes a training topic from the Library (a minute or two),
      split into parts that each fit one transmission and end "Back to net control" with your call. Read it, edit it,
      **▶ Hear** it (on this PC only), then **Approve these words** (an edit un-approves). With the radio on **Send**,
      **Send now** says one part after the countdown, or **Arm on this radio** and on the net say "Einstein, present
      the topic", then "continue" for each next part: Einstein says exactly the approved words.
    - **Library**: what Einstein reads: this station's manual and cards, plus your files, notes and web pages (kept on
      this PC only). **Search** shows what it would find for a question.
    - **Sites**: your EOC, shelters, repeaters, gateways, one a line: `Name | lat, lon | antenna height | note`.
  - **Send (says it on the air)**: a radio whose **Transmit** switch is on (Radios… → Transmit; off by default) gets a
    third position on its Einstein switch, **Send**. A draft that would speak (and passed every check) is shown with
    **Sending in 3… Stop (Esc)**; the voice clip is made during the countdown. It is sent only while you are at the
    station: the dashboard must have seen your keyboard or mouse in the last 3 minutes (otherwise the card says
    "You are not at the station: Draft only"); Part 97 needs the control operator at the control point for a voice
    station that answers people. At key-up it checks again: still present, nobody transmitting (carrier, or the voice
    gate on HF), nothing new heard on that radio since the draft, the frequency known. PTT goes through the radio's
    transmitter (its time limit is the watchdog), with a short lead before the voice and a tail after it. **Esc, the
    Stop button or any click on the dashboard drops PTT at once.** The voice is your chosen Grok voice, or this PC's
    own Windows voice when there is no key or no internet. A transmission that was stopped, held or cut off does not
    count as said (the ID clock, the disclosure and check-ins move on only on a real send). **What would you say
    now?** never sends. Every send is logged in `data\agent_sends.jsonl`. Before a net: a test into a dummy load
    (Radios… → Transmit test).
  - **Who net control called** (2026-11-12, from a review of real nets where all three drafts that would have spoken
    were wrong turns): the station reads the calling sentence and the one before it (and the transmission before,
    when the call opens a transmission under 10 s after it). It does not check in when the call is for another kind of
    station ("Any station holding traffic, traffic only. Check in now."; maritime or mobiles only; members; EOCs),
    when net control says check-ins come later ("Before I start taking check-ins…"), or when only "Please call now."
    was heard and the start of the call was lost. **Roll calls by place** ("Stations Colorado, check in now"): it
    checks in only when the place is in **Settings → Einstein & AI → Station agent → Your region**; with no region set it never
    answers one. A net named after its state is not a roll call. **Emergency or priority traffic** ("break break",
    "emergency traffic") silences it on every net, flagged or not. In the net's own settings (Nets → the net →
    **Einstein on this net**) a members-, mobiles- or traffic-only net can be set to **never check in**.
  - **Checked in, by what it hears**: when net control logs your call ("W9XYZ, thank you, you're in the log") or
    your own call is heard checking in (you on the air yourself, heard on another receiver), the radio counts as
    checked in to this net, even if the next station keys at once. Net control's "thank you" is not a question:
    Einstein does not answer it. Your own transmission is never a call to answer.
  - **The card**: a **YOUR TURN** chip says where things stand (Check-ins open to you / CALLED: what was said /
    Answer ready / Checked in ✓ time and how / Listening: why not), with **I checked in myself** (or **Not checked
    in**), **Mute for this net** and **What would you say now?**. The last draft that would have spoken stays in
    view with its age and 👍/👎; the silent ones are counted, with the latest reason.
  - **No xAI key, or no internet**: the card says so in an amber band ("Offline rules: no xAI key on this PC…" with
    **Add a key**, or "Offline rules: xAI not reachable…"), and Einstein keeps taking its turns with the offline
    rules below: it checks in when check-ins are open to it and acknowledges a call ("your control operator will
    answer you personally"); it cannot answer questions or think. Nothing waits for the network. With a key, the
    station checks every 2 minutes that xAI answers (one free request, the model list), so the card says "not
    reachable" before a turn needs it. **▶ Hear it** without a key or internet uses this computer's own voice
    (the browser's), heard only there.
  - **Two speeds.** The **model** (Grok 4.20 fast by default: measured 1.0 s median on real nets) decides the turn:
    check-ins, acknowledgements, short answers. A question that needs thinking gets a short "copy your question, working on
    it, I'll report back" and goes to the **thinking model** (Grok 4.5 by default) while the net carries on. When the
    answer is ready Einstein waits for its place: when net control next asks for comments, questions or further
    business it says "This is W9XYZ Einstein, I have a response ready for the earlier inquiry from K7ABC"; told to go
    ahead, it reads the prepared answer word for word (the code puts the prepared words in; at most 70 words, checked
    against the FCC rules before it is ever offered). Outside a net it offers the answer once the frequency is open
    after the station that asked. Up to three questions are worked on at once and answered in the order asked (the card shows the next ones);
    if the thinking fails it says so at the next opening and that you will follow up. **Outside a net** (a conversation) a
    ready answer is given at a pause, not announced: after 3.5 s of quiet, when a station turns it over, or when someone
    asks for it ("Einstein, what did you find?"): "This is W9XYZ Einstein, for K7ABC: …". The card shows the answer's state (working, ready, announced, failed).
  - **Offline it keeps working, nothing waits.** When the model cannot be reached (no internet, a timeout of 8 s)
    fixed rules write the draft at once: check in when net control opens check-ins to a station like yours (also at
    "next station, please" during open check-ins; not when the call is for maritime, mobile, city or county stations,
    EOCs or members), acknowledge when called by call or name ("your control operator will answer"), and announce
    and read an answer already prepared. The model is not tried again for 30 s to 5 minutes. Past 240 model calls an
    hour the rules draft too.
  - It remembers per radio, across a restart (`data\agent_state.json`), when it last identified, whether it has
    disclosed itself and checked in to the current net, and a prepared answer, so a restart mid-net never checks in
    twice. Local names (Settings → Local names) reach it repaired and explained, with the local and UTC time.
  - Every draft is checked in code against FCC Part 97 (the model cannot talk its way past them): your call at the
    end of each exchange and every 10 minutes, spoken in English or phonetics, never an SSID (97.119); on its first
    transmission in a contact it says it is an automated assistant and names you as control operator, and it never
    claims to be a person (97.113(a)(4)); no music, indecent language or codes (97.113(a)(4)); no business
    (97.113(a)(2),(3)); no relayed messages (97.115); silent during emergency or priority traffic unless net control
    calls it, and while anyone transmits (97.101); under about 30 seconds; inside your license class's phone
    privileges (97.301/97.305); and the answer steps (no "response ready" without one, the prepared words only). A
    draft that fails any check is shown struck through, **Would not send**, with the rule. Settings → Einstein & AI → Station agent
    holds the name, your first name, your check-in line, license class, the model, the thinking model and up to two
    models to compare on the same traffic. Drafts are kept in `data\agent_drafts.jsonl` (never committed).
  - **Replay a real net**: `python -m tools.sidekick_replay 20261110 --radio net --from 19:30 --to 20:30` (on the
    station; `--model rules` = the offline rules only; `--deep` also runs the thinking model) prints every draft it
    would have sent after the transmission it followed, every draft the checks stopped, and the model's latency.
- **Einstein's voice** (Settings → Einstein's voice): xAI text-to-speech, **heard only in your browser, never on a
  radio** — ▶ on each of xAI's voices plays the same audition (a check-in, "working on it", "I have a response ready",
  the answer); choose one and a speed (0.7–1.5), saved in the station's settings; **▶ Hear it** on a draft uses it.
  Your call is spoken letter by letter. Each clip is made once (xAI bills by characters) and kept in `data\tts\`;
  offline only the clips already made play.
- **Grok speech-to-text, compared** (Settings → Grok speech-to-text, off by default): on the radios you tick, each
  transmission's recording is also sent to xAI's speech-to-text as it is heard (your xAI key; hinted with your call,
  your local names and the net's name), and kept beside the station's own text (`data\grok_stt\<day>.jsonl`). The
  station's engine stays the transcriber. **Never queued**: a transmission heard while xAI is unreachable, while two
  requests are out, past the day's minutes (default 60) or longer than 2 minutes is skipped and counted. **Compare
  today** shows word errors and calls found for each engine against your corrections (human) and the accurate pass
  (large-v3), and each transmission side by side. A past net: `python -m tools.grok_compare 20261110 --radio net
  --from 21:00 --to 22:00 --limit 60`. The recordings leave the PC; xAI's price (2026-11-14) is $0.10 an hour of
  audio, and the minutes cap bounds the spend.
- **AI costs** (Settings → AI costs; `station/aicost.py`): what this station spends on xAI (and the optional Anthropic
  comparison). Every paid call (Einstein's drafts and chat, net summaries, Find nets, Grok speech-to-text, Einstein's
  voice) is kept in `data\ai_cost\<YYYY-MM>.jsonl`: today, the last 7 days and the month, by feature, and the last
  calls with their tokens, searches or audio. The cost is xAI's own figure from each answer when it gives one, else
  xAI's price list (marked *est*); a call with no known price is counted, not priced. Each station counts only its
  own calls; the bill in the xAI console is the true total.
  - **Monthly budget** (this station, optional): a header warning at 80%; at 100% the background features (net
    summaries, Grok speech-to-text, the voice's pre-made clips) stop until the 1st. What you start (Einstein replies,
    chat, Find nets) still runs.
  - **The account** (optional): with an xAI **management key** (xAI console → Settings → Management Keys, made for
    your team; paste it under AI costs) the station reads the account's **credit left** and **this month's spend
    from all stations** every 30 minutes, and warns in the header below your line (default $5). It only reads:
    credit is bought on xAI's billing page (**Buy credits**), never by the station. A management key can do more
    than read in the console, so keep it on one station.
  - **Out of credit**: when xAI refuses a request for want of credit, the header says so (with **Buy credits**)
    until a call goes through again.
- **Quiet HF nets**: on a radio the station tunes (CAT), when an HF or 6 m net has been silent for 3 minutes (nothing
  heard in the last 3, also after a net ends early) and another net is scheduled at the same time — a net that lost
  a clash included — the station switches to that one (it goes back only if everything else
  is quiet too). Each net remembers whether it was heard; a net **not heard 3 times in a row** is marked in its
  radio's column and in Nets, with **Remove** and **Keep it** (keeping starts the count again).
- **Nets today** (older layout, replaced by the columns above): a strip under the header lists, one line each, the nets still to come today and the one on the
  air (time, name, frequency, radio). The next one is highlighted; one on the air shows **on the air**, or
  **radio paused** when its radio is not recording. Tap a line to open it in Nets. Folded by default to the net on
  the air and the next one (**N more today** opens the rest, in a short scrolling list; **▾ Nets** folds the whole section to one line naming the net on the air or the next one, for more room for the log, and **▸ Nets** opens it again; each choice is remembered in
  that browser). A radio card's **Nets:** line names its next two nets and **N more…** opens the rest in Nets.
- **Pre-net alert**: 5 minutes before each net (per net, **Alert, minutes before**), a banner on that radio's column
  and a strip under the header on every open dashboard: "Tuesday Net starts in 5 min (19:00): set FTM-150R to
  146.940 MHz FM", with what is still open for that net. **Radio is set** (also logs the radio at that frequency and
  mode, like Change), **Remind me in 1 min**, **Skip this net** (a radio that listens only during nets then stays
  paused for it). If the radio is already logged on that frequency it asks nothing: one quiet green line,
  "radio already on 146.940 MHz FM, ready", with **OK** and **Skip this net** (2026-11-30). **No audio from the
  radio** is said in the alert whatever the frequency: when the radio's sound input is missing, or the station's
  silence watch finds the radio off, asleep or unplugged, the alert turns yellow, chimes once, and says what to
  check (power, volume, cable) with **Set level…** beside it, since a radio on the right frequency that gives no
  sound records nothing. A quiet frequency with the squelch closed is not "no audio". **A net put on a data radio**
  (Used for: Winlink / VARA) never asks for that radio to be retuned: the alert says the radio is a data radio, that
  the net is not recorded there, and to move the net to a voice radio in Nets. It
  stays up until 10 minutes after the start. A chime plays (🔔 on the banner or Settings mutes it, remembered per
  browser) and the tab title blinks. On the station PC itself (`http://localhost:8091`) **Settings → Allow
  notifications** also shows it as a Windows notification; browsers allow that only on localhost or https, so on a
  phone the banner shows while the page is open (and the chime needs one tap on the page first).
- **Urgent board** (emergency nets, and anything clearly urgent on any net: injury, fire, flood, missing person,
  medical, shelter, power, roads, resources): a red box pinned above the log of the radio it was heard on, one line
  each with its category, who reported it, when and where, and the people named. **Handled** clears it; **Show ›**
  jumps to the transmission. It never covers the log (**Hide** folds it).
- **Listening** (Nets → Schedule): per radio, **Listen only during scheduled nets**: the station resumes that radio 1 minute before each of its
  nets and pauses it 5 minutes after the net ends, so nothing between nets is recorded. The card says why it is
  paused ("Paused until Example County ARES Net at 20:00" or "Paused by you"). Pause and Resume still work; the next
  net start or end takes over again. Optionally, **when a net starts, log the radio at the net's frequency and
  mode** (you still tune the radio yourself; the retune warning stays). Kept across restarts in `data\operator.json`.
- **Nets and conversations** (the card for this: **Help → Record a conversation**, `docs/HAM_Sidekick_Conversation_Quick_Reference_Card.pdf`): each radio's log is split into nets/conversations (a new one starts after 15
  quiet minutes, when the radio's frequency changes, when a scheduled net starts, or after a net is closed), each with a header: the net's
  name from the schedule (or the kind of net heard), time span, frequency, how many transmissions and stations, and
  its own **Minutes** and **Winlink messages…** buttons. That builds an **ICS-309**
  Communications Log (every transmission: time, from = who is talking as above — yours, then stated, then net
  control, "?" when unknown —, to, what was said; 30 rows a page) and an **ICS-213**
  summary (stations heard, traffic and relays, and the net's minutes) for that net only, addressed to every callsign that took part
  (callsigns no callbook confirms start unticked; **Uncheck all / Check all / Only callbook-confirmed**, and add
  any callsign). Edit, then **Put in Winlink Express Outbox**; Winlink Express sends them the next time you
  connect. Close Winlink Express first: while it is open the dialog says so and the button stays off (checked
  every 2 seconds; it turns on as soon as Express is closed), and a refused write is logged. The station backs up
  Winlink's message list before each write. **Put them in the Outbox on** chooses where: this station's PC, or
  another Windows PC running the **Winlink helper** (listed with ready / Winlink Express open / not answering; the
  computer the browser runs on comes first, marked "this computer"; a choice of callsign account when it has
  several). The helper builds the forms from that PC's own Winlink Express and writes them there under the same
  rule; the window waits for its answer (written, or why not). Install it on that PC from the same window: **get
  the helper for this PC** downloads `install-winlink-helper.cmd` with this station's address inside (no
  administrator rights; Python 3.12 is installed for the user if missing; task "HAM Sidekick Winlink Helper" starts
  it at sign-in; log in `%LOCALAPPDATA%\HAM Sidekick Winlink Helper\helper.log`).
- **The end of a net** (`station/netclose.py`). **Net control closes it:** when net control says so on the air
  ("hearing none, we'll go ahead and close the net", "this net is now closed", "closing the net", "secure the net",
  "this concludes tonight's net", "returning the repeater to normal amateur use"; "QRT" and "N7XYZ clear" only from
  net control), the header shows **Closed 20:15** and "Net closed by N7XYZ at 20:15". Questions and plans are not a
  close ("before we close the net, any…?", "we'll close the net at 9"; "the net will close in 5 minutes" shows
  *closing soon*). **A goodbye to everyone** near the end also closes it ("thank you all for your participation",
  "I want you all to have a safe and wonderful evening", "good night everyone"): only within 10 minutes of the
  scheduled end or while it runs over, after 20 minutes of net, from net control (or a speaker not known to be
  someone else), and never one said to a single station ("thanks for checking in, Bob, have a good night"); the
  recording then goes on 5 minutes, not 2. Who counts: the schedule's net control; else the station that gave its call while opening the net
  or taking roll ("This is N7XYZ, roll call will begin now"; the header offers **Save N7XYZ as net control for
  <net>**); when nobody can tell who is talking (usual on FM: net control rarely says its call when closing), net
  control's closing words count after 5 minutes of net, inside the scheduled time (start to end + 5 min). The
  station keeps recording **2 more minutes** for the 73s and IDs (`close_tail_min`), then: the radio is **paused**
  if the station turned it on for this net (it was paused before the net, or it listens only during nets) and you
  have not pressed Pause or Resume since; a radio you had listening before the net keeps listening, and a
  conversation outside the schedule never pauses anything. The **final accurate pass starts at once** (no waiting
  for 5 quiet minutes), the minutes draft is refreshed, and what is heard afterwards starts a new conversation. When
  the pass is done the header offers **Winlink messages ready**: the ICS-309 and ICS-213 built from the accurate
  text, for you to review (nothing goes into the Outbox until you press Put in Outbox). **Keep listening** (during
  the 2 minutes) or **Not closed** (after) undoes it: the radio listens again if this paused it, the net runs to its
  scheduled end and the final pass runs later as usual. Without a close nothing changes: a net ends at its
  scheduled end + 5 minutes. **End net** (**End conversation** outside a net; on the header of the net or conversation going on, and on its radio's
  card) ends it yourself: an inline "End the net now? It stops recording on FTM-150R…" **End net** / **Cancel**,
  then no tail: recording stops (the radio is paused, as if you pressed Pause; its later nets still resume it),
  the final pass starts, and **Winlink messages ready** appears when it is done. `close_detect: false` turns the
  listening for closes off (End net stays). Kept in `data\netclose.json`.
- **One station, one call, across the net** (net-wide agreement). Whisper hears the same station several ways
  in one net ("KD7ABP" and "KD7ABD"), clips the prefix ("87QF"), or writes a call the transcript did not list.
  Every minute, for each net heard in the last 12 hours whose text changed (and once more when the final accurate
  text is in), the station weighs, for every call heard, the calls it could be: the other calls heard in the net
  one or two sound-alike letters away, and FCC licences that close. The evidence: an **Active FCC licence**; the
  licensee's **first name said with the call** (right after it, or in net control's reply that follows it
  directly: "Thank you, Bob"; never past the next other call; nicknames count: Bob = Robert, Wally = Wallace);
  **the town said** being the licence's city, or the licence being in your state; **earlier check-ins to this same
  net** (the history); how often it was heard. A call only changes when one reading clearly wins, and never: onto
  a call heard in the same transmission; between two calls each heard in its own check-in turn (unless they differ
  by one letter and one is no live licence); by more than one letter unless the name was said with the call, or a
  name and earlier check-ins agree; a live licence on "in your state" alone. One name moves one call only. A
  clipped call ("87QF", "he's 7QF": up to two leading characters lost) is completed only when exactly one Active
  licence in your state ends that way and its holder's first name is said with the call or in net control's direct
  reply, or it checked in to this net before; when two or more fit, the one of them heard in full in the same net
  is used ("7QH" with N7QH checked in earlier), otherwise it is left as heard, with the candidates.
  **On VHF/UHF, distance instead of state:** a 2 m or 70 cm net hears the stations in range, so with the ZIP
  centres installed (`python -m hamkit.zipgeo update`; the installer does it) a licence's mailing ZIP is measured
  from the station (`station_lat`/`station_lon`, else your 6-character grid in Settings, else your own licence's
  ZIP). A licence within 150 km scores as in range ("14 km away"), one beyond as "beyond VHF/UHF range". A
  clipped call goes to the clearly nearest licence (within 150 km, every other one at least 2.5× and 50 km
  farther), across a state line too; the nearest within 50 km needs no name, a farther one does. Two close
  licences stay as heard, each with its distance. On HF the state rule above applies. A mailing address is not
  always where the station is (a PO box, a visitor), so distance only ranks licences that fit what was heard.
  A licence more than 300 km away (Settings → VHF/UHF reach; raise it for a wider linked system) that nothing backs (heard in one transmission, the live and accurate passes
  did not read it alike, no name, town, earlier check-in or roster entry) is almost always a misreading (11-03:
  clean roll-call check-ins ran to 294 km on the linked system; past 400 km only 5 of 59 licences were read alike
  by both passes, against 58% of local stations). Being said once is not held against a call: a roll call hears
  most stations once. It stays in the text, shown faded and struck through, and is left out of the station
  counts, Stations heard, attendance and the Winlink messages. ✎ Fix puts it back if it was really there.
  **A far call one letter from a near one** is set aside the same way even when both passes read it alike or it was
  said twice (the same audio is misheard the same way: 2026-11-10, "W7XBD", 944 km, for W7XCD 8 km away), when a
  licence within 50 km is one rhyming letter from it; the one-rhyme licences within 150 km are offered next to it,
  nearest first ("W7XBD? W7XCD W7XGD W7XZD"), one click to look each up. It is never moved on its own: a visitor
  on a link can be one letter from a local call (2.2% of far calls are, measured), so you choose. A name, town,
  earlier check-in or roster entry for the far call still counts it.
  **A net's own reach:** an intertie or linked system carries stations far past one repeater (a statewide intertie,
  11-10: check-ins from two neighbouring states, 440-590 km). Set **Reach (km)** on that net (Schedule → edit the net); it
  replaces the station's VHF/UHF reach for that net only. A PO-box ZIP (2% of licences) has no centre of its own:
  its 3-digit postal region places it, but only to say *far* (beyond the reach + 200 km); nearer it stays unknown.
  A licence never heard needs a name, a town or a history
  behind it, and a call nothing supports stays as heard, marked *unverified*.
  **Confirmed or not.** Every call is marked: *confirmed* by an Active FCC licence, a current QRZ.com record or the
  roster, or *can't be confirmed* (a dashed chip with a "?", the reason in its tooltip and on its Stations heard
  card: "FCC: licence cancelled; not on QRZ.com"). An unconfirmed call is still counted. The station looks up on
  QRZ.com every call the FCC does not show Active (cached; "not found" remembered a week; nothing when offline or
  without a login, and the reason then says "not checked"). When QRZ answers with another call that lists the
  heard one as an alias, the heard call is that operator's old call and moves to the current one ("QRZ.com: KE7ABC
  is an earlier call of K7ABC"); on VHF/UHF only when the current licence is within reach (11-03 nets: 4 old calls
  moved, all within 124 km; 2 left as heard, their operators 877 and 1055 km away). The transmission keeps its heard text; its
  calls, Stations heard, attendance and minutes, and the Winlink ICS-309/213 use the agreed calls (tooltip: "heard
  KD7ABP, corrected: FCC: active; name Bob matches; licensed in IL"). Re-run a past day (stop the station first):
  `.\.venv\Scripts\python.exe -m tools.consensus 2026-11-03` (`--dry-run` only reports; running it again changes
  nothing). `consensus: false` in `station.yaml` turns it off.
- **Local names fixed after transcription** (never put in Whisper's prompt, which makes Whisper echo the prompt):
  `fixups:` in `config\vocab.yaml` (ARES heard as "Aries" — only when the sentence is about a net, members, the
  county…; "Windlink" -> Winlink; "nest control" -> net control) plus your own in `config\local.yaml` (same
  format: `- {heard: Springfeld, say: Springfield}`, optional `context:` regex) and the pairs the dashboard learns
  from your corrections (`data\fixups_learned.yaml`). The scheduled net's own name is repaired by sound when it
  clearly is that name ("Springfeld Country Aries net" -> "Springfield County ARES net"): put the name as net
  control says it in the schedule entry (`spoken: [Springfield County ARES net]`) or in `local.yaml`
  (`net_names: [...]`). The text shown, the minutes and the forms use the fixed text; the heard text is kept.
- **Accurate pass** (home network, optional), in two stages. As soon as each transmission's live text is done,
  the station sends its recording **with the ~25 s of the net before it** to the home server (Whisper large-v3) and
  puts a *provisional* accurate text beside the live text, a few seconds later. When the net has been quiet for
  2 minutes (`final_after_min`) it sends the **whole net** in 4-minute blocks (30 s of context each side) for the
  *final* accurate text, which replaces the provisional one. Whisper hears whole turns instead of 1–3 s pieces, so
  the final text gets far more right (see "How the accurate pass works" below). Anything missed (home server
  unreachable) is caught up 15 quiet minutes after the net; **Run now** on a net's header starts that at once (**Try now** when the home server was unreachable). The header shows what it is doing: how many are done, a progress bar
  and about how long is left, then **✓ Accurate text for all N**. Corrected transmissions show the new text,
  with the live text a click away. The Winlink window says the same thing: send now with the live text, or
  wait; when the pass finishes it offers **Load the accurate text** (the forms then use it). If the home server is
  unreachable the header says so and the station tries again every 2 minutes. The upload key goes in
  `config\secrets.env` as `EMCOMM_STT_KEY=…` (kept across updates, never in git). Transmissions from before
  yesterday (no longer in memory) can be run by id: `POST /api/accurate {"ids": ["…"]}` (up to 50; loaded from
  the history index, kept off the live feed).
  **Without the home server** (any other operator's station, another network, no internet at all) the same pass
  runs **on the station PC itself**, on its spare compute, when the installer's benchmark says the PC can do it
  (see "The accurate pass on this PC" below). The header and the transcript's tooltip say where each text was
  made, e.g. *whisper-large-v3-int8-ov@GPU (this PC)*.
- **Test transcription…** (on each radio card): someone reads a fixed text over the air; **Score** shows how
  many words the live text and the accurate pass got wrong (0% = all right) and keeps a history, so a change
  to the radio, the cable or the settings can be judged by a number (`data\tests.jsonl`).
- **Help** (top right): opens the reference cards in a new tab (`/help`, from `station/static/card.html`); the bar at
  the top of each card reaches the other five (Einstein, recording a conversation, radio chat and files, the band plan,
  ad hoc channels). Print a card double-sided on letter paper (flip on the long edge) and keep it by the radio.
  **Business card ↗** at the end of that bar (needs the internet) opens the business card to hand out, kept in the
  Church of Jesus Christ EMCOMM project so both projects share one card: HAM Sidekick Station on one side, Church of
  Jesus Christ EMCOMM on the other, each with a QR code to its page, 10 per sheet on Avery 5371 (print two-sided at
  Actual size, flip on the long edge; its page has an alignment test and nudge boxes).
- **Settings** (top right), in tabs (it opens on the tab you used last; the links in the dashboard's notices open
  their own tab):
  - **Station**: your callsign, name and grid square, and optionally the station's **coordinates** (latitude and
    longitude: typed as 39.8017, -89.6437 or 39 48.10 N; or **Use this PC's location**, which asks Windows; or **From
    Winlink Express**, which reads the position it reports, or its grid square, from its settings on this PC). When
    set they are the station's position for every distance and "near here" (stations heard, nets, repeaters,
    Winlink gateways, alerts, the weather), in place of the middle of the grid square. An empty grid square is
    filled in from them; one that does not contain them is refused. They are never transmitted (other stations get
    the grid square), an outside service such as the forecast gets them rounded to about 1 km, and they stay on
    this PC; **Display** (colours, 12- or 24-hour clock: this browser only).
  - **Nets**: **Net alerts** (the chime, and notifications on the station PC); **VHF/UHF reach, km** (300 by
    default: calls licensed farther away that nothing else confirms are not counted; raise it for a linked repeater
    system); the **AI net summary**; **Learned fixes** (your ✎ Fix corrections); **Local names**.
  - **Winlink**: which Winlink Express folder (found automatically: `C:\RMS Express` and any other install) and
    which callsign account sends.
  - **Einstein & AI**: the xAI key, the **Station agent** (Einstein), **Einstein's voice**, **Grok speech-to-text**.
  - **AI costs**, **This PC** (full speed and screen on, how many weeks of recordings and history to keep, what the
    station changes on this PC) and **Share** (settings with another station).

  Each section says how it saves: **Save below** (the Save bar at the bottom, which names what you changed and marks
  its tab with a dot; a field it refuses is marked in red beside it), **Save below, or its own button**, or **changes at once**.
  Closing with unsaved changes asks first. The long explanations are behind **Why?** and **How it works**.

Which radios exist (and their sound inputs) and the first nets are set in `C:\HAM-Sidekick-Station\config\station.yaml` (every option is explained in
`config\station.example.yaml`). After editing it, restart the station: Task Scheduler → **HAM Sidekick Station** →
End, then Run (or sign out and back in; after End it also comes back by itself within 2 minutes). Everything heard is kept in `data\logs\<date>.jsonl` and
`data\recordings\<date>\`; the nets' history, minutes and search index in `data\history.db` (rebuilt from the logs if
deleted, except your edits to the minutes); problems are written to `data\station.log`.

Handy commands (PowerShell, from `C:\HAM-Sidekick-Station`):
```powershell
.\.venv\Scripts\python.exe capture\recorder.py --list-devices      # find your radio's input
.\.venv\Scripts\python.exe capture\test_capture.py 30              # 30-second test: levels per second
.\.venv\Scripts\python.exe -m hamkit.fcc lookup W9XYZ K7ABC         # FCC callbook
.\.venv\Scripts\python.exe -m hamkit.dxcc lookup EA8AB JA1XYZ       # country of any callsign
.\.venv\Scripts\python.exe tools\pick_engine.py                    # re-measure after a hardware/driver change
```

