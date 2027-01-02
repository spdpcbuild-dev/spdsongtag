#!/usr/bin/env python3
"""Guarded deployment of the audited 0.7.8-beta.1 image, with the public tag.

Use a clean checkout of the exact approved runtime revision. The source
updater is fingerprinted, then a narrowly checked adaptation keeps the GHCR
tag in the container config for update watchers. No live container is changed
by importing this module. The original drain/backup/rollback checks stay intact.
"""
import hashlib
from pathlib import Path
import sys

SOURCE = "4e1c1896345ab61e6d056068697ebf95db558ad0"
DIGEST = "sha256:68c527b159d64ae739ededc666937359c0721200af08e055ceca081210fafcbd"
UPDATER_BLOB = "1d6cd57ecdfcce2ed4336fa3160ea47bb28a86d9"
TAG = "ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1"


def patched_source(raw: bytes) -> str:
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if blob != UPDATER_BLOB:
        raise ValueError("The source updater is not the audited revision")
    source = raw.decode("utf-8")
    replacements = (
        ('    local = "spdsongtag:beta-" + sha', '    local = REPOSITORY + ":" + VERSION'),
        ('            return local, image["Id"]', '            require(image_inspect(local)["Id"] == image["Id"], "Public tag is not the verified image")\n            return local, image["Id"]'),
        ('        if old_id == image_id and not migrating:', '        if old_id == image_id and not migrating and initial["Config"].get("Image") == name:'),
        ('        print("Stopping only SPDsongtag, then making a full private /data backup.", flush=True)', '        require(image_inspect(name)["Id"] == image_id, "Public tag changed before stopping; retry later")\n        print("Stopping only SPDsongtag, then making a full private /data backup.", flush=True)'),
        ('            new_start_attempted = True\n            command(*selected', '            require(image_inspect(name)["Id"] == image_id, "Public tag changed before recreation; retry later")\n            new_start_attempted = True\n            command(*selected'),
        ('            verify_upgrade(current, inspect(CONTAINER), before_state, image_id, expected_env, PROJECT, service, expected_process)', '            verify_upgrade(current, inspect(CONTAINER), before_state, image_id, expected_env, PROJECT, service, expected_process)\n            require(inspect(CONTAINER)["Config"].get("Image") == name, "Container is not using the verified public tag")'),
    )
    for old, new in replacements:
        if source.count(old) != 1:
            raise ValueError("Unexpected updater structure; no deployment")
        source = source.replace(old, new, 1)
    return source


def main() -> None:
    if len(sys.argv) != 4 or sys.argv[1] != SOURCE or sys.argv[3] != DIGEST:
        raise SystemExit("Use the exact source SHA and audited manifest digest from the deployment guide")
    repo = Path(sys.argv[2]).resolve()
    path = repo / "scripts" / "deploy_local_dev.py"
    code = compile(patched_source(path.read_bytes()), str(path), "exec")
    exec(code, {"__name__": "__main__", "__file__": str(path)})


if __name__ == "__main__":
    main()
