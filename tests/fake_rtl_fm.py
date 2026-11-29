#!/usr/bin/env python3
"""Simuliert rtl_fm: gibt nur Audio aus, wenn die Frequenz 'aktiv' ist und der Squelch niedrig genug."""
import os, sys, time, math, struct

args = sys.argv[1:]
def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default

with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(" ".join(args) + "\n")

freq = int(opt("-f"))
squelch = int(opt("-l", "0"))
print("Found 1 device(s):", file=sys.stderr, flush=True)
if freq == 999000000:
    print("No supported devices found.", file=sys.stderr, flush=True)
    sys.exit(1)

active = {int(x) for x in os.environ.get("FAKE_ACTIVE", "").split(",") if x}
limit = int(os.environ.get("FAKE_LIMIT", "300"))
out = sys.stdout.buffer
if freq in active and (squelch == 0 or squelch < limit):
    rate = 32000
    n = 2048
    t0 = time.monotonic()
    sent = 0
    phase = 0
    while True:
        samples = [int(12000 * math.sin(2 * math.pi * 440 * (phase + i) / rate)) for i in range(n)]
        phase += n
        out.write(struct.pack("<%dh" % n, *samples)); out.flush()
        sent += n
        delay = t0 + sent / rate / float(os.environ.get("FAKE_SPEED", "1")) - time.monotonic()
        if delay > 0:
            time.sleep(delay)
else:
    while True:
        time.sleep(1)
