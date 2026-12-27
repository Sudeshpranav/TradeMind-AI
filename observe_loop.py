"""Optional single-writer observer for an already-owned always-on Linux host.
Do not operate simultaneously with GitHub Actions or share a mutable ledger."""
import fcntl, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def delay_to_boundary(now):
    # One minute after each candle boundary.
    return (60-(now%300))%300 or 300
def main():
    with (ROOT/".observer.lock").open("w") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while True:
            try:
                result=subprocess.run([sys.executable,str(ROOT/"run.py")],cwd=ROOT,check=False,timeout=240)
                if result.returncode==10:return 0
                if result.returncode:print("Observation failed; retry at next boundary",flush=True)
            except subprocess.TimeoutExpired:
                print("Observation timed out; retry at next boundary",flush=True)
            time.sleep(delay_to_boundary(time.time()))
if __name__=="__main__":
    try:raise SystemExit(main())
    except BlockingIOError:raise SystemExit("Observer already running")
