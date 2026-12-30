#!/usr/bin/env python3
"""Read-only, offline image review: counts/categories only, never raw values.

Run against one already-present local Docker image or one image-save archive.
No pull, container startup, mounts, image extraction, registry writes or external calls.
Repeat for each architecture; this is a bounded pattern review, not an SBOM/security proof.
"""
import argparse
import base64
import io
import hashlib
import json
import re
import subprocess
import tarfile
from collections import Counter
from pathlib import PurePosixPath

LIMIT=8*1024*1024
SECRET_PATTERNS={
    "recognizable_token":rb"\b(?:gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{35,}|xox[baprs]-[A-Za-z0-9-]{15,}|AKIA[A-Z0-9]{16}|ASIA[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{33,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,})\b",
    "private_key_block":rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----[\r\n]+(?:[A-Za-z0-9+/=]{20,}[\r\n]+){2,}-----END (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----",
    "private_key_marker":rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----",
    "credential_webhook":rb"https://(?:discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]+|hooks\.slack\.com/services/[A-Z0-9/]+|api\.telegram\.org/bot\d+:[A-Za-z0-9_-]+)",
}
PRIVATE_APP_PATTERNS={
    "private_domain":rb"\b(?:[a-z0-9-]+\.)+(?:local|lan|internal|home|tailnet)\b",
    "private_network":rb"\b(?:192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|10\.(?:\d{1,3}\.){2}\d{1,3})\b",
    "private_home_path":rb"/home/(?!app\b|spdtag\b)[A-Za-z0-9_-]+/",
}
ENV_SECRET=re.compile(r"(?:token|secret|password|passwd|api[_-]?key|private[_-]?key|credential)",re.I)
APP_PREFIX="app/"
# Public known-answer test fixtures from upstream GnuTLS 3.7.9 and 3.8.9
# lib/crypto-selftests-pk.c; store normalized PEM SHA-256 only, never key bytes.
GNUTLS_PUBLIC_SELFTEST_HASHES = {"d039c8119a029ab9f9c83c04d67002d887b6bc6026c4264402ab27cdf24cf138","7c4c63ee462e0e700cd9e29c8e0f730b3f1b484c4abdd83f1e69fcd477c061fa","91ea1699ff6b1a34b4a1d500a9c75a808441e47b9ea68da6fb0195e01ce1dc61","ef237ea8db4f2ae9ee100e8ced96d29b5dceb0e6a948443e6b8a00b1791f9ec9","fa0b06a72461ec0a963dcfccb8d5b61bd88a6074fc7271573bff68ab86b8c1af","a4d138d7ef9748464117b44fb9c0a4b5b85a1599a127d02690abaa96d03c16e6","fed7079dd4491609e4c996e232f366ac434fa4cc9df19df363391d079d470964"}
LIBSSH_PUBLIC_ALGORITHMS = {
    b"sk-ecdsa-sha2-nistp256", b"sk-ecdsa-sha2-nistp256-cert-v01",
    b"sk-ssh-ed25519", b"sk-ssh-ed25519-cert-v01",
}
def categories(data,application=False,path=None):
    found=set()
    for name,p in SECRET_PATTERNS.items():
        if re.search(p,data,re.I):found.add(name)
    if application:
        for name,p in PRIVATE_APP_PATTERNS.items():
            if re.search(p,data,re.I):found.add(name)
    # Resolve exact known public constants, not any other string in these files.
    if path and path.endswith(("/libgnutls.so.30.34.3","/libgnutls.so.30.40.3")) and "private_key_block" in found:
        blocks=list(re.finditer(SECRET_PATTERNS["private_key_block"],data,re.I))
        if blocks and all(hashlib.sha256(m.group().replace(b"\r\n",b"\n")).hexdigest() in GNUTLS_PUBLIC_SELFTEST_HASHES for m in blocks):
            found.remove("private_key_block")
            found.add("public_gnutls_selftest_fixture")
    if path and path.endswith(("/libssh-gcrypt.so.4.9.6","/libssh.so.4.10.5","/libssh.so.4.12.0")) and "recognizable_token" in found:
        tokens=list(re.finditer(SECRET_PATTERNS["recognizable_token"],data,re.I))
        if tokens and all(m.group() in LIBSSH_PUBLIC_ALGORITHMS for m in tokens):
            found.remove("recognizable_token")
            found.add("public_ssh_algorithm_identifier")
    if path=="app/backend/spdsongtag/covers.py" and "private_domain" in found:
        matches=list(re.finditer(PRIVATE_APP_PATTERNS["private_domain"],data,re.I))
        if matches and all(m.group()==b"self.local" for m in matches):
            found.remove("private_domain")
            found.add("source_identifier_not_address")
    return found

def safe_origin(path):
    # Print only known runtime/dependency path namespaces (never file content).
    # All other paths become non-reversible identifiers.
    prefixes=("app/backend/spdsongtag/","app/frontend/dist/","usr/local/lib/python3.12/","usr/lib/","lib/","usr/share/doc/")
    if path.startswith(prefixes) and re.fullmatch(r"[A-Za-z0-9_./+@-]{1,240}",path) and not categories(path.encode(),True):
        return path
    return "path-sha256:"+hashlib.sha256(path.encode()).hexdigest()[:16]

def record(found,counters,findings,path):
    for name in sorted(found):
        counters[name]+=1
        findings.append({"category":name,"origin":safe_origin(path)})

def scan_content(data,counters,application=False):
    for name in categories(data,application):counters[name]+=1

def parse_config(data,counters,expected_revision,expected_version,findings,expected_arch):
    try: obj=json.loads(data)
    except (ValueError,UnicodeDecodeError):return
    if not isinstance(obj,dict):return
    config=obj.get("config",obj.get("Config"))
    if not isinstance(config,dict):return
    arch=obj.get("architecture") or obj.get("Architecture")
    os_name=obj.get("os") or obj.get("Os")
    if arch=="unknown" and os_name=="unknown" and not any(config.get(k) for k in ("Env","Labels","Cmd","Entrypoint")):
        counters["attestation_configs"]+=1
        return
    if not arch or not os_name:return
    counters["image_configs"]+=1
    labels=config.get("Labels") or {}
    if labels.get("org.opencontainers.image.revision")!=expected_revision:counters["revision_mismatch"]+=1
    if labels.get("org.opencontainers.image.version")!=expected_version:counters["version_mismatch"]+=1
    if not config.get("User") or config.get("User") in ("root","0","0:0"):counters["unexpected_runtime_user"]+=1
    if arch not in {"amd64","arm64"} or os_name!="linux" or (expected_arch and arch!=expected_arch):counters["unexpected_architecture"]+=1
    else:counters["arch_"+arch]+=1
    for env in config.get("Env") or []:
        key,_,value=env.partition("=")
        if ENV_SECRET.search(key) and value:counters["secret_named_image_env"]+=1
    record(categories(data),counters,findings,"image-config")

def remember_apk_checksums(data, package_checksums):
    # APK installed db F/R/Z records; only exact Q1 (SHA1) / Q2 (SHA256)
    # file digests. This is corroboration, not package signature verification.
    pkg=version=directory=filename=None
    for line in data.decode("utf-8","replace").splitlines():
        if not line:
            pkg=version=directory=filename=None
        elif line.startswith("P:"):
            pkg=line[2:];directory=filename=None
        elif line.startswith("V:"):
            version=line[2:]
        elif line.startswith("F:"):
            directory=line[2:];filename=None
        elif line.startswith("R:"):
            filename=line[2:]
        elif line.startswith("Z:Q") and pkg and version and directory is not None and filename:
            if not re.fullmatch(r"[a-zA-Z0-9+._~-]+",pkg) or not re.fullmatch(r"[a-zA-Z0-9+._~:-]+",version):
                continue
            path=str(PurePosixPath(directory,filename))
            if path.startswith("/") or ".." in PurePosixPath(path).parts or "/" in filename:
                continue
            kind=line[2:4]
            algorithm,length={"Q1":("sha1",20),"Q2":("sha256",32)}.get(kind,(None,0))
            if not algorithm:continue
            try: raw=base64.b64decode(line[4:],validate=True)
            except ValueError:continue
            if len(raw)==length:
                package_checksums.setdefault(path,set()).add((f"apk:{pkg}@{version}",algorithm,raw.hex()))

def scan_layer(stream,counters,files,findings,package_checksums,flagged_hashes):
    with tarfile.open(fileobj=stream,mode="r|*") as layer:
        counters["layers"]+=1
        for member in layer:
            if not member.isfile():continue
            p=str(PurePosixPath(member.name.lstrip("/")))
            while p.startswith("./"):p=p[2:]
            counters["regular_layer_files"]+=1
            app=p.startswith(APP_PREFIX)
            if app:
                counters["app_layer_files"]+=1
                files.add(p)
                parts=PurePosixPath(p).parts
                if any(x in (".git",".env","admin-password","id_rsa","id_ed25519") for x in parts) or p.endswith((".sqlite",".sqlite3",".db",".key")):
                    counters["unexpected_app_file"]+=1
            if p.startswith(("data/","music/")) and not PurePosixPath(p).name.startswith(".wh."):
                counters["nonempty_data_or_music_layer"]+=1
            handle=layer.extractfile(member)
            if handle is not None:
                # Stream whole files (including large binaries). Preserve overlap
                # across chunks so bounded markers cannot straddle a boundary.
                found=set();overlap=b""; digests={"md5":hashlib.md5(usedforsecurity=False),"sha1":hashlib.sha1(usedforsecurity=False),"sha256":hashlib.sha256()}
                is_dpkg=p.startswith("var/lib/dpkg/info/") and p.endswith(".md5sums")
                is_apk=p=="lib/apk/db/installed"
                manifest=bytearray() if (is_dpkg or is_apk) and member.size<=LIMIT else None
                while True:
                    chunk=handle.read(LIMIT)
                    if not chunk:break
                    scan=overlap+chunk
                    found.update(categories(scan,app,p))
                    for digest in digests.values():digest.update(chunk)
                    if manifest is not None:manifest.extend(chunk)
                    overlap=scan[-8192:]
                record(found,counters,findings,p)
                if found and p.startswith(("usr/lib/","lib/")):
                    flagged_hashes.setdefault(p,set()).add(tuple((name,digest.hexdigest()) for name,digest in digests.items()))
                if manifest is not None and is_apk:
                    remember_apk_checksums(manifest,package_checksums)
                if manifest is not None and is_dpkg:
                    pkg=PurePosixPath(p).name.removesuffix(".md5sums")
                    if re.fullmatch(r"[a-z0-9+:.~-]+",pkg):
                        for line in manifest.decode("utf-8","replace").splitlines():
                            match=re.fullmatch(r"([a-f0-9]{32})\s+(.+)",line)
                            if match:package_checksums.setdefault(match.group(2).lstrip("./"),set()).add((pkg,"md5",match.group(1)))
                counters["content_scanned"]+=1
                if member.size>LIMIT:counters["large_files_streamed"]+=1

def run(stream,revision,version,expected_arch=None):
    counters=Counter();files=set();findings=[];package_checksums={};flagged_hashes={}
    with tarfile.open(fileobj=stream,mode="r|*") as outer:
        for m in outer:
            if not m.isfile():continue
            f=outer.extractfile(m)
            if f is None:continue
            name=m.name.lstrip("./")
            if name.endswith("/layer.tar") or name=="layer.tar":
                scan_layer(f,counters,files,findings,package_checksums,flagged_hashes)
            elif name.startswith("blobs/sha256/"):
                bf=io.BufferedReader(f)
                start=bf.peek(512)[:512]
                if start.lstrip().startswith((b"{",b"[")):
                    if m.size<=LIMIT:parse_config(bf.read(),counters,revision,version,findings,expected_arch)
                elif start[:2]==b"\x1f\x8b" or start[257:262]==b"ustar":
                    scan_layer(bf,counters,files,findings,package_checksums,flagged_hashes)
                else:counters["unknown_oci_blobs"]+=1
            elif name.endswith(".json") and m.size<=LIMIT:
                parse_config(f.read(),counters,revision,version,findings,expected_arch)
    required={"app/backend/spdsongtag/__main__.py","app/frontend/dist/index.html","app/requirements.txt","app/requirements.lock.txt","app/LICENSE","app/NOTICE.md"}
    counters["missing_runtime_files"]=len(required-files)
    # Docker save may include legacy config and OCI copies; count only absence.
    if not counters["layers"] or counters["image_configs"]!=1:counters["incomplete_archive"]+=1
    package_verification=[]
    for p,versions in sorted(flagged_hashes.items()):
        expected=package_checksums.get(p,set())
        for digests in sorted(versions):
            actual=dict(digests)
            matched=sorted(pkg for pkg,alg,digest in expected if actual.get(alg)==digest)
            package_verification.append({"origin":safe_origin(p),"package_manifest":matched[0] if matched else None,"checksum_matches":bool(matched)})
    verified={x["origin"] for x in package_verification if x["checksum_matches"]}-{x["origin"] for x in package_verification if not x["checksum_matches"]}
    review_keys=set(SECRET_PATTERNS)|set(PRIVATE_APP_PATTERNS)|{"revision_mismatch","version_mismatch","unexpected_architecture","unexpected_runtime_user","secret_named_image_env","unexpected_app_file","nonempty_data_or_music_layer","unknown_oci_blobs","missing_runtime_files","incomplete_archive"}
    review=set(k for k in review_keys if counters[k] and k not in SECRET_PATTERNS and k not in PRIVATE_APP_PATTERNS)
    for f in findings:
        cat=f["category"];origin=f["origin"]
        if cat=="private_key_marker" and origin in verified and all(x["category"]!="private_key_block" for x in findings if x["origin"]==origin):
            f["classification"]="package checksum matches; key-format marker or independently matched public fixture"
        elif cat in {"public_gnutls_selftest_fixture","public_ssh_algorithm_identifier"} and origin in verified:
            f["classification"]="matches public upstream test fixture/algorithm exactly and package checksum"
        elif cat=="source_identifier_not_address":
            f["classification"]="exact code identifier, not a private address"
        else:
            review.add(cat)
    if any(not x["checksum_matches"] for x in package_verification):review.add("unverified_dependency_checksum")
    result={"scope":"offline image archive; no host library or running container environment","counts":dict(sorted(counters.items())),"findings":findings,"package_verification":package_verification,"review_required":sorted(review),"limitations":"No vulnerability/SBOM or binary metadata interpretation. Full content streamed in bounded chunks. Package checksums corroborate installed Debian/APK metadata, not signatures or a complete dependency audit."}
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image",help="an existing local image ID or reference (never pulls)")
    source.add_argument("--archive",help="an existing Docker image save tar file")
    parser.add_argument("--revision",required=True)
    parser.add_argument("--version",required=True)
    parser.add_argument("--arch",choices=("amd64","arm64"))
    a=parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{40}",a.revision):parser.error("expected a complete source revision")
    if a.archive:
        with open(a.archive,"rb") as f:report=run(f,a.revision,a.version,a.arch)
    else:
        # Docker image inspect is deliberately not container inspect; no runtime
        # environment or mounted data. The image save stream is not persisted.
        found=subprocess.run(["docker","image","inspect","--format","{{.Id}}",a.image],capture_output=True,text=True,check=True)
        reference=found.stdout.strip()
        if not re.fullmatch(r"sha256:[a-f0-9]{64}",reference):raise RuntimeError("no local image found")
        proc=subprocess.Popen(["docker","image","save",reference],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        try:
            assert proc.stdout is not None
            report=run(proc.stdout,a.revision,a.version,a.arch)
            proc.stdout.close()
            if proc.wait()!=0:raise RuntimeError("image save failed")
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    print(json.dumps(report,indent=2,sort_keys=True))
    raise SystemExit(2 if report["review_required"] else 0)

if __name__=="__main__":main()
