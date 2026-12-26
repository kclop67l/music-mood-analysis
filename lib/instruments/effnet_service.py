#!/usr/bin/env python3
"""Discogs-EffNet 器乐/风格推理常驻服务（在 WSL/Linux 中运行）。"""

import argparse
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import essentia.standard as es

HEADS = {
    "instrument": {
        "file": "classification-heads/mtg_jamendo_instrument/mtg_jamendo_instrument-discogs-effnet-1.pb",
        "input": "model/Placeholder",
        "output": "model/Sigmoid",
        "activation": "none",
        "aggregate": "mean",
    },
    "voice": {
        "file": "classification-heads/voice_instrumental/voice_instrumental-discogs-effnet-1.pb",
        "input": "model/Placeholder",
        "output": "model/dense_1/BiasAdd",
        "activation": "softmax",
        "aggregate": "mean",
    },
    "genre_primary": {
        "file": "classification-heads/genre_dortmund/genre_dortmund-discogs-effnet-1.pb",
        "input": "model/Placeholder",
        "output": "model/dense_1/BiasAdd",
        "activation": "softmax",
        "aggregate": "mean",
    },
    "genre_detailed": {
        "file": "classification-heads/genre_discogs400/genre_discogs400-discogs-effnet-1.pb",
        "input": "serving_default_model_Placeholder",
        "output": "PartitionedCall",
        "activation": "none",
        "aggregate": "mean",
    },
}


def _label(value):
    if isinstance(value, (list, tuple)) and value:
        return str(value[0])
    return str(value)


def _wsl_path(path):
    if not path:
        return path
    if path.startswith("/"):
        return path
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", path)
    if not m:
        return path
    rest = m.group(2).replace("\\", "/")
    return "/mnt/%s/%s" % (m.group(1).lower(), rest)


def _parse_names(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value).split(",") if item.strip()]


