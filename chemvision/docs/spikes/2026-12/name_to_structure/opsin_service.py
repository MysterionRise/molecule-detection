"""Parent side: one child, a lock, a hard deadline, kill + restart on timeout or crash."""
import json, os, select, subprocess, sys, threading
from pathlib import Path
class OpsinTimeout(Exception): ...
class Opsin:
    def __init__(self, deadline: float = 2.0): self.deadline, self.lock, self.p = deadline, threading.Lock(), None
    def _start(self):
        env = {k: v for k, v in os.environ.items() if k not in ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS")}
        self.p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("opsin_worker.py"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        if not select.select([self.p.stdout], [], [], 30)[0] or not self.p.stdout.readline(): self._stop(); raise RuntimeError("worker did not start")
    def _stop(self):
        if self.p: self.p.kill(); self.p.wait(); self.p = None
    def parse(self, name: str) -> dict:
        with self.lock:
            if self.p is None or self.p.poll() is not None: self._start()
            self.p.stdin.write(json.dumps(name).encode() + b"\n"); self.p.stdin.flush()
            if not select.select([self.p.stdout], [], [], self.deadline)[0]: self._stop(); raise OpsinTimeout(name[:80])
            line = self.p.stdout.readline()
            if not line: self._stop(); raise OpsinTimeout("worker exited (out of memory)")
            return json.loads(line)
