"""Loopback health probe without weakening the external Host allowlist."""
import json
import os
import urllib.request

from . import __version__
from .config import Config


def check():
    cfg = Config.from_env()
    # Honor the explicitly configured authority; no implicit public Host exception.
    host = "127.0.0.1" if cfg.host_allowed("127.0.0.1") else cfg.allowed_hosts[0]
    port = int(os.environ.get("SPDTAG_PORT", "8080"))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"Host": host})
    with opener.open(request, timeout=3) as response:
        payload = json.load(response)
    if payload.get("ok") is not True or payload.get("version") != __version__:
        raise RuntimeError("application health probe unsuccessful")


if __name__ == "__main__":
    check()
