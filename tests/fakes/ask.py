#!/usr/bin/env python3
"""A program that asks, for the tests (story D8): each [how, question] of the JSON list in $FAKE_ASK in turn, on its
terminal, then what it got into $FAKE_GOT: a JSON list, one entry per question, then what was typed after the last one.
  key     ade's yes/no at a colour terminal (U11, ask_yn_key): line mode and echo off, one key read, then "yes" or "no"
          and a new line, in the same write as the next question (ade can be that quick)
  line    a line prompt (read -r): the key is echoed, the answer is the line, taken at Enter
  wizard  a screen of ade's set-up wizard (A60, wiz_next; story D11): the question is what Enter does ("start",
          "next"). Keys typed before the screen shows are dropped, as ade drops them; the screen clears (as many new
          lines as the terminal is high, then ESC[H ESC[J), shows its title bar and ends with
          "Enter: <what>   Ctrl-C: stop (ade setup comes back here)"; keys are read until Enter or Space. Its entry is
          the dropped keys, then the keys read: "\\n" when the screen got Enter, after it showed, and nothing else
A question with nothing typed within 5 s gets "" (it was not answered)."""
import json, os, select, termios

asks = json.load(open(os.environ["FAKE_ASK"])); got = []; said = ""
line = termios.tcgetattr(0); key = termios.tcgetattr(0)
key[3] &= ~(termios.ICANON | termios.ECHO); key[6][termios.VMIN] = 1; key[6][termios.VTIME] = 0
for how, q in asks:
    termios.tcsetattr(0, termios.TCSANOW, line if how == "line" else key)   # TCSANOW: what was typed before stays typed
    if how == "wizard":
        dropped = b""
        while select.select([0], [], [], 0)[0]: dropped += os.read(0, 4096)
        bar = "Welcome" if q == "start" else "Step %d of 7" % sum(1 for h, _ in asks[:len(got)] if h == "wizard")
        os.write(1, (said + "\n" * 24 + "\x1b[H\x1b[J\x1b[7m %-*s%s \x1b[0m\n\n\x1b[2mEnter: %s   Ctrl-C: stop (ade setup comes back here)\x1b[0m"
                     % (78 - len(bar), "ADE set-up", bar, q)).encode()); said = ""
        keys = b""
        while select.select([0], [], [], 5)[0]:
            k = os.read(0, 1); keys += k
            if k in (b"\r", b"\n", b" "): break
        got.append((dropped + keys).decode()); said = "\n"; continue
    os.write(1, (said + q + " ").encode()); said = ""
    if not select.select([0], [], [], 5)[0]: got.append(""); said = "\n"; continue
    if how == "key": k = os.read(0, 1).decode(); said = ("yes" if k == "y" else "no") + "\n"   # Enter: the default, no
    else: k = os.read(0, 1024).decode()
    got.append(k)
os.write(1, said.encode())
termios.tcsetattr(0, termios.TCSANOW, key)
got.append(os.read(0, 1024).decode() if select.select([0], [], [], 1)[0] else "")   # what is left in the terminal
with open(os.environ["FAKE_GOT"], "w") as f: json.dump(got, f)
