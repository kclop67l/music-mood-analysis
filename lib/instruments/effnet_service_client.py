"""Windows 侧 EffNet WSL 服务的启动、停止、状态和请求管理。"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _wsl_path(path):
    if not path:
        return path
    if path.startswith("/"):
        return path
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", path)
    if not match:
        return path
    return "/mnt/%s/%s" % (match.group(1).lower(), match.group(2).replace("\\", "/"))


def _health_url(host, port):
    return "http://%s:%d/health" % (host, int(port))


class EffnetServiceManager:
    def __init__(self, env_path, model_dir, distro="Ubuntu", host="127.0.0.1",
                 port=8765, timeout=60.0, log_path=None):
        self.env_path = env_path
        self.model_dir = model_dir
        self.distro = distro
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self.log_path = log_path or os.path.join(tempfile.gettempdir(), "effnet_service.log")
        self._process = None

    def _python_path(self):
        path = _wsl_path(self.env_path).rstrip("/")
        if path.endswith("/bin/python") or path.endswith("/python"):
            return path
        return path + "/bin/python"

    def _service_script(self):
        return _wsl_path(os.path.join(ROOT, "lib", "instruments", "effnet_service.py"))

    def _start_command(self):
        return [
            "wsl.exe", "-d", self.distro, "--",
            self._python_path(), self._service_script(),
            "--model-dir", _wsl_path(self.model_dir),
            "--host", self.host, "--port", str(self.port),
        ]

    def _request(self, path, payload=None, method=None, timeout=10.0):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            "http://%s:%d%s" % (self.host, self.port, path),
            data=data, headers=headers, method=method or ("POST" if data is not None else "GET"))
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def status(self, timeout=2.0):
        try:
            return self._request("/health", timeout=timeout)
        except Exception as exc:
            return {"status": "unavailable", "error": str(exc)}

    def start(self, wait=True):
        current = self.status()
        if current.get("status") == "ok":
            return current
        log_handle = open(self.log_path, "ab")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._process = subprocess.Popen(
                self._start_command(), stdout=log_handle, stderr=subprocess.STDOUT,
                creationflags=creationflags)
        finally:
            log_handle.close()
        if not wait:
            return {"status": "starting", "pid": self._process.pid}
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError("EffNet service exited early; see %s" % self.log_path)
            current = self.status(timeout=1.0)
            if current.get("status") == "ok":
                return current
            time.sleep(0.5)
        try:
            self._process.terminate()
        except Exception:
            pass
        raise TimeoutError("EffNet service did not become ready; see %s" % self.log_path)

    def stop(self, timeout=5.0):
        try:
            self._request("/shutdown", method="POST", timeout=2.0)
        except Exception:
            pass
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.status(timeout=1.0).get("status") != "ok":
                return {"status": "stopped"}
            time.sleep(0.3)
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
        return {"status": "stopped"}

    def analyze(self, audio_path, capabilities=None, top_k=5, min_confidence=None,
                whitelist="", blacklist=""):
        return self._request("/analyze", {
            "audio_path": _wsl_path(audio_path),
            "capabilities": capabilities or ["instrument", "voice", "genre"],
            "top_k": int(top_k),
            "min_confidence": min_confidence,
            "whitelist": whitelist,
            "blacklist": blacklist,
        }, timeout=120.0)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="EffNet WSL 服务管理")
    parser.add_argument("command", choices=("start", "stop", "status", "analyze"))
    parser.add_argument("--env-path", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--distro", default="Ubuntu")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--audio", default=None)
    parser.add_argument("--capabilities", default="instrument,voice,genre")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--min-confidence", type=float, default=None)
    parser.add_argument("--whitelist", default="")
    parser.add_argument("--blacklist", default="")
    args = parser.parse_args()
    manager = EffnetServiceManager(args.env_path, args.model_dir, args.distro,
                                   args.host, args.port)
    if args.command == "start":
        result = manager.start()
    elif args.command == "stop":
        result = manager.stop()
    elif args.command == "status":
        result = manager.status()
    else:
        if not args.audio:
            parser.error("analyze requires --audio")
        caps = [x.strip() for x in args.capabilities.split(",") if x.strip()]
        result = manager.analyze(args.audio, caps, args.top_k, args.min_confidence,
                                 args.whitelist, args.blacklist)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
