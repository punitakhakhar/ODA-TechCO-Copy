"""Start every microservice + the gateway locally (one process each, like containers).
Usage:  python run_all.py            # start (Ctrl+C to stop)
        python run_all.py --reset    # wipe databases first (re-seed catalog + customers)"""
import os, shutil, signal, subprocess, sys, time
import httpx
from common.config import DATA_DIR, PORTS

ROOT = os.path.dirname(os.path.abspath(__file__))


def main():
    if "--reset" in sys.argv and os.path.isdir(DATA_DIR):
        shutil.rmtree(DATA_DIR)
    procs = []
    for name, port in PORTS.items():
        module = "gateway.app:app" if name == "gateway" else f"services.{name}.app:app"
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", module, "--host", "0.0.0.0", "--port", str(port),
                                       "--log-level", "warning"], cwd=ROOT))
    for name, port in PORTS.items():
        for _ in range(60):
            try:
                httpx.get(f"http://127.0.0.1:{port}/" + ("api/health" if name == "gateway" else "health"), timeout=1)
                break
            except Exception:
                time.sleep(0.25)
        print(f"  {name:<12} http://localhost:{port}/docs")
    print(f"\n  Customer portal + Ops console:  http://localhost:{PORTS['gateway']}/ui/index.html\n")

    def stop(*_):
        for p in procs:
            p.terminate()
        sys.exit(0)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(1)
        for p in procs:
            if p.poll() is not None:
                print("a service exited; stopping all"); stop()


if __name__ == "__main__":
    main()
