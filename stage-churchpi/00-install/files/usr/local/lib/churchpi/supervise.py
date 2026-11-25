#!/usr/bin/python3
"""Restart one graphical helper, terminating its process group on session exit."""
import os
import signal
import subprocess
import sys
import time


def main(command):
    child = None
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True
        if child is not None and child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        child = subprocess.Popen(command, start_new_session=True)
        while child.poll() is None:
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                if stopping:
                    try:
                        child.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
        if not stopping:
            print(f"Graphical helper exited ({child.returncode}): {command!r}; restarting",
                  flush=True)
            time.sleep(3)
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: supervise.py command [arguments...]")
    sys.exit(main(sys.argv[1:]))
