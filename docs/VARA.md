# HSK1: keyboard chat and file transfer over VARA

> The same framing (HSK1, below) runs unchanged over **ARDOP** links: what differs there (the TNC, its commands,
> announcements as ID frames, VARA and ARDOP on one radio) is in [ARDOP.md](ARDOP.md).

HAM Sidekick Station chats and sends files over a VARA HF or VARA FM link (`station/vara.py`). This is the framing
it puts on VARA's data port, published so any program can talk to it. It is this project's own protocol: it is not
VarAC's (whose protocol is unpublished) and makes no claim to work with it.

## The modem

The station drives VARA over its TCP interface: the command port (8300 by default; ASCII lines ending in CR) and the
data port (8301; the connected session's bytes). On start it sends `MYCALL <call>`, `LISTEN OFF`, `COMPRESSION TEXT`
and, on VARA HF, `P2P SESSION` and `CWID ON`. Listening for calls is `CHAT ON` (VARA's keyboard-chat timing, which
includes `LISTEN ON`); `CONNECT <me> <them>` (VARA FM: `... VIA <digi> <digi>`), `DISCONNECT`, `ABORT` and
`CQFRAME <me> <bw>` (VARA FM: `CQFRAME <me> [digis]`) do what they say. It never sends an `ENCRYPT` command: amateur
radio messages may not be obscured (FCC Part 97.113).

## The framing

Everything is bytes on the data port; a header line ends in LF (`\n`), its fields are separated by single spaces.
The bytes may arrive in any size of piece: a receiver buffers until a header line, or a body, is complete.

| From either side | Meaning |
|---|---|
| `HSK1 <call>\n` | Sent once by each side right after `CONNECTED`: "I speak HSK1". |
| `RPT <sn> <rx> <tx>\n` | The signal report, sent by itself right after `ID`: the S/N in dB this station's VARA measured of the other on this link, and the speed in bit/s it is receiving and sending at (`-` = not known). The receiver keeps it on that station's row ("they hear you"). Sent only to a station whose handshake says `+RPT`. |
| `HERE <call>,<age_s>,<sn> ...\n` | Who this station hears itself (an announcement or a link in the last 30 minutes; never one it only heard of), up to 8, newest first, not the receiver, not the receiver's own Einstein or operator (its handshake said them) and not itself: each a call, seconds since it was last heard, and the S/N in dB it measured (`-` = not known). Sent once a link, right after the first `ID`, only to a station whose handshake says `+HERE` (last in the handshake, so a build that keeps 8 words drops it and gets nothing). Call signs only, never a place. The receiver lists a station it does not hear itself as *heard by \<sender\>*; see *Who's here? through a link* below. |
| `RE <ref>\n` | "The message that follows answers an earlier one." `<ref>` is the first 10 hex digits of the SHA-256 of that earlier message's text (line ends as `\n`, outer spaces trimmed), so both stations can name a message without sharing ids. The receiver shows the reply with the message it answers. Sent only to a station whose handshake says `+RE`; any other station gets the quote in the words (`> first 70 characters`). |
| `ID <call>\n` | Station identification (47 CFR 97.119(a)): the sender's call, after whatever it has just sent and every 9 minutes on an open link, so the last thing a station sends on a link is its call. Recorded by the receiver, not shown. Sent only to a station whose handshake says `+ID`; a plain terminal gets the text line `de <call>`. See [PART97.md](PART97.md). |
| `MSG <seq> <len>\n` then `<len>` bytes | A chat message: UTF-8 text, line breaks as LF, at most 4000 characters. |
| `FILE <seq> <name> <size> <sha256>\n` then `<size>` bytes | A file. `<name>` is percent-encoded (no spaces), `<sha256>` the 64-hex-digit SHA-256 of the bytes. |
| `OFFER <seq> <name> <size>\n` | A notice sent just before a FILE with the same `<seq>`: the receiver shows the name, size and progress at once (VARA hands a file over a block at a time, so its FILE header can arrive a minute late). The FILE follows when the sender's modem has sent the notice. A program that does not know OFFER ignores the line. |
| `TESTING <seq> <seconds>\n` | The same kind of notice before a link test. |
| `RXCANCEL <name> <done> <size>\n` | "My operator stopped your file `<name>` after `<done>` of `<size>` bytes." Sent over a new short link after the receiver dropped the link (nothing can be sent back while a file is flowing: VARA does not turn the link around). The sender marks that file "cancelled by the operator at <call>", so it is not taken for a link failure. |
| `ACK <seq>\n` | The receiver's answer to a FILE: received whole, the SHA-256 matches, saved. |
| `NAK <seq> <reason>\n` | The receiver's answer to a FILE: not saved (`checksum mismatch`, `too large (...)`, ...). |
| `TEST <seq> <len>\n` then `<len>` bytes | Link test data: random bytes, thrown away by the receiver (never saved or shown). Sent in several frames with one `<seq>`. |
| `TESTEND <seq>\n` | The end of a link test. |
| `TESTED <seq> <bytes> <ms>\n` | The receiver's answer to TESTEND: the bytes it counted (headers included) and the milliseconds from the first TEST frame. |

**A close that is never confirmed.** When the station has asked the modem to close a quiet link and the link is still up 20 s later (40 s through one digipeater, 60 s through two), it drops the link with `ABORT`. Measured on an ARDOP FM link through a digipeater: the far end closed 12 s after `DISCONNECT`, the confirmation never came back, and the calling TNC held the frequency for its 120 s timeout.

**A link that came up at one end only.** A link the station opened on which nothing at all has come from the other station, with its own first bytes still unsent, is dropped after 45 s (90 s through one digipeater) and what was waiting counts a try. Measured on ARDOP FM through a digipeater: the caller was told `CONNECTED`, the far TNC never got its confirmation and gave up after 113 s, and the caller's TNC held the frequency for 300 s.

**Digipeaters (VARA FM).** `CONNECT <me> <them> VIA <digi1> [<digi2>]` (in capitals: VARA FM answers `WRONG` to a lower-case `via`) and `CQFRAME <me> <digi1> [<digi2>]` relay
a link or an announcement through at most two VARA FM digipeaters (a VARA FM whose Digipeater call is set in its
own VARA Setup). A CQ frame heard through digipeaters is reported with them after the call; the station keeps that
path, reversed, as the way back. HSK1 itself is unchanged over a relayed link.

**Capabilities.** The handshake may carry words after the call, each starting with `+`: `HSK1 <call> +TEST` says
"I understand the link test". A link test is sent only to a station that said `+TEST`; a station that did not is
never sent a TEST frame. Unknown `+` words are ignored.

**The link test** (the operator presses **Test link speed**; it is never sent by itself). VARA starts a link at a
low speed level and steps up as data flows, so a file's speed depends on its size. The sender switches to
`COMPRESSION FILES`, feeds random bytes for the chosen time (15 to 180 s), keeping about 15 s of data ahead of the
modem (1 to 16 KB), and notes from VARA's `BUFFER` lines how many bytes the other modem has taken, second by second.
When the time is up it lets the modem empty, sends `TESTEND`, and switches back to `COMPRESSION TEXT` on `TESTED`.
From that curve the station works out how long a file of a given size takes: up to the size the test reached, the
time is read off the curve; beyond it, the rest goes at the speed of the test's last third. VARA's own `BITRATE`
lines (speed level and bit rate) and `SN` are recorded beside it.

**AI stations (Einstein).** A station's AI assistant answers at a call of its own (the operator's base call with
another SSID; VARA's `MYCALL` takes several calls, so both share one modem). Its handshake says what it is:
`HSK1 W9XYZ-15 +TEST +AI +OF=W9XYZ-7 +NAME=Einstein +NONCE=<16 hex>`, and while it answers, the operator's own call
says where to find it: `HSK1 W9XYZ-7 +TEST +AI=W9XYZ-15:EINSTEIN` (the call, then the name the operator gave it). Other stations list the AI station under its operator's.
While the operator is away and the AI answers the operator's own call too, that call's handshake is the AI's with
`+DIGI=<call>` (2026-12-16) says this station relays links for others at that call (ARDOP FM: the modem's own call
while its operator has relaying ticked; VARA FM: the Digipeater call the operator typed from VARA's own setup). A
station that reports hearing a third station on its `HERE` line and says `+DIGI` is one the receiver may route
through to reach that third station; without `+DIGI` it is never used that way by itself.

`+COVERS` on the assistant's own call says it also answers its operator's call while the operator is away; without it, what an earlier link said about that call is over. `+COVER`: `HSK1 W9XYZ-7 +TEST +AI +OF=W9XYZ-7 +NAME=Einstein +COVER +NONCE=<16 hex>`; the next handshake without it
(the operator is back) makes the call a person's again.
Two more header lines (ignored by a program that does not know them):

| From | Line | Meaning |
|---|---|---|
| the asker | `AUTH <32 hex>\n` | "I am this station's operator": the first 32 hex digits of HMAC-SHA256(owner key, `<NONCE>:<my call>`), sent by a station with the same base call that holds the same owner key. It proves the key without saying it and hides nothing (Part 97: authentication, not encryption). The AI station then also takes STATUS, MESSAGES, PAUSE and RESUME. |
| the AI station | `WORKING <seconds>\n` | "Working on your question": the asker keeps the link open (up to about 2½ minutes) for the answer instead of letting it go after its usual quiet time. Said again (`WORKING 60`) before each file that follows an answer, so the link is not let go before the file starts to arrive. |

The asker keeps the link open until every question it sent in that link has its own answer (an answer names its question with `RE`; one that does not answers the oldest), up to about 2½ minutes, and never lets a link go while a file is still arriving (2026-12-07: two questions in one link, the first answer closed it, and the second answer and a map file were lost).

A message is given up after 3 calls nobody answered. No call is made while VARA reports no sound card, and a call VARA drops within 3 s (it never went on the air: VARA restarting, no sound card yet) is not counted, except that every 10 such drops count as one (2026-12-07: two such drops spent two of a message's three tries).

An AI station only answers: it never opens a link. Its map or CHIRP file cut off by the link closing is kept the same way as its answers. An answer not ready when the link closes is kept (6 hours) and
sent on the asker's next link to it. Its first message in a session says it is an automated assistant and names the
control operator; it gives its call every 10 minutes. See [EINSTEIN.md](EINSTEIN.md).

* `<seq>` counts up from 1 per sender per session; an ACK or NAK names the FILE it answers.
* A FILE larger than the receiver takes (this station: 5 MB) is still read to its end (so the stream stays in step)
  and answered with NAK.
* Unknown header lines are ignored.
* The sender switches the modem to `COMPRESSION FILES` before a FILE and back to `COMPRESSION TEXT` once every file
  it sent has its ACK or NAK.

## A plain VARA terminal

If the other side's first bytes are not `HSK1 `, it is treated as a plain terminal: what it sends is shown as chat,
one line at a time (CR, LF or CRLF), and chat sent to it goes as plain text lines ending in CRLF. Files are not
offered to it.

## What the receiving station does with a file

It is saved in `data/vara/inbox/` as `<date-time>-<sender>-<name>`: the name stripped of folders and of anything but
letters, digits, `.`, `_` and `-`; never hidden; a program or script kind (`.exe`, `.bat`, `.ps1`, `.js`, `.msi`,
...) gets `.blocked` added so a double-click cannot run it. Every message and file, both ways, is recorded in
`data/vara/<YYYY-MM>.jsonl`.

## Transmitting

Every transmission the station can cause over VARA needs the station's permission at that moment (the operator
present, the radio's transmit switch on): calling, a CQ, listening (VARA answers calls by itself while listening),
every message or file, and the protocol's own HSK1, ACK and NAK. If permission goes away mid-session, the station
aborts the link rather than send. There is no automatic reply, relay or forwarding; the channel's keep-alives (below)
are sent only while the operator is at the station. When the station (not
VARA) keys the radio, it follows VARA's `PTT ON` / `PTT OFF` and aborts the link if the transmitter stays on, or a
file waits for its receipt, longer than 10 minutes.

VARA serves one program at a time: while Winlink Express is open, the station does not connect to VARA, and it lets
go of VARA when Winlink Express opens while no session is up.

## Taking turns on the frequency

Several stations that wait for the same transmission to end would all key up together when it does. So a station
does not send the moment the frequency clears (`station/contend.py`):

- **A quiet frequency costs nothing.** When the frequency has been clear for longer than the longest wait any
  station could have drawn, a message or keep-alive goes at once.
- **Otherwise: a gap, then a random number of slots.** The gap is longer than the longest silence inside a link
  in progress, so a third station does not start in the middle of one: **10 s of silence**, because a VARA FM link
  with nothing to send is silent for 10.0 s at a time between its own keep-alive bursts (measured; an ARDOP FM
  link is never silent for more than 3.3 s). On the air, before the gap was this long, a keep-alive and then a
  call went out in such a silence; the second time two links ran on top of each other for 20 s. A station cannot
  tell which modem the others use, so every station on the frequency waits it out. A slot is longer than the
  time the other stations need to notice that one has keyed up, so the station with the next number hears the
  first and holds.
- **The count pauses; it does not start again.** When someone else transmits first, the station keeps what is left
  of its count for the next clear moment, so the one that has waited longest tends to go next.
- **Urgent traffic draws from fewer slots:** an operator's message 0 to 3, Einstein's call back 2 to 5, a keep-alive
  4 to 11. An answer to "Who's here?" draws 0 to 5 more when its own slot comes.
- **A call that got no answer** is tried again after a random 20 to 45 s (it was a fixed 30 s, so two stations
  whose calls collided would collide again), and its next turn is drawn from twice as many slots, up to 16.
- **Keep-alives** go up to a tenth of their interval early, never late, so stations started together drift apart.
  The slot in which a station answers "Who's here?" is drawn at random for each question.

"The frequency" is what either of the radio's modems hears (VARA and ARDOP beside each other), this station's own
transmitter, and a link up here. Each wait that ends is written to the modem's `raw.log` (`# TURN <what>
slots=<n> waited=<s>`), whose lines are stamped to the millisecond.

**The figures, and how they were measured** (2026-12-17, five stations on one 70 cm FM frequency, ARDOP FM, from
the modems' own `PTT` and `BUSY` lines with each PC's clock corrected against one time server):

| | measured | so |
|---|---|---|
| the station's command to its transmitter keyed | 0.04 to 0.26 s on three PCs; up to 0.63 s on a small gateway PC running six modems | |
| keyed to `BUSY` at the other stations | 0.23 to 0.44 s | a slot of **1.8 s** for every FM station (worst case 1.07 s, the station's 0.1 s timer, the 0.4 s by which two stations' detectors differ in letting go, and a margin) |
| `BUSY` held after the signal ends | 5.0 to 5.4 s at every station | the gap counts from there: **6 s**, which makes 11 s of silence |
| longest silence inside a link | 3.3 s (ARDOP FM), **10.0 s (VARA FM, idle)** | the gap |
| an ID frame (announcement) on the air | 8.5 s | |

**VARA FM**, measured the same day between two stations: the command to the transmitter keyed 0.07 to 0.37 s
(twice over 1.1 s: VARA holds a frame while its own detector says `BUSY`); another station's VARA frame flagged
`BUSY` in 0.13 to 0.30 s and an ARDOP frame in about 0.6 s; `BUSY` held 1.0 to 1.8 s after a signal. On an open
squelch its detector also reports about 1.45 s of `BUSY` every few seconds with nobody sending. So:

- **the slot is the same 1.8 s for VARA FM and ARDOP FM.** Stations must count the same slots from the same moment
  (11 s after the last signal ended), whatever modem each runs: on the air a VARA modem counting 1.5 s slots and
  an ARDOP modem counting 1.3 s slots keyed up 0.5 s apart. VARA's gap is **10 s** after its detector lets go
  (about 1 s after a signal), ARDOP's 6 s after its own (5 s after a signal);
- an announcement that is **decoded** counts as a transmission that just ended, whether or not `BUSY` was ever
  reported for it;
- with VARA and ARDOP on one radio, the ARDOP modem's detector is the one that counts for both modems: it flags
  VARA and ARDOP signals alike within half a second and gives no false alarms. Each modem always holds for the
  other's transmitter and links;
- a station with **only** VARA FM never hears 10 s of silence on an open squelch, so after 30 s for a message, 40 s
  for Einstein's call or an answer, 90 s for a keep-alive, it goes at the next moment its detector has been clear
  for a second. That station gives up the protection of the gap; run an ARDOP modem beside VARA FM to keep it.

VARA HF and ARDOP HF use 2.5 s slots; those are estimates, not measured. A `BUSY` shorter than a quarter of a
second (VARA reports a few milliseconds of it now and then) does not start the gap again.

This does nothing for two stations that cannot hear each other: neither hears the other key up. There only the
random retry separates them.

## The channel (who is on the frequency)

VARA links one station at a time, and the only frame it sends without a link is the **CQ frame** (`CQFRAME`, which
carries the callsign and nothing else). The station's channel view (`station/varachan.py`) is built on those two
facts; it adds nothing to the framing above.

* **Joining** sends one CQ frame (the announcement) and turns listening on; while joined, another CQ frame goes every
  *n* minutes (default 10 on VARA FM, 15 on VARA HF; 5 to 60): the keep-alive. Only while the operator is at the
  station with the radio's transmit switch on; it waits for the frequency to be clear and for no link to be up.
* **Who's here?** (2026-12-06): a station that has just joined would otherwise learn of the others only from their
  next keep-alive. No frame can carry a question without a link, so the question is in the timing: a CQ frame from a
  station that was not *here* (new, or back after going quiet), or one less than 4 minutes after that station's
  previous CQ frame (keep-alives are at least 5 minutes apart), is answered by every HAM Sidekick station on the
  channel with its own CQ frame. Each answers in its own slot (by its call: FM 15-57 s after the question, 6 s apart;
  HF 25-95 s, 10 s apart), waits while the frequency is busy (`BUSY ON`), gives up after 3 minutes, does not answer
  when it announced after the question anyway, and answers the same station at most once in 2 minutes; questions
  that arrive together get one answer. Joining asks, and so does the **Who's here?** button; when the asker's last
  CQ frame was 4 minutes or more ago but recent enough that the others still count it as here, a second CQ frame
  follows 6 s later (HF 10 s) so that the pair reads as a question. Answers follow the rules of every announcement:
  the operator's call only with the operator at a dashboard; with the operator away, only the assistant's own call
  where its announcements are allowed. Stations on an older build do not answer; they show at their next keep-alive.
* **Announce routes** (2026-12-16, `station/routes.py`): an announcement goes out once by each route the operator
  enabled: the plain CQ frame, and `CQFRAME <call> <digi1> [<digi2>]` for each relayed route, one frame after
  another (6 s apart on FM, one gap more for each digipeater on the frame just sent), each only into a clear
  frequency; a relayed route can be set to every other keep-alive. A question is sent by every enabled route, and a
  question that arrived through a digipeater is answered through it too.
* **Who's here? through a link** (2026-12-08): a station that reaches the others only through a digipeater hears
  none of their announcements, and none of them hears its question. On every link the two stations exchange one
  `HERE` line (with the first `ID`, so nothing is transmitted for it alone): who each hears itself. A station the
  receiver hears itself keeps its own row as it was (the sighting is kept beside it); any other is listed as
  *heard by \<the sender\> · N min ago* (muted), ages out like any other row, is never passed on in a `HERE` line of
  ours, and counts as new when its own announcement is first heard here (so it is answered as a question). Its
  **Path** offers **Try via \<the sender\>**: a link through that station works only if its VARA FM is set up as a
  digipeater (VARA FM → Settings → VARA Setup), which a station cannot see of another.
* **Signal from an announcement** (2026-12-06): VARA reports `SN <dB>` just before each `CQFRAME` it hears, so every
  keep-alive and every answer to **Who's here?** updates **▼ how you hear that station** (shown as from its last
  announcement). **▲ how it hears you** still comes from a link (`RPT`): a CQ frame carries a call sign and a path,
  nothing else, so the answering station cannot send what it measured of you without linking.
* **Presence**: every CQ frame heard, and every link with a station, marks it *here*. Not heard for one interval plus
  3 minutes: *quiet* (grey). After three intervals: *gone*. A station leaving sends nothing (no frame says so), so it
  greys out.
* **Messages** to a station are queued. When no link is up and the frequency is clear (VARA's `BUSY OFF`), the station
  links to the oldest waiting station, sends what waits for it as `MSG` / `FILE` frames, and disconnects after 20 s
  (VARA HF 40 s) with nothing moving, or 5 s when other stations are waiting, never before VARA's buffer is empty. A
  message is *sent* when written and *delivered* when VARA reports `BUFFER 0` (its ARQ has every byte on the other
  modem); a file is delivered on its `ACK`. A link the other station opened is left for it to close, and what waits
  for that station goes out on it. A call not answered is tried 3 times, 30 s or more apart.
* **Several stations "at once"** = one link after another: the same message is queued for each.

## Routes (which path a link uses)

`station/routes.py` chooses the path of every call the station makes; nothing in the framing changes. Per station:
pinned by the operator, or Auto. Auto is **direct** when the station was heard directly within an hour (a CQ or ID
frame with no path, or a direct link), no direct call has failed since, and the S/N measured on a direct link (ours of
them, and theirs of us from `RPT`) is not below the threshold (3 dB by default; 3 dB more to come back from a relay).
Otherwise the first of: the path the station last reached us by, reversed (a CQ frame's path, or the `VIA` of its
`CONNECTED`); `+DIGI` of a station whose `HERE` line lists it and which we hear directly; a digipeater the operator
added, only within 30 minutes of a failed direct call. A call that is not answered marks its path failed, and what was
waiting is tried once by the path Auto picks next, before the usual three tries count on. A failed path stays failed
for 30 minutes (`routes.HEARD_RETRY_S`) whatever is heard that way afterwards, because hearing a station is not being
heard by it (2026-12-17: a station heard another at 12 dB that could not hear it at all); a link that comes up by that
path, opened from either end, clears the failure at once.
A link the station drops because it came up and passed nothing (`DEAD_S`, `STUCK_S`) marks its path failed in the
same way, so the next try goes another way (2026-12-18: seen on the air, a link through a relay dropped at 124 s and
tried again through the same relay).
When every way has failed since the station was last heard (direct, and each relay there is evidence for), the next
try goes the way that failed longest ago, so they take turns (2026-12-17: one failed relayed call had ruled the relay
out, and every later try went direct again). Seen on the air that day: a direct call that got no answer was followed
14 s later by a call through the relay, with nobody touching the station.

A link that comes up and then passes nothing is dropped: a link this station opened whose send buffer has not gone
down for 60 s on FM (180 s on HF), per station in the path, with nothing arriving, is ended with ABORT and the message
counts a try (`STUCK_S`, `station/varachan.py`; [ARDOP.md](ARDOP.md) has the case it came from). VARA FM's width
word in a `CONNECTED` line (NARROW, WIDE) is never part of a path.

On ARDOP an ID frame cannot name digipeaters. A relayed announce route there is a check-in: one `BURSTCALL <call> VIA
<digi> 5` per station named on the route at each keep-alive, the handshake (`HSK1`, `ID`, `RPT`, `HERE`) and nothing
else, then `DISCONNECT`. One call, no retries; only with the operator present.
