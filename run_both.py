#!/usr/bin/env python3
# Starts RA7 CONTROL website and Telegram bot as separate child processes.
# If either exits, the other is stopped too.
import os, signal, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROGRAMS = [
    ("RA7 CONTROL website", ROOT / "RA7_CONTROL", "main.py"),
    ("Telegram bot", ROOT / "Botsp--main", "login.py"),
]
children = []
stopping = False

def stop_all():
    global stopping
    if stopping:
        return
    stopping = True
    for name, proc in children:
        if proc.poll() is None:
            print(f"[STOP] {name}", flush=True)
            proc.terminate()
    deadline = time.time() + 12
    for name, proc in children:
        if proc.poll() is None:
            try: proc.wait(timeout=max(0.1, deadline-time.time()))
            except subprocess.TimeoutExpired: proc.kill()

def on_signal(signum, frame):
    stop_all()
    raise SystemExit(128 + signum)

def main():
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    for name, folder, entry in PROGRAMS:
        if not (folder / entry).is_file():
            raise SystemExit(f"[ERROR] Missing {folder / entry}")
    try:
        for name, folder, entry in PROGRAMS:
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            print(f"[START] {name}", flush=True)
            proc = subprocess.Popen([sys.executable, entry], cwd=str(folder), env=env)
            children.append((name, proc))
        while True:
            for name, proc in children:
                code = proc.poll()
                if code is not None:
                    print(f"[EXIT] {name} stopped ({code}); stopping the other process.", flush=True)
                    stop_all()
                    return code or 1
            time.sleep(1)
    finally:
        stop_all()

if __name__ == "__main__":
    raise SystemExit(main())
