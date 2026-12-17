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
| An announcement | a CQ frame (the call, and the path it came by) | an ID frame (the call) |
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

## Answer only: a frequency shared with a gateway

**Answer only** (Modem setup, VARA and ARDOP modems alike) is for a radio whose frequency something else also uses,
such as a Winlink gateway (RMS Packet) on the same radio and PC. The modem answers calls to its call (yours, and
Einstein's when it is on) and everything inside such a link goes out as usual: chat, files, Einstein's answers. It
never transmits by itself: no announcements, no keep-alives, no outgoing calls, no level test. A message written for
a station waits until that station calls. Other stations do not see this one on their channel list; they call it by
callsign. The gateway's own modems are its own program's: the station cannot see their sessions, which is why it
starts nothing there. Code: `varalink.Modem.tx_allowed`;
`tests/test_varalink.py::test_an_answer_only_modem_starts_nothing_and_still_answers`.

## Tried on the air

2026-12-16, two stations on ARDOP FM (ARDOP_Win 1.9.2), simplex: announcements heard both ways (ID frames), a chat
link each way, a 10 KB file, the FM level test, and the assistant answering at its own call (the modem's auxiliary
call; `TARGET` names which call was called). The TNC reports `SN <dB>` during a link.

That evening also showed one fault, since fixed: a call sent while the TNC was still keyed after an abort comes back
`FAULT BURSTCALL MODEM IS NOT IDLE` and nothing goes out. The station now waits for the TNC to unkey before a call,
and a call the TNC refuses is freed to be tried again.

Not yet seen: a call through a digipeater, ARDOP HF, and a speed in bits a second from the TNC's `SPEED` line (its
form here is `SPEED 4/N/2400 TX BURST 16QAM OFDM | 94 B PAYLOAD | RATE 648/1620 | LDPC 2/2`; the station does not
read a speed from it yet). A finished file's line shows its own average speed (size over time).