class EffnetService:
    def __init__(self, model_dir, capabilities):
        self.model_dir = os.path.abspath(model_dir)
        self.capabilities = list(capabilities)
        self._lock = threading.Lock()
        self.loaded = False
        self.load_error = None
        self.labels = {}
        self._load()

    def _head_path(self, key, suffix):
        base = HEADS[key]["file"]
        if base.endswith(".pb"):
            base = base[:-3]
        return os.path.join(self.model_dir, base + suffix)

    def _load(self):
        try:
            if not os.path.isdir(self.model_dir):
                raise RuntimeError("model directory not found: %s" % self.model_dir)
            required = {
                "feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb",
                "feature-extractors/discogs-effnet/discogs-effnet-bs64-1.json",
            }
            for key in self._head_keys():
                required.add(HEADS[key]["file"])
                required.add(self._head_path(key, ".json").replace(self.model_dir + os.sep, ""))
            missing = [rel for rel in sorted(required)
                       if not os.path.isfile(os.path.join(self.model_dir, rel))]
            if missing:
                raise RuntimeError("missing model files: " + ", ".join(missing))
            for key in self._head_keys():
                labels = json.load(open(self._head_path(key, ".json"), encoding="utf-8"))["classes"]
                self.labels[key] = [_label(item) for item in labels]
            self.loaded = True
        except Exception as exc:
            self.load_error = str(exc)
            raise

    def _head_keys(self):
        keys = []
        if "instrument" in self.capabilities:
            keys.append("instrument")
        if "voice" in self.capabilities:
            keys.append("voice")
        if "genre" in self.capabilities:
            keys.extend(("genre_primary", "genre_detailed"))
        return keys

    def _embedding(self, audio_path):
        path = _wsl_path(audio_path)
        if not os.path.isfile(path):
            raise RuntimeError("audio file not found: %s" % path)
        audio = es.MonoLoader(filename=path, sampleRate=16000)()
        embedding = np.array(es.TensorflowPredictEffnetDiscogs(
            graphFilename=os.path.join(
                self.model_dir, "feature-extractors/discogs-effnet/discogs-effnet-bs64-1.pb"),
            output="PartitionedCall:1")(audio))
        if embedding.ndim == 1:
            embedding = embedding.reshape(1, -1)
        return embedding

    def _head_values(self, key, embedding, top_k, min_confidence):
        spec = HEADS[key]
        graph = os.path.join(self.model_dir, spec["file"])
        values = np.array(es.TensorflowPredict2D(
            graphFilename=graph, input=spec["input"], output=spec["output"])(embedding))
        if values.ndim == 1:
            values = values.reshape(1, -1)
        if spec["activation"] == "softmax":
            exp = np.exp(values - values.max(axis=1, keepdims=True))
            values = exp / exp.sum(axis=1, keepdims=True)
        mean = values.mean(axis=0)
        labels = self.labels[key]
        items = [{"label": labels[i], "p": round(float(mean[i]), 6)}
                 for i in range(len(labels))]
        items.sort(key=lambda item: item["p"], reverse=True)
        if min_confidence is not None:
            items = [item for item in items if item["p"] >= min_confidence]
        if top_k is not None:
            items = items[:top_k]
        return items

    def analyze(self, request):
        capabilities = request.get("capabilities") or ["instrument", "voice", "genre"]
        unknown = [name for name in capabilities
                   if name not in ("instrument", "voice", "genre")]
        if unknown:
            raise RuntimeError("unsupported capabilities: " + ", ".join(unknown))
        disabled = [name for name in capabilities if name not in self.capabilities]
        if disabled:
            raise RuntimeError("service not started with capabilities: " + ", ".join(disabled))
        if not self.loaded:
            raise RuntimeError(self.load_error or "model not loaded")
        embedding = self._embedding(request.get("audio_path", ""))
        top_k = request.get("top_k", 5)
        min_confidence = request.get("min_confidence")
        result = {
            "status": "ok",
            "backend": "effnet",
            "taxonomy": {
                "instrument": "mtg_jamendo_instrument_40",
                "voice": "voice_instrumental_2",
                "genre_primary": "genre_dortmund_9",
                "genre_detailed": "genre_discogs400_400",
            },
            "embedding": {"windows": int(embedding.shape[0]), "dim": int(embedding.shape[1])},
            "capabilities": capabilities,
        }
        if "instrument" in capabilities:
            items = self._head_values("instrument", embedding, top_k, min_confidence)
            whitelist = set(_parse_names(request.get("whitelist")))
            blacklist = set(_parse_names(request.get("blacklist")))
            if whitelist:
                items = [item for item in items if item["label"] in whitelist]
            if blacklist:
                items = [item for item in items if item["label"] not in blacklist]
            result["instruments"] = items
        if "voice" in capabilities:
            result["voice"] = self._head_values("voice", embedding, None, None)
        if "genre" in capabilities:
            result["genres"] = {
                "primary": {
                    "taxonomy": "genre_dortmund_9",
                    "items": self._head_values("genre_primary", embedding, top_k, min_confidence),
                },
                "detailed": {
                    "taxonomy": "genre_discogs400_400",
                    "items": self._head_values("genre_detailed", embedding, top_k, min_confidence),
                },
            }
        return result


def make_handler(service, stop_event):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            sys.stderr.write("[effnet-service] " + fmt % args + "\n")
            sys.stderr.flush()

        def _json(self, code, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") == "/health":
                self._json(200, {
                    "status": "ok" if service.loaded else "error",
                    "backend": "effnet",
                    "loaded": service.loaded,
                    "load_error": service.load_error,
                    "model_dir": service.model_dir,
                    "capabilities": service.capabilities,
                })
                return
            self._json(404, {"status": "error", "error": "not found"})

        def do_POST(self):
            path = self.path.rstrip("/")
            if path == "/shutdown":
                self._json(200, {"status": "stopping"})
                stop_event.set()
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if path != "/analyze":
                self._json(404, {"status": "error", "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                request = json.loads(self.rfile.read(length).decode("utf-8"))
                self._json(200, service.analyze(request))
            except Exception as exc:
                self._json(400, {"status": "error", "error": str(exc)})

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description="Discogs-EffNet 器乐/风格服务")
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--capabilities", default="instrument,voice,genre")
    args = parser.parse_args(argv)
    capabilities = [name.strip() for name in args.capabilities.split(",") if name.strip()]
    service = EffnetService(args.model_dir, capabilities)
    stop_event = threading.Event()
    handler = make_handler(service, stop_event)
    server = ThreadingHTTPServer((args.host, args.port), handler)
    server.daemon_threads = True
    print("effnet service listening on http://%s:%d" % (args.host, args.port), flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
