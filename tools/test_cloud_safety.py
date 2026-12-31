"""The cloud's money and secrets (review 2026-12-11, backend-engine №5, 6, 7, 23). No network: RunPod's API, the
studio's state and keys are stand-ins in memory.

- «Удалить ключ» with a rented server: refused (409) with a message; a refused key while a server runs is said, not
  swallowed;
- a pod create whose answer is lost (timeout): the pod and the disk are found by their unique name and removed; an
  answer without an id cleans up too; the «creating» mark in cloud.json is cleared only once the cleanup worked;
- the HF token: sealed on disk (not the plain text), read back, an old plain file sealed on first read; the installer
  reads the sealed file; a redirect off huggingface.co drops Authorization, one on it keeps it.

    .venv/Scripts/python.exe tools/test_cloud_safety.py
"""
from __future__ import annotations

import asyncio
import copy
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import HTTPException  # noqa: E402

from app import downloads  # noqa: E402
from app.cloud import api, keys, manager, state  # noqa: E402
from app.cloud.providers import ProviderError  # noqa: E402
from app.cloud.providers.runpod import RunPod  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


# ----- the state in memory -----
STORE: dict = {"d": {**copy.deepcopy(state.DEFAULT)}}
state.load = lambda: copy.deepcopy({**state.DEFAULT, **STORE["d"]})
state.save = lambda d: STORE.__setitem__("d", copy.deepcopy(d))
state.apply = lambda d=None: None
forgot: list = []
keys.forget = lambda p: forgot.append(p)

# 1. the key can't go while a server is rented
STORE["d"] = {"mode": "cloud", "provider": "runpod", "pod": {"id": "p1"}}
try:
    asyncio.run(api.delete_key())
    check(False, "delete the key with a server: refused")
except HTTPException as e:
    check(e.status_code == 409 and "сервер" in str(e.detail).lower() or "server" in str(e.detail).lower() and not forgot,
          f"delete the key with a server: 409, the key kept ({e.status_code})")
STORE["d"] = {"mode": "local", "provider": "runpod", "pod": None}
asyncio.run(api.delete_key())
check(forgot == ["runpod"], "without a server the key is deleted")

# 2. a refused key while the server runs: LIVE["problem"], not silence
STORE["d"] = {"mode": "cloud", "provider": "runpod", "pod": {"id": "p1", "url": ""}}


def no_key(d=None):
    raise ProviderError("key", "RunPod 401: unauthorized")


manager.provider = no_key
manager.console.event = lambda *a, **k: None
manager.LIVE.update(status="running", checked=0.0, problem=None)
asyncio.run(manager.refresh())
check(bool(manager.LIVE.get("problem")) and "автоостановка" in manager.LIVE["problem"].lower() or "auto-stop" in (manager.LIVE["problem"] or ""),
      "a refused key: the header gets a problem line about the auto-stop")
check(manager.status()["live"].get("problem") == manager.LIVE["problem"], "status() carries it to the page")

# 3. RunPod create: the pod's answer is lost
calls: list = []


class FakeRunPod(RunPod):
    def __init__(self, pod_answer):
        super().__init__("k")
        self.pod_answer = pod_answer

    def _req(self, method, path, body=None, timeout=60):
        calls.append((method, path))
        if method == "POST" and path == "/v2/network-volumes":
            return {"id": "v1"}
        if method == "POST" and path == "/v2/pods":
            if isinstance(self.pod_answer, Exception):
                raise self.pod_answer
            return self.pod_answer
        if method == "GET" and path == "/v2/pods":
            return [{"id": "p9", "name": "remiqora-video-abcd"}, {"id": "p0", "name": "someone-else"}]
        if method == "GET" and path == "/v2/network-volumes":
            return [{"id": "v1", "name": "remiqora-video-abcd"}, {"id": "v0", "name": "other"}]
        return {}


from app.cloud.providers.base import Gpu  # noqa: E402
gpu = Gpu(id="g", name="G", memory=96, price=1.0, availability="high", datacenters=[{"id": "EU", "name": "EU", "availability": "high"}])
try:
    FakeRunPod(ProviderError("net", "RunPod: timed out")).create(name="remiqora-video-abcd", gpu=gpu, disk_gb=50, image="i", env={})
    check(False, "a lost pod answer raises")
except ProviderError as e:
    check(e.code == "net", "a lost pod answer: the error goes up")
check(("POST", "/v2/pods/p9/action") in calls and ("DELETE", "/v2/network-volumes/v1") in calls
      and ("POST", "/v2/pods/p0/action") not in calls and ("DELETE", "/v2/network-volumes/v0") not in calls,
      "the pod and the disk of that name are removed, nothing else")
calls.clear()
try:
    FakeRunPod({"oops": True}).create(name="remiqora-video-abcd", gpu=gpu, disk_gb=50, image="i", env={})
    check(False, "an answer without an id raises")
except ProviderError:
    check(("DELETE", "/v2/network-volumes/v1") in calls, "an answer without an id: cleaned up by name too")

# 4. the «creating» mark: cleared only when the cleanup worked
cleaned: list = []


class P:
    def __init__(self, ok):
        self.ok = ok

    def cleanup(self, name):
        cleaned.append(name)
        if not self.ok:
            raise ProviderError("net", "down")


STORE["d"] = {"mode": "local", "provider": "runpod", "pod": None, "creating": {"name": "remiqora-video-x1", "provider": "runpod"}}
asyncio.run(manager._cleanup_creating(P(False)))
check(cleaned == ["remiqora-video-x1"] and STORE["d"].get("creating"), "cleanup failed: the mark stays for the next start")
asyncio.run(manager._cleanup_creating(P(True)))
check(not STORE["d"].get("creating"), "cleanup worked: the mark is gone")

# ----- the HF token -----
tmp = Path(tempfile.mkdtemp(prefix="rv-ctest-"))
downloads.TOKEN_FILE = tmp / "hf_token"
downloads.set_token("hf_secretTOKEN123")
raw = downloads.TOKEN_FILE.read_bytes()
check(b"hf_secretTOKEN123" not in raw if sys.platform == "win32" else raw.startswith(keys.SEALED), "the token is sealed on disk")
check(downloads._token() == "hf_secretTOKEN123", "and read back")
downloads.TOKEN_FILE.write_text("hf_oldPlain", encoding="utf-8")
check(downloads._token() == "hf_oldPlain" and downloads.TOKEN_FILE.read_bytes().startswith(keys.SEALED), "an old plain token is sealed on first read")
import install_models  # noqa: E402
check(install_models._unseal(downloads.TOKEN_FILE.read_bytes()) == "hf_oldPlain", "the installer reads the sealed token")

h = downloads._AuthStaysHome()
req = urllib.request.Request("https://huggingface.co/org/m/resolve/main/f.safetensors", headers={"Authorization": "Bearer hf_x"})
away = h.redirect_request(req, None, 302, "Found", {}, "https://cdn-lfs.hf.co/signed?x=1")
home = h.redirect_request(req, None, 302, "Found", {}, "https://huggingface.co/api/other")
check(not any(k.lower() == "authorization" for k in away.headers), "a redirect to the CDN loses the token")
check(any(k.lower() == "authorization" for k in home.headers), "a redirect on huggingface.co keeps it")
ih = install_models._AuthStaysHome()
check(not any(k.lower() == "authorization" for k in ih.redirect_request(req, None, 302, "Found", {}, "https://cas-bridge.xethub.hf.co/x").headers),
      "the installer's downloader drops it too")

print("failed:", failed)
sys.exit(1 if failed else 0)
