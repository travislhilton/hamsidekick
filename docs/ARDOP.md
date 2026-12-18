# Radio chat over ARDOP

HAM Sidekick Station chats and sends files over the radio through **VARA** or through **ARDOP** (Amateur Radio
Digital Open Protocol). What goes over the link is the same either way: the station's own published framing, HSK1
([VARA.md](VARA.md)). This page says what is different with ARDOP: the modem program, how the station runs it, and
how VARA and ARDOP share one radio. Code: `station/ardop.py`; tests: `tests/test_ardop.py`,
`tests/test_varalink.py`.

## Which modem when

| | VARA | ARDOP |
|---|---|---|
| The program | VARA HF / VARA FM, by EA5HVK: installed with its own installer; full speed needs its license key | ARDOP_Win, which comes with Winlink Express (free) |
| HF | VARA HF, 500 / 2300 / 2750 Hz | ARDOP: legacy ARDOP (any ARDOP station answers it) and the faster Burst Mode, 500 to 2400 Hz |
| VHF / UHF FM | VARA FM, narrow or wide | ARDOP FM (Burst Mode), Narrow or Wide |
| Digipeaters (FM) | up to two | up to two |
| An announcement | a CQ frame (the call, and the path it came by); can be sent through digipeaters | an ID frame (the call); not relayed, so a relayed announce route is a short check-in link ([MANUAL.md](MANUAL.md), Routes and digipeaters) |
| Compression | by the modem | none |

Two stations chat only when both use the same modem: a VARA station does not hear an ARDOP station. A radio can have
**both**, so it is reachable by either (below).

## The station's own copy of ARDOP

Winlink Express starts its own copy of ARDOP_Win for its ARDOP sessions (TCP ports 8515/8516 for HF, 8517/8518 for
FM) and is that copy's only host. The station therefore runs **its own copy**:

* **Where it comes from.** The first time an ARDOP modem is switched on, the station copies `ARDOP_Win.exe` (and the
  help file and libraries beside it) from Winlink Express's folder into `data\ardop\<radio>-<hf|fm>\`. It takes a
  newer one from there at each start, so both copies stay the same version. A PC without Winlink Express:
  `install.ps1 -ArdopFrom <folder that holds ARDOP_Win.exe>`.
* **Its settings** are its own file in that folder. The first time, the sound card, PTT and levels are copied from
  the ARDOP setup in Winlink Express for the same kind (HF or FM), because that is where the operator set them up and
  tested them. Every start the station writes its own port, no callsign (it gives the call over the host interface),
  minimized, and **digipeating off**. Winlink Express's settings are never changed.
* **Its ports** are the modem's own (8525/8526 by default: clear of Winlink Express's).
* **Started on the desktop, ended with the station.** ARDOP_Win opens its host ports only when started in the
  desktop session (the station runs there). A copy started by a host **ends itself when that host's connection
  closes** (seen on ARDOP_Win 1.9.2), and the station also starts it as a child that Windows ends with the station:
  a TNC with no host never stays listening on the air. For the same reason the station asks "is it up yet?" without
  connecting (a connect-and-hang-up probe ends the TNC).

## Setting an ARDOP modem up

1. **In Winlink Express first.** Open an ARDOP session there (ARDOP HF or ARDOP FM), and in ARDOP's window set the
   sound card and PTT (Settings → Virtual TNC Setup, Radio Setup) until it works. This is the setup the station copies.
2. **Add the modem.** On the data radio: **Modem setup…** → **ARDOP** → kind, ports → **Add this modem**. The station
   copies that working setup into its own copy and changes only the ports (and clears the callsign, which it gives
   itself). The drive level comes with it; a copy with nothing to copy starts at **50** (ARDOP's own default of 90
   overdrives most FM radios).
