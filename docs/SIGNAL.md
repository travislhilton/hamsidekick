# Signal reports: reading them and fixing a weak one

How to read the two coloured figures beside each station, how they compare with VARA FM's own Ping window, and what to do when one of them is not green.

## Reading the badge

Each station in a VARA channel's list carries a badge with two figures, for example `▼+14.9 ▲+15.9`.

| Part | What it is | Who measured it |
|---|---|---|
| **▼** first figure | **How well you hear them.** The signal-to-noise ratio (S/N), in dB, of their signal at your station. | Your VARA modem |
| **▲** second figure | **How well they hear you.** The S/N, in dB, of your signal at their station. | Their VARA modem. Their station sends it to yours by itself on every link |

S/N says how far the signal stands above the noise in the modem's passband. Higher is better. It is not the S-meter reading: a strong carrier with distorted audio has a poor S/N.

| Colour | S/N | What to expect |
|---|---|---|
| `▼+12.0` green | +10 dB and up | A solid link. VARA can use its faster speeds; files move well. |
| `▼+6.0` amber | +3 to +10 dB | It works, slower. Chat is fine; a large file takes a while. |
| `▼+1.0` red | below +3 dB | Marginal. Links may fail to come up or drop; expect retries. |
| `▲–` grey | not known | No link yet, or the other station does not send reports (a plain VARA terminal, or a HAM Sidekick older than 2026-11-30). |

> The colour bands are HAM Sidekick's own rule of thumb. We found no published table of S/N against colour for VARA, so do not read them as VARA's limits. The numbers themselves are VARA's.

The figures are from your **last link** with that station, not live: they update each time you exchange a message, a file or a link test. Hover the badge for the speeds, and for a note when a figure is more than a day old.

**Read the pair, not one figure.** A path is rarely the same both ways:

- **▼ good, ▲ poor**: you hear them well, they hear you badly. The problem is on *your transmit side* or *their receive side*.
- **▼ poor, ▲ good**: the other way round: *their transmit side* or *your receive side*.
- **Both poor**: most often the path itself (distance, terrain, antennas), or the two stations set differently (wide against narrow).

## The figures in VARA FM

VARA FM's **Ping** window shows two towers, one per station, each with two boxes on a coloured background:

| VARA shows | Meaning | In HAM Sidekick |
|---|---|---|
| **S/N** under *your* call | S/N of their reply as your modem received it | The **▼** figure |
| **S/N** under *their* call | S/N of your ping as their modem received it | The **▲** figure |
| **VU** under each call | The audio level, in dB, reaching that station's VARA from its radio. It is the same thing as the VU meter in VARA's main window while a signal is being received. | Not shown: VARA does not pass VU to other programs |

So the two S/N figures are the same measurement in both programs. Sidekick takes them from real traffic, which costs no extra air time; Ping is a deliberate test you run yourself. They will differ by a decibel or two from one transmission to the next. That is normal.

**VU is about level, S/N is about quality.** A VU figure far from where VARA likes it is a common *cause* of a poor S/N: too low and the signal sinks towards the sound card's own noise; too high and it clips. VARA colours the box itself; trust its colour over any number quoted elsewhere, and set the level with the modem's own VU meter (below).

## Fixing a figure that is not green

Change one thing at a time and test again (send a short message, or use Ping). Start with the side the pair points at.

### ▲ They hear you poorly (your transmit, their receive)

1. **Your transmit audio (drive level).** The most common cause. Too much audio over-deviates and distorts, which lowers S/N even though the signal is strong; too little is weak. In the VARA FM window, under *Settings*: the sound card's **Drive level**, and **Auto Tune**, which sets it for you from what a station that agrees to help reports back. Then confirm with Ping: the best setting is the one that gives the highest S/N at the far end.
2. **Wide or narrow.** Both stations must use the same VARA FM mode, and the radio's own filter setting must suit it (a 9600 "data" port for Wide; the speaker/mic or 1200 port for Narrow). In Sidekick: the radio's VARA modem setup.
3. **Windows playback level** for the sound device VARA uses: no "enhancements", no automatic gain, not at 100% if the radio's input is sensitive.
4. **Power, antenna and feed line.** Check SWR and connectors; raise the antenna or move it clear of obstructions before raising power.
5. **Frequency and tone.** Exactly the same frequency, and no CTCSS/DCS tone or offset left set on a simplex channel.
6. **PTT timing.** If the start of each transmission is cut off, links fail although S/N looks fine. Check how the radio is keyed (VARA's PTT setting, or the station's).

### ▼ You hear them poorly (their transmit, your receive)

1. **Your receive audio level.** Watch VARA FM's **VU meter** while the other station transmits: keep it in the green part of its scale. Adjust with the radio's volume (speaker audio) or the Windows *recording* level for VARA's sound device. A fixed-level data port needs only the Windows level.
2. **Squelch.** A squelch that opens late or closes on a weak signal chops the data. Set it as your radio's VARA FM guide says (many guides say open); if VARA then shows the channel as always busy, raise it just enough to close on noise.
3. **Local noise.** Switching power supplies, monitors, USB hubs and chargers near the radio or its audio cable raise the noise floor. Try ferrites on the audio/USB cable, or move the antenna away from the equipment.
4. **Your antenna and feed line**: the same checks as for transmit; a receive problem is often the same fault.
5. **Ask the other station** to check its drive level (the first step in the list above): if every station hears them poorly, it is their transmit audio.

### Both ways poor

1. **The path.** Too far or blocked for simplex. Try a better antenna position, more height, or a directional antenna.
2. **A digipeater.** A third station that hears you both can relay (VARA FM digipeating): see the VARA reference card for how to set the stations a link goes *via*.
3. **Wide against narrow**, or one station on a 9600 port and the other on speaker audio set for the wrong mode.
4. **Another band or frequency** with less interference; listen first.

### Green both ways, but slow or failing

S/N is not the whole story. Look at the speed (hover the badge, or run **Test link speed**): a link that never steps up, or drops, with good S/N usually has interference from another signal on the frequency, a station transmitting over the top (hidden from one end), or PTT timing trouble.

## Checking with VARA FM's own Ping

1. Tell the other operator, and make sure the frequency is clear. Ping transmits.
2. In the VARA FM window open **Ping** (under *Settings*), choose or type the other station's call under *Ping to*, and start it.
3. Read the four boxes as in the table above. Change one setting, ping again, compare.
4. Close the Ping window when you are done so the modem is free for chat again. Sidekick picks up the new figures at your next link.

The other station must be running VARA FM and listening.

## What these figures cannot tell you

- They are a snapshot of the last link. Mobile and portable stations, weather on long paths and band openings change them.
- S/N is measured in the modem, after your radio and sound card. A fault in a cable or a level setting looks the same as a weak signal.
- "They hear you" depends on the other station sending its report: it shows `▲–` until one arrives.
- On VARA HF the same badge is shown, but HF S/N swings with fading, and the bands above were chosen with VARA FM in mind.

---
On a running station this page is at `/help/signal` (click a signal badge), and works with no internet. Source: `station/static/signal_help.html`; keep the two in step.
