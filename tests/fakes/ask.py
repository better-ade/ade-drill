#!/usr/bin/env python3
"""A program that asks, for the tests (story D8): each [how, question] of the JSON list in $FAKE_ASK in turn, on its
terminal, then what it got into $FAKE_GOT: a JSON list, one entry per question, then what was typed after the last one.
  key   ade's yes/no at a colour terminal (U11, ask_yn_key): line mode and echo off, one key read, then "yes" or "no"
        and a new line, in the same write as the next question (ade can be that quick)
  line  a line prompt (read -r): the key is echoed, the answer is the line, taken at Enter
A question with nothing typed within 5 s gets "" (it was not answered)."""
import json, os, select, termios

asks = json.load(open(os.environ["FAKE_ASK"])); got = []; said = ""
line = termios.tcgetattr(0); key = termios.tcgetattr(0)
key[3] &= ~(termios.ICANON | termios.ECHO); key[6][termios.VMIN] = 1; key[6][termios.VTIME] = 0
for how, q in asks:
    termios.tcsetattr(0, termios.TCSANOW, key if how == "key" else line)   # TCSANOW: what was typed before stays typed
    os.write(1, (said + q + " ").encode()); said = ""
    if not select.select([0], [], [], 5)[0]: got.append(""); said = "\n"; continue
    if how == "key": k = os.read(0, 1).decode(); said = ("yes" if k == "y" else "no") + "\n"   # Enter: the default, no
    else: k = os.read(0, 1024).decode()
    got.append(k)
os.write(1, said.encode())
termios.tcsetattr(0, termios.TCSANOW, key)
got.append(os.read(0, 1024).decode() if select.select([0], [], [], 1)[0] else "")   # what is left in the terminal
with open(os.environ["FAKE_GOT"], "w") as f: json.dump(got, f)
