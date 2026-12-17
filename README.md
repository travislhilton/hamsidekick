# HAM Sidekick Station

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Operator walkthrough](https://github.com/travislhilton/hamsidekick/actions/workflows/operator-walkthrough.yml/badge.svg)](https://github.com/travislhilton/hamsidekick/actions/workflows/operator-walkthrough.yml)
![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4.svg)

**Live speech-to-text for amateur radio voice nets, and keyboard chat and file exchange over the radio (VARA, ARDOP), on a Windows PC connected to one or more radios.** It works with no internet once installed.

> **An independent volunteer project** (MIT License), offered freely to any amateur radio club, ARES (Amateur Radio Emergency Service) group or EOC (Emergency Operations Center) that can use it. A companion to the [Church of Jesus Christ EMCOMM forms](https://github.com/travislhilton/church-emcomm-wnlk-forms): the station writes the net's ICS (Incident Command System) 309 and 213 messages for Winlink, and can read an EOC's situation report out on a voice net. Machine transcription: the operator reviews everything before it is sent.

**[Download the ZIP](https://github.com/travislhilton/hamsidekick/archive/refs/heads/master.zip)** · [Install](#install) · [Quick Reference Card](#quick-reference-card) · [Manual](docs/MANUAL.md) · [Report a problem](https://github.com/travislhilton/hamsidekick/issues/new)

## Contents

- [What it does](#what-it-does)
- [Find your role](#find-your-role)
- [Which computer can I use?](#which-computer-can-i-use) · [How many radios?](#how-many-radios-the-recommended-station) · [Requirements](#requirements)
- [Download](#download) · [Install](#install) · [After installing](#after-installing--what-to-do)
- [Running a net](#running-a-net) · [Chat and files over the radio](#chat-and-files-over-the-radio-vara-ardop)
- [The home server (optional)](#the-home-server-optional) · [Quick Reference Card](#quick-reference-card)
- [When something looks wrong](#when-something-looks-wrong) · [Connecting a radio](#connecting-a-radio)
- [Incident read-out](#incident-read-out-situation-report-on-a-voice-net)
- [Your own settings stay on your PC](#your-own-settings-stay-on-your-pc) · [How long recordings are kept](#how-long-recordings-and-net-history-are-kept)
- [Documentation](#documentation) · [Status](#status) · [Support](#support-feedback-and-bug-reports) · [Contributing](#contributing--developing-this-project) · [License](#license) · [About](#about)

## What it does

HAM Sidekick Station listens to your radio and writes down every transmission a few seconds after the station unkeys. It shows who is talking, looks up every callsign in the FCC (Federal Communications Commission) database, explains Q-codes and prowords, coaches a newer operator through check-ins, relays and emergency traffic, and keeps each net's log, minutes and history. After the net it builds the **ICS-309** communications log and **ICS-213** summary for Winlink Express. A bigger home computer, when there is one, can re-read the net more accurately.

On a **data radio** the station is also a **radio chat and file station**: through the VARA modem you already use for Winlink, or through **ARDOP** (HF and FM; free, it comes with Winlink Express), it announces your call on a channel, lists the stations it hears, and lets you **chat by keyboard** and **send files** to any of them, radio to radio, with no internet, no Winlink server and no gateway in between.

| | |
|---|---|
| **Voice nets, written down** | Live text per transmission on several radios at once: FM, SSB, digital voice (D-STAR, Fusion, DMR from the radio's decoded audio) and Morse code. Who is talking, a license card for every callsign, stations heard, a net board, search across everything |
| **Help while the net runs** | A net schedule with a pre-net alert that says what to tune, a coach for relays and emergency traffic, an urgent box, Q-codes and prowords explained; minutes with attendance and action items afterwards |
| **Winlink** | The net's ICS-309 log and ICS-213 summary, checked by you, put in the Winlink Express Outbox on the station PC or on another PC |
| **Radio chat and files** | Over VARA HF / FM and ARDOP HF / FM: who is on the channel, delivery ticks, file progress and cancel on both ends, a link speed test, routes through digipeaters worked out by the station, stations taking turns on the frequency |
| **Einstein, the AI assistant** (optional, your own xAI key) | Drafts what your station could say on a voice net, and answers other stations over the radio at a call of its own. What it may transmit, and when, is decided by the station's code, rule by rule: [docs/PART97.md](docs/PART97.md) |
| **Your area** | The band plan for your license class and area, ad hoc channels, CHIRP files for a handheld, nets found near you, an offline map with marks you can send over the radio |
| **Between nets** | An HF scan that finds and writes down conversations; recording a contact outside any net |
| **For an EOC** | Reads a situation report from the companion EOC Message Center out on a voice net |
| **Anywhere in the room** | The dashboard opens on any phone, tablet or computer on the same network; a night mode keeps your night vision |

Every feature and how far it has been tested: [docs/STATUS.md](docs/STATUS.md).

## Find your role

| You are | Start here |
|---|---|
| Setting up a station PC for the first time | [Install](#install) — then [After installing — what to do](#after-installing--what-to-do) |
| An operator or net control logging a net | [Running a net](#running-a-net) and the [Quick Reference Card](#quick-reference-card) |
| Sending the net's log to an EOC or your ARES group | [After the net: Winlink messages](#after-the-net-winlink-messages) |
| Chatting or exchanging files with another station over the radio (VARA or ARDOP) | [Chat and files over the radio (VARA, ARDOP)](#chat-and-files-over-the-radio-vara-ardop) and the [radio chat card](#quick-reference-card) |
| Reading an EOC's situation report out on a voice net | [Incident read-out](#incident-read-out-situation-report-on-a-voice-net) |
| Deciding how many radios a station needs | [How many radios? The recommended station](#how-many-radios-the-recommended-station) |
| Connecting a radio (handheld, mobile, HF rig) | [Connecting a radio](#connecting-a-radio) |
| An instructor giving a class | [Quick Reference Card](#quick-reference-card) — print one per student |
| Something looks wrong | [When something looks wrong](#when-something-looks-wrong) |
| Every feature in detail | [The manual](docs/MANUAL.md) and the other [documentation](#documentation) |
| A developer | [Contributing](#contributing--developing-this-project) and [How it works inside](docs/TECHNICAL.md) |

## Which computer can I use?

| What you are doing | What you need |
|---|---|
| **Running the station** (it records and transcribes the radio) | **A Windows 10 or 11 PC**, 64-bit, about 8 GB free; a laptop works |
| Watching the log, fixing a line, reading the minutes | Any phone, tablet or computer with a browser, on the same Wi-Fi or Tailscale |
| Sending the net's messages by Winlink | The station PC with Winlink Express, or any Windows PC with Winlink Express and the small **Winlink helper** |

**Why Windows:** the station runs beside Winlink Express and VARA (the radio modem Winlink uses), which run only on Windows. Any other device joins by browser.

## How many radios? The recommended station

Keep it simple: **two radios on the PC**, each with its own sound interface.

| Radio | What it does | On the dashboard |
|---|---|---|
| **One digital radio** | Winlink **and** radio chat and files, on one radio. Set up both modems on it: **VARA** (shared with Winlink Express) and **ARDOP** beside it. While Winlink Express holds VARA for a session, chat still works over ARDOP; the two modems listen together and take turns transmitting. | **Used for: Data (Winlink / VARA)** |
| **One voice radio** | The voice nets: the station records and writes down the net on it, and Einstein (when you use it) listens and speaks there. | **Used for: Nets**, with your nets scheduled on it |
| *At an EOC:* **a third radio, voice only** | An operator's own radio for talking. It is **not connected to the PC**: nothing to set up, and it keeps working whatever the PC is doing. | none |

One radio alone also works (a voice radio for nets only, or a digital radio for Winlink and chat only), and more
radios can be added at any time. A second digital radio (one for Winlink, one for chat) is possible but rarely worth
the extra antenna, interface and second copy of VARA: start with one. How to connect each: [Connecting a radio](#connecting-a-radio);
the two modems: [Chat and files over the radio](#chat-and-files-over-the-radio-vara-ardop).

## Requirements

| Requirement | Notes |
|---|---|
| **Windows 10 or 11, 64-bit** | The station PC. About 8 GB free; a laptop works (keep it plugged in). Windows 11 on ARM (e.g. a VM on an Apple silicon Mac) works too: OpenVINO does not run there, so the installer picks faster-whisper on the CPU (small.en, about 0.4x real time in a VM; no words while someone is still talking) |
| **A sound input per radio** | A USB sound card or interface (Digirig, SignaLink, a data-jack cable) — never the one VARA or Winlink uses. An IC-705 on Wi-Fi uses Icom Remote Utility's virtual sound input |
| **Internet, the first time** | About 4 GB for the install. Afterwards the station works with none |
| **Winlink Express** | Only to send the net's messages by Winlink · [winlink.org](https://winlink.org) |
| **VARA HF or VARA FM** (optional) | Only for keyboard chat and files over the radio: the modem from [rosmodem.wordpress.com](https://rosmodem.wordpress.com), with the data radio's own sound interface and PTT (Digirig, SignaLink…). VARA's free version is limited in speed; a licence key (from its author) unlocks the full speed and digipeating. The other station needs HAM Sidekick Station for files; any VARA keyboard program can chat |
| **Intel or NVIDIA graphics** (optional) | Faster text with a current driver; the CPU works too. The installer measures this PC and picks |

## Download

| | Best for | Link |
|---|---|---|
| **ZIP package** (the installer is inside: `install\windows\install.cmd`) | Every station PC — the first install and every update | **[Download the ZIP](https://github.com/travislhilton/hamsidekick/archive/refs/heads/master.zip)** |
| **Quick Reference Card** (two sides, US Letter) | Keeping by the radio; handing out at a class | **[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Station_Quick_Reference_Card.pdf)** |
| **Business card** (two sides, Avery 5371, 10 per sheet) | Handing out: HAM Sidekick Station on one side, [Church of Jesus Christ EMCOMM](https://github.com/travislhilton/church-emcomm-wnlk-forms) on the other, each with a QR code to its page | **[Open the card page](https://travislhilton.github.io/church-emcomm-wnlk-forms/training/handouts/business-card-avery-5371.html)** (print, alignment test, nudge) · [PDF](https://travislhilton.github.io/church-emcomm-wnlk-forms/training/handouts/pdf/Business_Cards_Avery_5371.pdf) |
| **Einstein card** (two sides, US Letter) | Using Einstein: its switch, its turns, chat and prepared talks, sending, set up | **[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Assistant_Quick_Reference_Card.pdf)** |
| **Conversation card** (two sides, US Letter) | Recording a contact outside a net and finding it afterwards | **[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Conversation_Quick_Reference_Card.pdf)** |
| **Radio chat card** (two sides, US Letter) | Keyboard chat and file transfer over VARA and ARDOP: one modem per data radio, connect, files, taking turns with Winlink Express | **[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_VARA_Quick_Reference_Card.pdf)** |
| **Band plan card** (two sides, US Letter) | Finding your area's band plans and EMCOMM plans, and reading the consolidated band plan | **[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Band_Plan_Quick_Reference_Card.pdf)** |
| **Ad hoc channels card** (two sides, US Letter) | Where ad hoc VARA FM and FM voice may go on 2 m / 1.25 m / 70 cm; reserving, naming (a name and an 8-character radio alias), sharing and programming your channels with CHIRP | **[Open the PDF](docs/HAM_Sidekick_Ad_Hoc_Channels_Quick_Reference_Card.pdf)** |
| **Digital voice card** (two sides, US Letter) | Recording D-STAR, Fusion (C4FM) and DMR nets: the radio type, taking the decoded speech from the speaker jack or USB audio, finding and adding digital nets, what you set on the radio | **[Open the PDF](docs/HAM_Sidekick_Digital_Voice_Quick_Reference_Card.pdf)** |
| **HF scan card** (two sides, US Letter) | Finding conversations on the HF phone bands between nets: what the scan needs, Off / On / Auto, what one pass does, reading the scan line, Find another, remembered frequencies | **[Open the PDF](docs/HAM_Sidekick_HF_Scan_Quick_Reference_Card.pdf)** |

The same ZIP is on this page under the green **Code** button → **Download ZIP**.

---

## Install

1. **Download** the [ZIP package](https://github.com/travislhilton/hamsidekick/archive/refs/heads/master.zip) and save it anywhere.
2. **Unblock** — right-click the ZIP → Properties → tick **Unblock** → OK *(skip it if there is no Unblock box)*.
3. **Extract** — right-click the ZIP → **Extract All** → Extract.
4. **Run the installer** — in the extracted folder open `install` → `windows` and double-click **`install.cmd`**. Press **Yes** when Windows asks for administrator rights. If Windows shows "Windows protected your PC", click **More info** → **Run anyway**.
5. **Type your callsign** when asked. Press **Enter** to skip the QRZ.com question if you don't use QRZ (you can add it later).
6. **Keep the PC plugged in and leave it alone while it measures.** The installer measures how fast this PC transcribes, with the screen held on (a laptop with its screen off runs several times slower and would get a slower setup).
7. **Choose when the station may change your power settings** (it asks once; press **Enter** for the recommended choice). While it transcribes, the station keeps the screen on and switches to its own **HAM Sidekick Station** power plan at Best performance, then puts your own plan back. Settings → *Full speed and screen on* changes it later.
8. **Wait for `== Done`.** The first install downloads about 4 GB (Python packages, Whisper speech models, the FCC license database) and takes 10–30 minutes. It ends with **This PC**: anything in your power settings that would slow the station (on battery, power-saving mode, hibernate, an old graphics driver, a quiet fan profile), each with its fix. Then it lists the sound inputs this PC can record from: note your radio's.

**Maps:** the installer also puts GDAL (the map builder, about 50 MB) in the station's Python. Once the grid square
is set, the station builds an offline map of the counties around it by itself (needs 6 GB free) and shows it, and
maps sent over the radio, under **🗺 Map** on the dashboard: [docs/MAPS.md](docs/MAPS.md). QGIS is no longer used;
an older install's QGIS can be uninstalled.

**Internet is needed for the first install only.** The station itself works with none.

**To update:** download the ZIP again and run `install.cmd` again. Everything you set is kept: radios, net schedule,
settings, local names, learned fixes, keys, QRZ login, logs and history (they live in `data\` and the station's own
config files, which an update never overwrites). The earlier speed measurement is kept too; `install.cmd -Remeasure`
or **Settings → This PC → Measure this PC again** measures again (after new graphics drivers or a new PC).

### What the installer does

`install/windows/install.ps1`, safe to re-run. Nothing needs to be installed beforehand:
- checks the PC first (64-bit Windows 10/11, about 8 GB free, internet for the first install) and says what is missing;
- installs the Microsoft Visual C++ runtime if it is missing (OpenVINO, PyTorch and faster-whisper need it);
- installs Python 3.12 for all users (winget, or straight from python.org when winget is missing) and a private
  environment in `C:\HAM-Sidekick-Station\.venv` with every Python package the station uses;
- downloads four Whisper models in Intel OpenVINO format (three for the live text, Whisper large-v3 for the
  accurate pass; plus faster-whisper large-v3 on a PC with an NVIDIA card) and **benchmarks this PC** to choose the
  live engine (`tools/pick_engine.py` → `config/engine.yaml`): Intel graphics, NVIDIA (CUDA) or CPU;
- **measures what this PC can do for the accurate pass on its own** (`tools/pick_accurate.py` → `accurate:` in
  `config/engine.yaml`): each accurate model on each device (Intel GPU, CPU; NVIDIA; not the NPU, see below), then decides *both
  stages* (fast enough to follow every transmission), *final text only* (after each net) or *none*;
- downloads the FCC amateur license database and the world country file, and schedules a daily
  update (task "HAM Sidekick Callbook Update", 04:15, only when online);
- asks (once, optional) for a QRZ.com login: Enter skips it. It checks the login and says in plain words what the
  account gives (full records need QRZ's "XML Logbook Data" subscription; without it only names and countries; US
  callsigns are covered by the FCC database either way). The password goes to Windows Credential Manager;
- reports the graphics card and driver (Intel/NVIDIA graphics are used only with a current driver);
- keeps your settings (`config/station.yaml`, `config/engine.yaml`, `config/local.yaml`) across updates;
- starts the station at every sign-in (task "HAM Sidekick Station", which also brings it back within 2 minutes if it
  ever stops), puts a **HAM Sidekick Station** shortcut on the
  desktop, and opens port 8091 to your home network and Tailscale only;
- lists the audio inputs it can record from.

**On a laptop:** keep it plugged in, set the maker's performance profile to **Performance** (ASUS: MyASUS → Fan
Profile), turn off *Turn off my screen when I leave* (Settings → System → Power & battery → Presence sensing) and never
let it hibernate on mains power. Laptops with Modern Standby slow to about a fifth of their speed once the screen is
dark, so while the station transcribes it holds the screen on and switches to its own **HAM Sidekick Station** power plan,
then puts yours back. **Settings → This PC** shows what it changes and anything that slows this PC. The details:
[On a laptop](docs/MANUAL.md#on-a-laptop).


**Radio chat modems.** The installer says whether VARA and ARDOP are on the PC and asks once which you will use for
chat and files over the radio: VARA, ARDOP, both, or neither for now (`-Modems vara|ardop|both|none` answers it). VARA
is installed with its author's installer; ARDOP comes with Winlink Express, and the station makes its own copy of it
when you add an ARDOP modem (`-ArdopFrom <folder>` supplies `ARDOP_Win.exe` on a PC without Winlink Express).

**A data-only station.** `install.ps1 -DataOnly` installs a station for radio chat modems and Einstein only, for
example on the PC of a Winlink gateway: no speech models are downloaded, the radios' audio inputs are never opened, and
nothing is transcribed. The choice is remembered for later updates (`-DataOnly:$false` undoes it). A data-only
station keeps the PC from going to sleep and nothing more: the screen turns off by your own Windows power plan, and the
station never switches the PC to full speed.

**Looking at a station from another PC.** The dashboard opens in any browser on your network (`http://<station-name>:8091/`), and that is the way to watch or run a station from elsewhere. To see the station PC's own desktop (the modem windows, Winlink Express, a gateway program), use a remote viewer that shows **the desktop already on its screen** (RustDesk, VNC and the like), with its audio forwarding off. **Do not use Windows Remote Desktop**: it moves the desktop into a remote session where the PC's sound cards do not exist, so every modem on it (VARA, ARDOP, the station's and a gateway's alike) loses its sound card for as long as you are connected, and after you disconnect until someone signs in at the PC again (seen 2026-12-16 on a gateway PC: about four minutes off the air; switching audio redirection off did not prevent it).

**No good internet?** `install.ps1 -ModelsFrom D:\models` copies the Whisper models from a folder you already have (another station's `models` folder, a USB drive, a network share) instead of downloading about 2.6 GB.

**Start over without losing anything.** `tools\settings_bundle.ps1 -Backup <zip>` keeps your settings (net schedule, radios, Einstein,
local names, keys) in one file and `-Restore <zip>` puts them back; `tools\uninstall.ps1 -MoveAside` removes the program, its tasks and
shortcut but leaves your folder (with history and recordings) beside the new install. Run them in PowerShell **as administrator** from the
extracted ZIP, then run the installer again.

**Dashboards left open update themselves.** After an install restarts the station, every open dashboard reconnects,
sees the new version and reloads (with a window open or text typed it shows **Reload** and reloads once you are
done). Each open dashboard tells the station which version it runs: `http://<station>:8091/api/page` lists them.

---

## After installing — what to do

1. **Open the dashboard:** double-click **HAM Sidekick Station** on the desktop (or browse to `http://localhost:8091/`).
   The station starts by itself whenever you sign in to Windows.
2. **Add your radio:** **Radios…** at the top → **+ Add a radio** → a name, its **sound input**, where its audio comes
   from (*speaker / earphone jack or SSB*, or *FM data jack*), mode and frequency → **Save and restart the station**.
   An Icom IC-705: also choose its **CAT port** (computer control), so the station reads the frequency and tunes the
   radio for its nets. Details: [Connecting a radio](#connecting-a-radio).
3. **Set the level:** **Set level…** on the radio's card walks you through the radio's volume and squelch until the
   station hears it cleanly.
4. **Add your nets:** **Nets** → **+ Add a net**: name, radio, start, length, frequency, net control and how it
   repeats (every Tuesday, 1st and 3rd Sunday…). Five minutes before each one a yellow alert tells you what to set.
   A transmission counts as the net's only when the radio is on the net's frequency.
5. **Open it on your phone** (optional): **Open on phone** at the top → point the phone's camera at the code (same
   Wi-Fi as the PC, or Tailscale).
6. **Settings** (optional): your name, grid and Winlink Express account (for the Winlink messages), a QRZ.com login,
   your area's local names, and an xAI API key for **Einstein**, a station assistant that drafts what your station
   could say on the net and never transmits.
7. **Print the [Quick Reference Card](#quick-reference-card)** and keep it by the radio.

### After the net: Winlink messages

When net control closes the net (or you press **End net**) recording stops and the accurate pass re-reads the net.
Press **Winlink messages…** on the net's header: you get an **ICS-309** communications log and an **ICS-213**
summary, titled with the net's name. Check the To: list (stations the callbook can't confirm start unticked), read
and edit the messages, **close Winlink Express**, press **Put in Winlink Express Outbox**, then open Winlink Express
and connect. They go out with your next session.

**Winlink Express on another PC:** under **Put them in the Outbox on**, choose that PC instead of the station. Install
the Winlink helper there once: open the dashboard in a browser on that PC, Winlink messages… → **get the helper for
this PC**, and run the downloaded `install-winlink-helper.cmd` (no administrator rights; it gets its files from the
station, installs Python 3.12 for you if needed and starts at every sign-in). The helper asks the station for
messages every few seconds and writes them into that PC's Outbox, with Winlink Express closed there, as on the station.

## Running a net

**The screen.** The navy bar at the top is the station: your call, the net on the air, the clock (local and UTC),
**● Live text** (the speech engine is ready) and **● Home server** (where the better second reading is made, see
below), **Search everything**, and the buttons **Nets**, **Radios…**, **Settings**, **Open on phone**,
**Read-out**, **☾ Night** and **Help** (the reference cards: the station, Einstein, recording a conversation, radio chat and files, the band plan, ad hoc channels). Below it, one column per radio: its nets today, its
card (frequency, Signal and SNR meters, waterfall, **Change**, **Pause**, **Set level…**), and its log. On a phone
the radios are tabs.

**Before the net.** Five minutes before, a yellow alert says what to set ("set the FTM-150R to 146.940 MHz FM").
Tune the radio and press **Radio is set** (a radio with CAT tunes itself). A transmission counts as the net's only
when the radio is on the net's frequency, so if you retune, press **Change** on the card.

**During the net.** Each transmission appears a few seconds after the station unkeys: grey words while it is still
talking, then the text. The callsign at the start is **who is talking** (bold = they said it; ≈ grey = probably net
control; blank = not known: press **Who?**). Tap any callsign for its license card. **✎ Fix** corrects a line (the
minutes, search and Winlink messages use your text). **Coach** (a tab on the radio's card) says what to do when
someone asks for a relay or calls emergency traffic; a red **Urgent** box keeps anything urgent in view. **Stations
heard** lists every call with name and town. The **Net board** tab on each radio shows who is in (numbered), who to ask again, who has traffic,
regulars not heard yet, and when net control last said its call.

**After the net.** When net control closes the net (or you press **End net**), the station re-reads the whole net
for better text and drafts the **minutes** (attendance, announcements, action items, traffic). Then
[After the net: Winlink messages](#after-the-net-winlink-messages). Open the **Net board** tab (or the minutes' Attendance) and **review the check-ins**: ▶ listen, ✓ right,
✎ the right call, ✗ not in the net. About half the calls the station hears only once are mis-heard; your marks fix
the minutes and the Winlink messages.

**At night.** **☾ Night** (top right) turns the whole screen red on black to keep your night vision; press it again
for normal colours. **Settings → Display** chooses Automatic / Light / Dark / Night and a 24-hour or 12-hour clock
(per browser). The colours match the companion EMCOMM forms' EOC Message Center.

Every feature in detail: [the manual](docs/MANUAL.md).

## Chat and files over the radio (VARA, ARDOP)

Keyboard chat and file transfer between stations, radio to radio, through VARA or ARDOP (no internet, no Winlink server).
**ARDOP** (2026-12-16) is the second modem: ARDOP HF and ARDOP FM (with digipeaters), through the station's own copy of
the ARDOP TNC that comes with Winlink Express. A radio can have both modems: they listen together and take turns
transmitting, and the radio's chat has a **VARA | ARDOP** switch. What is different with ARDOP: [docs/ARDOP.md](docs/ARDOP.md).
The full detail is in [the manual](docs/MANUAL.md) (Radio chat and files) and the protocol in [docs/VARA.md](docs/VARA.md);
the [radio chat card](#quick-reference-card) has it on two printed sides. **Einstein on the air** (the AI assistant answering
other stations at a call of its own, and controlling your other stations from this one): [docs/EINSTEIN.md](docs/EINSTEIN.md).

**What you need.** A radio for data with its own sound interface and PTT (a Digirig, a SignaLink, an IC-705's USB),
and VARA FM (VHF/UHF) or VARA HF installed and set up for that radio, as for Winlink. Each station on the channel
uses its own call with an SSID (W9XYZ-7 here, K7ABC-8 there).

**Set it up once.**
1. **Radios…** → the radio → **Used for: Data (Winlink / VARA)**, with its **Transmit** switch on. Its column on the
   dashboard becomes its **VARA workspace**: the stations on the channel, the chat and the files, under the radio.
2. **Modem setup…** under the radio: VARA's TCP ports (8300 is Winlink Express's own VARA), your **call** for this
   modem, and its job: **Chat & files** (this station only), **Shared with Winlink Express** (they take turns: the
   station lets go while Express is open) or **Winlink Express only**. **Recommended: one digital radio for both.**
   Leave VARA **Shared with Winlink Express** and add an **ARDOP** modem on the same radio, so chat keeps working
   over ARDOP while Express holds VARA. (A second copy of VARA in its own folder, for example `C:\VARA FM 2` on
   ports 8310/8311, is for a station that does want one radio for Winlink and another for chat.)
3. Put both stations on the same frequency: **Band plan → Ad hoc VARA** lists the ranges open to you for data, and
   **Use** tunes the radio there.

**On the channel.**
- **Join the channel** announces your call and repeats it every 10 minutes (VARA HF 15) while you are at the
  dashboard. Stations heard are listed **● here**, **○ quiet** (grey) or **Earlier**. **Who's here?** asks every
  HAM Sidekick station on the frequency to announce itself within about a minute; how well you hear each one (▼ S/N)
  is updated from its announcement. Every link also says who each station hears: one heard only by the station you linked to is listed muted, *heard by W9XYZ-7*, with **Try via W9XYZ-7** under its Path. An Einstein is listed under its operator as *W9XYZ-14 🤖 Einstein · at
  W9XYZ-7*; the operator's own row carries no 🤖 (only *🤖 answers when away* when its Einstein also answers the
  operator's call).
- **Ask an Einstein station:** click its 🤖 row, then **⚡ Quick requests**, grouped: Help · Install on my station
  (its band plan, its net schedule) · My area (alerts, weather, nets, **ham repeaters** and **MeshCore repeaters** as a
  map) · On the air (HF conditions) · ★ Yours. A map file it sends goes on your **🗺 Map** ([docs/MAPS.md](docs/MAPS.md)).
- **Chat:** click a station, type, Enter. VARA links one station at a time, so each message waits its turn (**⏳ queued**,
  shown as such while the frequency is busy, for example with a file), goes out over a short link when the
  frequency is clear (**✓** sent, **✓✓** delivered), and the link is let go after 20 s of quiet. **Keep the link
  open** for a back-and-forth. Tick several stations, or **Select everyone here**, to send one message to each.
- **Send a file:** choose the station, **📎 Send a file…** (up to 5 MB). You are told about how long it will take
  before it goes. While it is on its way **both** stations show it in the chat and at the top of the panel: percent,
  size, transfer rate, time left and how long the frequency stays in use. **Cancel** works on either end; the other
  end's chat says who cancelled and how much had arrived, so a cancel is never mistaken for a link failure.
- **Receive a file:** nothing to press. It appears in the chat as a 📎 link and under **Files received**; on the
  station PC **Open** opens it (it asks first) and **Show in folder** shows where it was kept. Program files are
  given a `.blocked` ending and are never opened from the dashboard.
- **Test link speed** (in **Link tools** under the message box, 30 / 60 / 120 s, on demand): VARA starts slow and steps up as data flows,
  so the test measures the real speed reached and gives a table of **how long a 1 KB to 1 MB file would take** to
  that station. Check the frequency is clear first: the test uses it for that long.
- **Focus:** **⤢ Focus** gives the chat the whole window (Esc to go back); the messages scroll inside the
  conversation and the message box stays in view.
- **Routes and digipeaters (VARA FM, ARDOP FM):** the station works out how each station is reached: direct
  whenever that is good enough, otherwise through the digipeater it reached you by (or a relaying station that
  hears it), with one try the other way when a call gets no answer. **🛰 Route to …** (Link tools) shows the route
  and why, and lets you fix it. **Announce by** (the channel bar's Settings) sends your keep-alives direct and
  through up to three digipeaters, for operators on both sides of an obstruction. Details: the manual, *Routes and
  digipeaters*.

**When it transmits.** Only while you are at the dashboard (page open and in front, within the last 3 minutes),
with the radio's Transmit switch on and data privileges for your licence class at that frequency; the panel says
why when it will not. Everything is sent in the clear, as Part 97 requires: no encryption. The station sends its
call at the start of every link, after whatever it sends, and every 9 minutes on an open link.

**The rules.** How each transmission stays inside 47 CFR Part 97 (control, identification, automatic control, the AI
assistant, remote control), what is left to you as licensee and what is not settled: [docs/PART97.md](docs/PART97.md).

## The home server (optional)

A station works on its own. A **home server** (a Mac with Apple silicon on the same network or Tailscale, running
`transcribe/`) adds a better second reading of each transmission with a larger Whisper model: the **accurate pass**.
The top bar says where it is made:

| Top bar | What it means | What you do |
|---|---|---|
| **● Home server** (green) | The home server answers; each transmission gets better text within seconds | Nothing |
| **● Accurate on this PC** (amber) | The home server is not reachable; this PC makes the better text itself (after each net if it is not fast enough to follow every transmission) | Nothing; it goes back to the home server by itself |
| **● Home server offline** (amber) | The home server is not reachable and this PC cannot do the accurate pass: it waits | Nothing for the net; the text comes when the server is back |
| (none) | No home server set up, and this PC does not do it | Nothing: the live text is what you get |

**The live text never depends on the home server**: it is made on the station PC and carries on whether the server
is there or not. The station checks the server every minute; when it comes back, whatever waited is sent at once.
If the server goes away in the middle of a net, the rest of that net's work moves to this PC (or waits) without
holding up the live text. The Winlink messages use the best text there is: your corrections, then the accurate pass,
then the live text. Setting one up: [Home-network server](docs/TECHNICAL.md#home-network-server-optional).


## Quick Reference Card

Two sides on one sheet: **Install and Get Started** on the front, **Running a Net** on the back. Same layout as the
Church of Jesus Christ EMCOMM quick reference cards. Print it double-sided ("flip on long edge"), laminate it, and
keep it by the radio. Works in black and white.

**[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Station_Quick_Reference_Card.pdf)** ·
[view it on GitHub](https://github.com/travislhilton/hamsidekick/blob/master/docs/HAM_Sidekick_Station_Quick_Reference_Card.pdf) ·
on the station: **Help** (top right of the dashboard) opens the same card; the browser's Print prints it.

**Einstein card** (two sides: using Einstein, then its card, sending and set up):
**[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Assistant_Quick_Reference_Card.pdf)** ·
on the station: **Help → Einstein, the AI assistant**, **Settings → Einstein & AI → Station agent → Einstein card**, or **Card** on Einstein's card on a radio.

**Conversation card** (two sides: recording a contact outside any net, then finding and using it):
**[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Conversation_Quick_Reference_Card.pdf)** ·
on the station: **Help → Record a conversation**.

**Radio chat card** (two sides: setting up your VARA and ARDOP modems, the gateway-frequency setting and taking turns with Winlink Express; then the channel, chat, files and Einstein on the air):
**[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_VARA_Quick_Reference_Card.pdf)** ·
on the station: **Help → Radio chat and files**, or **Card** beside radio chat and files under a data radio.

**Band plan card** (two sides: finding the area's plans and keeping channels, then reading the band plan):
**[Open the PDF](https://cdn.jsdelivr.net/gh/travislhilton/hamsidekick@master/docs/HAM_Sidekick_Band_Plan_Quick_Reference_Card.pdf)** ·
on the station: **Help → Band plan for your area**, or **Card** in the Band plan window and on Nets → Plans.

**Ad hoc channels card** (two sides: where you may go ad hoc on 2 m, 1.25 m and 70 cm; then reserving, naming, sharing over a file or VARA, and putting the channels in a radio with CHIRP):
**[Open the PDF](docs/HAM_Sidekick_Ad_Hoc_Channels_Quick_Reference_Card.pdf)** ·
on the station: **Help → Ad hoc channels**, or **Ad hoc channels card** in the band plan's Ad hoc tabs.

**Digital voice card** (two sides: setting up a D-STAR, Fusion or DMR radio and its audio; then finding, adding and running digital voice nets, and what to do when something is wrong):
**[Open the PDF](docs/HAM_Sidekick_Digital_Voice_Quick_Reference_Card.pdf)** ·
on the station: **Help → Digital voice**, or **Digital voice card** under Radio type in Radios….

**HF scan card** (two sides: what the scan needs and switching it on; then reading the scan line, Find another, remembered frequencies, and what to do when something looks wrong):
**[Open the PDF](docs/HAM_Sidekick_HF_Scan_Quick_Reference_Card.pdf)** ·
on the station: **Help → HF scan**, or **HF scan card** in the scan box (the antenna's name beside Scan).

The card's QR code opens this download page. A club handing out its own copy sets `download_url:` in
`config\station.yaml` and the card the station prints carries that address instead. To rebuild the PDF after
editing `station/static/card.html`: `python -m tools.build_ref_card` (needs Google Chrome; it fails when a side no
longer fits one page).

**Business card** (to hand out; kept in the Church of Jesus Christ EMCOMM project, so both projects share one card): HAM Sidekick Station on one side, Church of Jesus Christ EMCOMM on the other, each with a QR code to its page; 10 per sheet on **Avery 5371**. **[Open the card page](https://travislhilton.github.io/church-emcomm-wnlk-forms/training/handouts/business-card-avery-5371.html)** (Print, an alignment test and nudge boxes to line up your printer) · [PDF](https://travislhilton.github.io/church-emcomm-wnlk-forms/training/handouts/pdf/Business_Cards_Avery_5371.pdf): print two-sided at **Actual size**, flip on the long edge; try plain paper first. On the station: **Business card ↗** at the top of every Help card (needs the internet).

## When something looks wrong

| You see | Do this |
|---|---|
| No text at all | Is the radio **Paused** or **Stopped**? Does the Signal meter move? Does the squelch open on traffic? Run **Set level…** on its card |
| The same words for every transmission, or "The." over and over | The live engine is stuck: the station checks and reloads it while a dashboard is open. If it carries on, run **Test transcription…** on the card, or restart the station (sign out and back in) |
| "Its sound input … is not there" on a radio's card | The audio cable is unplugged, or (IC-705 on Wi-Fi) Icom Remote Utility is not running. **Choose its input…** picks another |
| The meter is red / shows nothing | Too loud: turn the radio's volume down. Nothing: check the cable and the radio's input in **Radios…** |
| The wrong net name on the log | Is the frequency on the radio's card what the radio is on? **Change** it |
| **● Home server offline** at the top | Nothing for the net: the live text carries on. See [The home server](#the-home-server-optional) |
| **🔒 Close Winlink Express first** in Winlink messages | Close Winlink Express; the button turns green (**✓ Put in Winlink Express Outbox**) within 2 seconds |
| The page won't open | Sign in to Windows on the station PC (the station starts at sign-in). A phone: same Wi-Fi or Tailscale |
| A slow-transcription warning | Plug the laptop in, wake the screen, check **Settings → This PC** |


## Connecting a radio

Each radio needs its receive audio on a PC sound input of its own (never the one a digital mode
such as VARA FM uses). Give that input a clear name in Windows (Windows 11: Settings → System → Sound → the input →
Rename; or `Win+R` → `mmsys.cpl` → Recording → the device → Properties), e.g. `NET-REC`: two identical adapters (one
for the net, one for Winlink) can then be told apart.

**Radios…** (top of the dashboard) adds, replaces or removes a radio: a name, its sound input (chosen from the inputs
plugged in), where its audio comes from (*speaker / earphone jack or SSB* = voice gate, squelch closed; *FM data
jack* = carrier gate, hiss always on), mode and frequency. Saving restarts the station (about 15 s, the page
reconnects). Once saved there, the list lives in `data\radios.json` and `station.yaml`'s `radios:` is no longer read
(delete the file to go back); meter and segmenting settings from `station.yaml` are kept per radio id. Inputs can change
under a running station (renamed in Windows Sound settings, re-plugged, a driver update that makes new ones): the
list in Radios… is always read fresh, a radio whose input comes back reconnects by itself within about a minute, and
a radio whose input is gone says what Windows did with it and offers **Choose its input…**. A radio with
nets cannot be removed until its nets move to another radio. Inputs are matched exact name first, so a radio on
"Digirig Lite" never opens "Digirig Lite NET-REC". Then use **Set level…** on its card.

**Transmit (PTT), set up but switched off.** Each radio in **Radios…** has a **Transmit (PTT)** section: how the
station would key the radio — **Sound card GPIO** (what VARA FM calls *RA-Board*: Digirig Lite, AIOC, CM108/CM119
interfaces, pin 3), or a serial **RTS / DTR** line on its own COM port (never the CAT port) — the **Audio out** the
transmitted voice goes to, and a **time limit** (5-180 s, default 60) after which the transmitter is let go whatever
happens. **Allow transmitting on this radio** is OFF by default; while it is off nothing can key the radio. Only Einstein's Send mode and the **Transmit test…** (into a dummy load) key it; also **Drive level**, **Lead** and **Tail**. A voice transmission
needs a control operator at the station (FCC 97.109) and your call sign (97.119). The GPIO is reached through
`hidapi` (installed with the station).

| Radio | Interface | Notes |
|---|---|---|
| A handheld (Baofeng, Wouxun KG-UV9PX+, …) | speaker/earphone jack → Digirig Lite or Mobile (USB) | Audio from: *speaker / earphone jack* (voice gate). The jack is very loud: Set level… step 1 finds the cleanest volume knob position. On all day: run it from a charger or battery eliminator — a flat battery shows as **the radio seems to be OFF** on its card. |
| Yaesu FTM-150R (VHF/UHF) | DATA jack (10-pin mini-DIN) → Masters DRA-50M (USB) | Set 45 DATA BAND = A-BAND FIX, tune band A to the net; leave 41 DUAL RECEIVE MODE (a priority scan) OFF. The DATA jack is unsquelched, so the recorder's **carrier gate** detects transmissions from the drop in hiss. Step by step: `docs/FTM-150R-SETUP.txt`. |
| Icom IC-705 (HF/VHF/UHF, Wi-Fi) | Icom **Remote Utility** (connected to the radio) → its virtual sound input `IC-705 (Icom Virtual Audio Driver)` | In `station.yaml`: `device: IC-705`, `gate: voice` (SSB has no carrier to detect). Remote Utility must be running and connected. **CAT** (optional, recommended): in **Radios…** choose the radio's **CAT port** — Remote Utility's virtual CI-V COM port on Wi-Fi, the radio's first COM port on USB (CI-V address A4). The card then shows the frequency read from the radio, **Change** tunes the radio, and each of its scheduled nets tunes it (any band) and puts it back after. |

## Incident read-out (situation report on a voice net)

The station can read an EOC's situation report on a voice net — from the companion EOC Message Center
(`GET http://<eoc>:8080/api/readout`) or a file carried by hand. The shared format is `contracts/emcomm-readout/`
(`emcomm-readout/1`, JSON Schema + example fixtures). Open **Read-out** in the dashboard header (or `/readout` on a phone):

1. **Get from the EOC** or **Load a file**. A document that carries injuries, deaths, missionary status or details
   about people is refused, not filtered: those are never read on an open frequency.
2. The facts and a voice script written by a fixed template (no AI): sections of about 30 seconds, numbers in words,
   the call sign at the end of each section, "This is an exercise" around each section during a drill.
3. **Approve**: by the Stake President or his delegate (stake and satellite EOCs) or the Area Authority or his
   delegate (area EOC). The approval binds to the report's fingerprint; a newer report with different facts needs a
   new approval and shows what changed.
4. **Read on the air**: a large-type card, one section at a time. The operator keys the radio and reads in their own
   voice; the station never keys a transmitter. Reading it is logged (`data/readouts.jsonl`) and noted in the minutes
   of the net that is on.

## Your own settings stay on your PC

Everything personal is kept in files the repository never contains (they are git-ignored and the installer
never overwrites them): your callsign, name and grid and the radios in `config\station.yaml`; your area, repeaters
and roster in `config\local.yaml`; the accurate-pass server's address in `station.yaml` (`accurate: urls:`) and its
key in `config\secrets.env`; your own **xAI API key** for Einstein, its voice and Grok speech-to-text (optional: **Settings → Einstein & AI → Station agent**,
paste it and **Save key**; **Test** asks xAI whether it works; the page only ever shows "set …abcd"; it is kept in
`config\secrets.env` as `XAI_API_KEY=…`, readable only by the station's user, SYSTEM and Administrators — create one at
console.x.ai → API Keys after adding a little credit under Billing; optionally an **Anthropic API key** the same way,
to compare Claude Haiku with Grok); the QRZ.com password in Windows Credential Manager; SSH public keys for remote
management in `deploy\windows\ssh-keys.txt`. The server keeps its settings in `~/.config/emcomm-stt/env`.

## How long recordings and net history are kept

**6 weeks by default; Settings → Keep recordings and net history for … weeks** (1–104; `keep_weeks:` in
`station.yaml` is the starting value, the dashboard's choice wins). A busy two-radio station records about 130 MB a
day. Every 6 hours (and 10 minutes after the station starts; never while a radio is receiving or transcribing) the
station deletes whole days older than that (`station/retention.py`): the recordings (`data\recordings\<day>`), the
day logs (`data\logs`), those days' nets, transmissions, who took part, minutes and items in the history database
(then compacted), voiceprints, the station agent's drafts and Grok comparisons. A net that started before the first day
kept goes whole. Shortening the time asks first and deletes about a minute after you save. It also keeps two
caches in check: a removed radio's leftover raw audio (over a day old) and OpenVINO's compiled models (over 3 GB, the
least recently used over 2 days old go; every re-measure adds about 1.8 GB), and cuts `data\station.log` to its last
2 MB at start once it passes 10 MB. **Never deleted:** settings, radios, the net schedule, local names, learned
fixes, keys and the callbook. Settings → This PC shows the disk used, the oldest day kept and the last cleanup.
`python -m station.retention --dry-run` lists what would go.

## Documentation

| Document | What is in it |
|---|---|
| [The manual](docs/MANUAL.md) | Every feature: the log, Who?, corrections, local names, search, the nets window, minutes, Winlink, the end of a net, HF scan, Einstein, the urgent board, radio chat and files |
| [Quick Reference Cards](#quick-reference-card) | Two printed sides each: the station, Einstein, conversations, radio chat, the band plan, ad hoc channels, digital voice, HF scan |
| [Einstein on the air](docs/EINSTEIN.md) | The AI assistant answering other stations at its own call, and controlling your other stations |
| [Part 97](docs/PART97.md) | Rule by rule, how each transmission stays inside 47 CFR Part 97 and what is left to you as licensee |
| [VARA](docs/VARA.md) · [ARDOP](docs/ARDOP.md) | The radio chat protocol and what is different between the two modems |
| [Signal reports](docs/SIGNAL.md) | Reading the signal figures beside each station and fixing a weak one |
| [Maps](docs/MAPS.md) | The offline area map and maps sent over the radio |
| [Connecting an FTM-150R](docs/FTM-150R-SETUP.txt) | Step by step, the data jack and its menu settings |
| [How it works inside](docs/TECHNICAL.md) · [Architecture](docs/ARCHITECTURE.md) | Segmenting, the accurate pass, the home server, modems, which settings live in which file |
| [Features and their state](docs/STATUS.md) | Every feature, when it was built and how far it has been tested |

## Status

Running on several stations: voice nets on VHF/UHF FM and HF SSB, Winlink messages after the net, and radio chat
and files over VARA FM and ARDOP FM, including links through digipeaters. Some features are built and unit-tested but
not yet tried on a real radio; each one says so in **[Features and their state](docs/STATUS.md)**, which lists every
feature with when it was built and how it was tested. The project changes often: update by running the installer
again ([Install](#install)).

## Support, feedback and bug reports

Found a problem, or have an idea? Anyone with a GitHub account can **[open an issue](https://github.com/travislhilton/hamsidekick/issues/new)**: say what you did, what you saw, the radio and interface, and the time of the transmission. Please don't post recordings of other operators' transmissions or their personal details.

## Contributing — developing this project

```bash
python3 -m venv .venv && .venv/bin/pip install -r transcribe/requirements.txt -r analyze/requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q
```
| Folder | What is in it |
|---|---|
| `station/` | The Windows station: recording, live transcription, the dashboard (`station/static/`), nets, Winlink messages, radio chat (VARA, ARDOP), Einstein |
| `hamkit/` | Amateur radio knowledge used everywhere: callsigns, the FCC database, bands, places, the glossary |
| `transcribe/`, `analyze/`, `db/` | The optional home server: the accurate pass, and the optional structuring and reports |
| `install/windows/` | The installer (`install.ps1`, safe to re-run) and the Winlink helper's installer |
| `tools/` | Benchmarks, the card builder, the operator walkthrough, backup and uninstall scripts |
| `tests/` | The test suite; `tests/operator/` follows the Quick Reference Cards step by step |
| `docs/` | The manual, the cards and the technical notes: see [Documentation](#documentation) |

Before you send a change:
- run the tests; a feature comes with a test, a row in [docs/STATUS.md](docs/STATUS.md) and, when it changes what or
  when the station transmits, its line in [docs/PART97.md](docs/PART97.md);
- keep personal details out: no real callsigns, names, addresses, keys or local frequencies in code, tests or docs.
  Examples use W9XYZ, K7ABC, N0CALL, and calls in tests are ones checked unassigned in the FCC database;
- open a [pull request](https://github.com/travislhilton/hamsidekick/pulls), or an
  [issue](https://github.com/travislhilton/hamsidekick/issues/new) first for anything large.

Design: `docs/ARCHITECTURE.md`, including which settings live in which local config file. Your callsign,
server addresses, keys and logins go only in those files (`config/station.yaml`, `config/local.yaml`,
`config/secrets.env`, `capture/config.yaml`, `~/.config/emcomm-stt/env`); git ignores them.

## License

MIT — see [LICENSE](LICENSE). Use it, change it and share it, for your club, ARES group or EOC.

## About

HAM Sidekick Station was created as a volunteer contribution to the amateur radio and EMCOMM (emergency communications) community, in the same family as the [Church of Jesus Christ EMCOMM forms](https://github.com/travislhilton/church-emcomm-wnlk-forms). It is offered freely to any club, ARES group or EOC that can use it. It is an independent project, not an official product of any church, club or agency.

**Renamed 2026-11:** this project was called *HamNet Station* (repository `ham-net-speech-to-text`); the old address
redirects. Run the installer again on an existing PC: it moves the scheduled tasks, firewall rule and desktop shortcut
to the new names and keeps your folder (`C:\ham-net-speech-to-text`), settings, logs and recordings. A new PC installs
to `C:\HAM-Sidekick-Station`. The optional AI assistant's default on-air name is *Einstein* (it was *Sidekick* until
2026-11-21; the operator can choose another).