3. **Its own call** (W9XYZ-7) and **Chat & files**, or the same call as Winlink Express and **Shared** (below).
4. **ARDOP FM: run a level test with the station you want to link with.** Modem setup → **Audio level** → its
   callsign → **Level test** (the TNC's `FMLEVELTEST <call> AUTO`; the same test as Settings → FM Level Test in
   ARDOP's window, which runs minimized on the taskbar). The other station needs ARDOP FM running and idle on the
   frequency and answers by itself. Tones go both ways for about 25 s; ARDOP sets your drive level and the station
   keeps it. Run it from the other station too, and again after changing a radio, a cable or the power. ARDOP's
   window shows the full results and says whether Narrow or Wide suits the link.
5. **ARDOP HF:** set **Drive level** (Audio level) so the radio gives full power with little or no ALC action.

## What the station tells the TNC

On connecting: `INITIALIZE`, `LISTEN FALSE`, `PROTOCOLMODE ARQ`, `MYCALL <call>`, `MYAUX <the assistant's call>` when
Einstein answers (`MYAUX NONE` otherwise), `ARQBW <width>MAX` (HF: the width in Modem setup, 2400 by default; FM: 2400), on FM
`FMBANDWIDTH NARROW|WIDE` and `DIGIPEATER NONE`, `DRIVELEVEL <n>` when one is saved (else it asks
the TNC for its own), then `ARQTIMEOUT 120`, `CWID TRUE`, `CODEC TRUE`. After that:

| The operator's action | To the TNC |
|---|---|
| Answer calls | `LISTEN TRUE` (and `DIGIPEATER <call>` when *Relay for other stations* is ticked); stopping is `LISTEN FALSE` and `DIGIPEATER NONE` |
| A call on FM | `BURSTCALL <call> [VIA <digi1> [<digi2>]] 5` |
| A call on HF | `ARQCALL <call> 5` (every ARDOP station answers it; the TNC offers Burst Mode once connected) |
| An announcement, a keep-alive, **Who's here?** | `SENDID` |
| Level test (FM), only when you press it | `FMLEVELTEST <call> AUTO` |
| End a link / drop it | `DISCONNECT` / `ABORT` |

It never sends `GRIDSQUARE`: an ID frame carries a grid square only when the TNC has one, and the station's
coordinates are never transmitted. It never sends an `ENCRYPTION` command (and ARDOP_Win itself never encrypts under
an amateur callsign).

The data port carries the link's bytes in frames: to the TNC `<2-byte length><bytes>`, from it
`<2-byte length><3-letter tag><bytes>` with the tag `ARQ` (the link's data) or `IDF` (an ID frame heard, which is
how another station's announcement reaches the roster).

## VARA and ARDOP on one radio

A data radio can have a VARA modem and an ARDOP modem at once (Radio chat → **Modem setup…**). Both listen, on the
same sound card, and each answers the calls it can decode. **One radio, one transmission at a time**: while one modem
has a link, is calling or has the transmitter on, the other starts nothing (a call or an announcement on it waits and
says why), and its own busy detector hears the frequency in use. The radio's chat panel shows one modem at a time,
with a **VARA | ARDOP** switch in its head; the other shows its unread count and a dot when it has a link. Each
modem has its own channel list, log and received files (`data\vara\radios\<radio>\` and `...\<radio>\ardop\`).

## ARDOP and Winlink Express

Winlink Express's own ARDOP session and the station's ARDOP modem can be open together. Two copies of ARDOP that
listen under **the same call** would both answer a call to it, at once. So:

* **Chat & files** (the default when the calls differ): give the chat modem its own call, as with VARA (W9XYZ-7 for
  chat, W9XYZ for Winlink). Both listen; each answers only its own call. The station warns when the two calls are
  the same.
* **Shared with Winlink Express** (the default when they are the same): while Winlink Express has its own ARDOP
  session open for that kind (HF or FM), the station's modem lets go; it carries on when that window closes.

Either way, with one radio the two take turns on the air: a Winlink session makes the frequency busy and what waits
in the chat goes out when it is free.

## Gateway frequency: Einstein beside a gateway

**Gateway frequency: Einstein only** (Modem setup, ARDOP and VARA modems alike) is for a radio whose frequency a
gateway also uses, such as a Winlink RMS Packet gateway on the same radio and PC. The modem is then Einstein's alone:

* It answers only calls to Einstein's call. Your own call is never on the modem, whether you are at the station or not.
* It starts no call. A message written for a station is not sent from this modem.
* So that operators can see it is there and what it is called, Einstein announces its call every keep-alive period
  (15 minutes to start with; Channel settings) and answers "Who's here?". Each announcement waits until this modem
  has heard nothing and sent nothing for 15 seconds: a gateway session has pauses between its bursts, and on the
  gateway's own radio the station hears only the far station's half of it.
* With Einstein off (or where the frequency does not allow automatic control, [PART97.md](PART97.md) §3) the modem
  sends nothing at all.
* It takes no turns with the gateway program's own ARDOP, which runs all the time.

ARDOP FM is the modem to use beside a gateway: the gateway program keeps its VARA for itself (VARA serves one program
at a time), while the station runs its own copy of ARDOP next to the gateway's. A VARA modem can be set the same way
when a VARA copy is free for the station. **Sound card and PTT settings from** (Modem setup) chooses which ARDOP
already set up on the PC the station's copy takes its sound card, PTT and levels from: Winlink Express's, or a gateway
program's folder (RMS Packet, RMS Trimode under `C:\RMS`).

Give Einstein the same call on each of the gateway's frequencies if you like; it must differ from the gateway's own
(-10 and -11 by convention) and from other stations heard there. Code: `varalink.Modem.gateway`, `clear_ok`,
`operator_ok`; `ardop.setup_folders`;
`tests/test_einstein.py::test_on_a_gateway_frequency_only_einstein_uses_the_modem_and_announces_into_a_clear_channel`,
`tests/test_varalink.py::test_a_gateway_frequency_modem_never_transmits_for_the_operator`.

## Tried on the air

2026-12-16, two stations on ARDOP FM (ARDOP_Win 1.9.2), simplex: announcements heard both ways (ID frames), a chat
link each way, a 10 KB file, the FM level test, and the assistant answering at its own call (the modem's auxiliary
call; `TARGET` names which call was called). The TNC reports `SN <dB>` during a link.

That evening also showed one fault, since fixed: a call sent while the TNC was still keyed after an abort comes back
`FAULT BURSTCALL MODEM IS NOT IDLE` and nothing goes out. The station now waits for the TNC to unkey before a call,
and a call the TNC refuses is freed to be tried again.

The same evening, on a gateway's frequency: a data-only station on the gateway's own PC, with two ARDOP FM modems
set to *Gateway frequency: Einstein only* (one per gateway radio, each copying that gateway program's ARDOP sound
card and PTT setup), ran beside the gateway's VARA FM and ARDOP. Its assistant's announcements were heard, a station
linked to the assistant's call on 70 cm and got its introduction, and Winlink sessions through the gateway on VARA FM
and on ARDOP went on working. The station's two ARDOP copies took about 5% of that small PC's processor each.

Seen 2026-12-17: calls through a digipeater (`BURSTCALL … VIA`), through a gateway program's own ARDOP copy with
digipeating on and through another station's modem with *Relay for other stations* ticked; the station learned the
relay from the handshake and chose it by itself when the direct signal was weak.

The TNC gives no speed in bits a second. Its `SPEED` line (here `SPEED 4/N/2400 TX BURST 16QAM OFDM | 94 B PAYLOAD |
RATE 648/1620 | LDPC 2/2`) names the burst's modulation and payload; `RATE` is the error-correcting code's block
(information bits / coded bits), not a speed. So an ARDOP link shows no modem bit rate; a finished file's line shows
its own average speed (size over time), and **Test link speed** measures what a link carries.

The TNC's `Squelch` setting (1 to 10, default 5) does not stop the false frame starts that noise causes. Measured
2026-12-17 with four receive-only copies of ARDOP_Win on one FM receiver for 70 minutes, digipeating on so each start
is logged: two copies at Squelch 5 logged the same 27 starts, one at 7 logged 31 and one at 9 logged 29, all at
quality 0.22 to 0.32 (real frames start near 0.7). The FM busy detector reported the same 109 busy periods in all
four at one threshold, so `Squelch` does not move it either. A test copy of ARDOP_Win belongs in a folder under the
station's own TNC folder: anywhere else, the station takes an FM copy for Winlink Express's and a *Shared* chat modem
lets go of the radio.

A relayed link can come up at both ends and still pass nothing in one direction. Seen 2026-12-17: the caller's TNC
sent its data as 64QAM from the first burst; the digipeater heard every burst (quality 0.8) and decoded none of the
words, repeated stand-ins, and the called station got nothing. The caller's TNC kept sending the same 187 bytes and
neither TNC ended the link. The station now drops a link it opened when its buffer has not gone down for 60 s per
station in the path (`STUCK_S`, `station/varachan.py`) and tries the message again. The same message sent directly
arrived in 10 s, and the same relay passed 64QAM bursts from a station it hears better.

A station's busy detector can be late for a weaker station. The same day, one station's key-ups were flagged by a
near neighbour within 0.25 s every time, but by two others (which hear it 6 dB weaker) after 0.8 to 4.1 s in 6 of 15
cases: longer than a turn-taking slot, and once two links ran over each other because of it (both got through).

A busy detector that never lets go. ARDOP_Win's FM detector compares the receiver's audio with the static it has
learned and keeps in its settings (`Busy Profile`). A TNC that starts with a profile that does not match the radio
(another radio or volume since, or a start in the middle of someone's transmission) can take the radio's own static
for a signal: seen 2026-12-17, BUSY for 19 minutes without a break (its log marks the lines `squelched`), while it
still decoded other stations. The station waits for a clear frequency, so it sent nothing. Started without the
profile the TNC learned the static again in seconds (`provisional` in its log). The station now does this by itself:
BUSY for 2 minutes without a break shows on the radio card; after 5 minutes with no link up it restarts its own copy
of the TNC without the profile, at most once in 30 minutes (a frequency really in use that long is left alone). A
TNC that belongs to Winlink Express is not restarted; the card's warning is all there is. Receive audio that clips
(the TNC's log: `[Receive audio] peak=100%`) also needs the radio's volume turned down.

Not yet seen: the 15 s hold-off measured against a gateway session in progress, and ARDOP HF.

## Files over ARDOP FM (measured 2026-12-18)

Files of random bytes (the worst case), FM narrow on 70 cm, checked whole at the far end (SHA-256):

| File and path | S/N | Call to receipt | The transfer itself | Sender keyed | Receiver keyed |
|---|---|---|---|---|---|
| 10,240 bytes, direct | 15 dB | 53 s | 32 s (2.6 kbit/s) | 28 s | 7 s |
| 5,120 bytes, through one digipeater (RMS Packet's ARDOP_Win) | 10 dB | 94 s | 50 s (0.8 kbit/s) | 22 s | 11 s |

ARDOP FM starts at its working speed, where VARA FM starts slow and steps up, so for a file of this size it is as
fast as VARA FM (10,240 bytes direct on VARA FM narrow the same day: 56 to 64 s from the call). Nothing above
10 KB has been measured on ARDOP FM. Which modem to use for which file, and how to send files from a handheld
without overheating it, is in [MANUAL.md](MANUAL.md) (*Which modem for a file*, *Sending files from a handheld*).
