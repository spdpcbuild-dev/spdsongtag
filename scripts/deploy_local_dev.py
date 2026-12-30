"""One-container dev upgrade, preserving the actual Compose stack and /data.

No production action occurs on import. The shell wrapper checks a fresh exact
commit first. Commands that output environment variables or tokens are captured
privately; validation errors do not display the values. Never edit Portainer's
source manifest; the persistent private image/environment override supports repeats.
"""
import datetime
import errno
import fcntl
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile

CONTAINER = "spdsongtag"
PROJECT = "spdsongtag"
LEGACY_PROJECT = "src"
VERSION = "0.7.6-beta.1"
REPOSITORY = "ghcr.io/spdpcbuild-dev/spdsongtag-beta"
MARKER = "# SPDsongtag managed local dev image override"
LABEL_PREFIX = "com.docker.compose."
# These base-image variables are image internals, not application configuration.
IMAGE_INTERNAL_ENV = frozenset({"PATH", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256",
                               "PYTHON_PIP_VERSION", "PYTHON_SETUPTOOLS_VERSION",
                               "PYTHON_GET_PIP_URL", "PYTHON_GET_PIP_SHA256"})
# New defaults may only be added if they match the application image contract.
SAFE_NEW_DEFAULTS = {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                     "PYTHONPATH": "/app/backend", "SPDTAG_STATIC_DIR": "/app/frontend/dist",
                     "SPDTAG_DATA_DIR": "/data", "SPDTAG_MUSIC_DIR": "/music",
                     "SPDTAG_PORT": "8080"}


class DeploymentError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise DeploymentError(message)


def command(*args, optional=False, log=None):
    if log is not None:
        with log.open("ab") as out:
            result = subprocess.run(args, stdout=out, stderr=subprocess.STDOUT, check=False)
        data = ""
    else:
        result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        data = result.stdout
    if result.returncode:
        if optional:
            return None
        # Never echo Docker inspect, Compose config, shell environment or raw stderr.
        raise DeploymentError(f"{args[0]} {args[1]} failed" + ("; inspect the private build log" if log else ""))
    return data


def inspect(container):
    result = json.loads(command("docker", "inspect", "--type", "container", container))
    require(len(result) == 1, "Container lookup is ambiguous")
    return result[0]


def image_inspect(image):
    result = json.loads(command("docker", "image", "inspect", image))
    require(len(result) == 1, "Image lookup is ambiguous")
    return result[0]


def path_on_host(raw, mappings, *, directory=False):
    """Handle Portainer labels relative to its /data mount; require an unambiguous existing path."""
    path = Path(raw)
    require(path.is_absolute() and ".." not in path.parts, "Invalid Compose working/config path")
    exists = Path.is_dir if directory else Path.is_file
    if exists(path):
        return path.resolve(strict=True)
    found = set()
    for inside, outside in mappings:
        try:
            relative = path.relative_to(inside)
        except ValueError:
            continue
        base = Path(outside).resolve(strict=True)
        candidate = base / relative
        if exists(candidate):
            resolved = candidate.resolve(strict=True)
            require(resolved.is_relative_to(base), "Mapped Portainer path escapes its data mount")
            found.add(resolved)
    require(len(found) == 1, "Cannot resolve Compose configuration path on this host")
    return found.pop()


def portainer_mappings():
    rows = command("docker", "ps", "-a", "--format", "{{json .}}")
    result = []
    for line in rows.splitlines():
        row = json.loads(line)
        image = row.get("Image", "")
        if not re.match(r"^(?:(?:docker\.io|ghcr\.io)/)?portainer/portainer(?:-ce|-ee)?(?::|@|$)", image):
            continue
        for mount in inspect(row["Names"]).get("Mounts", []):
            if mount.get("Destination") == "/data" and mount.get("Type") in ("volume", "bind"):
                result.append((Path("/data"), Path(mount["Source"])))
    return result


def env_dict(values):
    result = {}
    for value in values or []:
        require(isinstance(value, str) and "=" in value and "\x00" not in value, "Invalid runtime environment")
        key, val = value.split("=", 1)
        require(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", key) and key not in result,
                "Ambiguous runtime environment; refusing unsafe recreation")
        result[key] = val
    return result


def preserved_environment(container, old_image, new_image, service):
    """Use Docker's real effective environment as the authority, never the shell/UI guess."""
    actual = env_dict(container["Config"].get("Env"))
    old_defaults = env_dict(old_image["Config"].get("Env"))
    new_defaults = env_dict(new_image["Config"].get("Env"))
    explicit = service.get("environment", {}) or {}
    require(isinstance(explicit, dict), "Unresolved Compose environment")
    pinned = dict(actual)
    # Do not freeze known base-image internals across Python image revisions when
    # they were never explicitly configured and match the old image defaults.
    for key in IMAGE_INTERNAL_ENV:
        if key in actual and key in old_defaults and key not in explicit and actual[key] == old_defaults[key]:
            if key in new_defaults:
                pinned.pop(key)
    for key, value in new_defaults.items():
        if key not in actual:
            require(key in IMAGE_INTERNAL_ENV or SAFE_NEW_DEFAULTS.get(key) == value,
                    "New image adds an unrecognized runtime environment default")
    return pinned, new_defaults | pinned


def ports_actual(container):
    pairs = set()
    for key, bindings in (container["HostConfig"].get("PortBindings") or {}).items():
        target, protocol = key.split("/")
        for binding in bindings or []:
            host_ip = binding.get("HostIp") or "0.0.0.0"
            pairs.add((int(target), protocol, host_ip, str(binding["HostPort"])))
    return pairs


def ports_config(service):
    values = set()
    for binding in service.get("ports", []) or []:
        require(isinstance(binding, dict) and binding.get("published"), "Unresolved or dynamic port; refusing an unsafe recreate")
        require(str(binding["published"]).isdigit(), "Port ranges require manual deployment")
        values.add((int(binding["target"]), binding.get("protocol", "tcp"), binding.get("host_ip") or "0.0.0.0", str(binding["published"])))
    return values


def mounts_actual(container):
    values = set()
    for mount in container.get("Mounts", []):
        kind = mount["Type"]
        require(kind in ("bind", "volume"), "Unsupported existing mount type")
        source = str(Path(mount["Source"]).resolve()) if kind == "bind" else mount["Name"]
        values.add((kind, source, mount["Destination"], not mount["RW"]))
    return values


def mounts_config(config, service):
    values = set()
    for mount in service.get("volumes", []) or []:
        kind = mount["type"]
        require(kind in ("bind", "volume") and mount.get("source"), "Unsupported or anonymous configured mount")
        source = (str(Path(mount["source"]).resolve()) if kind == "bind"
                  else config.get("volumes", {}).get(mount["source"], {}).get("name"))
        require(source, "Unresolved Compose volume name")
        values.add((kind, source, mount["target"], bool(mount.get("read_only", False))))
    return values


def normalized_caps(values):
    require(isinstance(values, (list, tuple)) or values is None, "Ambiguous Linux capability list")
    result = []
    for value in values or []:
        require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_]+", value), "Ambiguous Linux capability")
        cap = value.upper()
        if cap.startswith("CAP_"):cap = cap[4:]
        require(bool(cap), "Ambiguous Linux capability")
        result.append(cap)
    return sorted(set(result))


def normalized_security_options(values, *, for_override=False):
    """Compare equivalent Docker/Compose spellings, preserving the actual policy."""
    require(isinstance(values, (list, tuple)) or values is None, "Ambiguous security option list")
    result = []
    for value in values or []:
        require(isinstance(value, str) and value and "\x00" not in value, "Ambiguous security option")
        nnp = re.fullmatch(r"no-new-privileges(?:[:=](true|false))?", value, re.I)
        if nnp:
            result.append("no-new-privileges:" + (nnp.group(1) or "true").lower())
            continue
        option = re.fullmatch(r"(label|apparmor|seccomp|systempaths)[:=](.+)", value, re.S)
        if option:
            key, argument = option.groups()
            # A custom seccomp profile is often represented in Docker inspect
            # as expanded JSON while Compose expects a file path. Do not guess
            # or silently replace it with the unconfined/default policy.
            if for_override and key == "seccomp":
                require(argument == "unconfined", "Custom seccomp profile requires explicit safe migration; no settings changed")
            if for_override:
                require("\n" not in argument and "\r" not in argument, "Complex security option requires explicit safe migration")
            result.append(key + "=" + argument)
            continue
        # Unrecognized inspect options cannot be reconstructed safely through
        # Compose. Reject rather than discard or weaken them.
        if for_override:
            raise DeploymentError("Unrecognized runtime security option requires explicit safe migration; no settings changed")
        result.append(value)
    require(not ("no-new-privileges:true" in result and "no-new-privileges:false" in result),
            "Conflicting no-new-privileges options")
    for key in ("apparmor=", "seccomp=", "systempaths="):
        require(len({option for option in result if option.startswith(key)}) <= 1, "Conflicting runtime security options")
    return result


def security_snapshot(container):
    host=container["HostConfig"]
    return {"cap_add":normalized_caps(host.get("CapAdd")),
            "cap_drop":normalized_caps(host.get("CapDrop")),
            "security_opt":normalized_security_options(host.get("SecurityOpt"),for_override=True)}


def security_equivalent(service, host):
    return (normalized_caps(service.get("cap_add")) == normalized_caps(host.get("CapAdd"))
            and normalized_caps(service.get("cap_drop")) == normalized_caps(host.get("CapDrop"))
            and sorted(normalized_security_options(service.get("security_opt"))) ==
                sorted(normalized_security_options(host.get("SecurityOpt"))))


def process_array(value):
    """Docker inspection uses argv arrays; Compose may expose shellwords strings."""
    if value is None or value == "":return []
    if isinstance(value,str):
        try:value=shlex.split(value,posix=True)
        except ValueError as exc:raise DeploymentError("Unresolved process arguments") from exc
    require(isinstance(value,(list,tuple)), "Unresolved process arguments")
    require(all(isinstance(v,str) and "\x00" not in v for v in value), "Unresolved process arguments")
    return list(value)


def actual_process(container_or_image):
    config=container_or_image["Config"]
    return {"entrypoint":process_array(config.get("Entrypoint")),
            "command":process_array(config.get("Cmd"))}


def effective_process(service,image):
    # Non-null Compose entrypoint suppresses the image's CMD unless a
    # command is explicitly specified. Null/absent means image default.
    default=actual_process(image)
    entry=service.get("entrypoint")
    cmd=service.get("command")
    return {"entrypoint":default["entrypoint"] if entry is None else process_array(entry),
            "command":(default["command"] if entry is None else []) if cmd is None else process_array(cmd)}


def preserved_process(container,old_image,new_image):
    actual=actual_process(container)
    defaults=actual_process(old_image)
    if actual==defaults:
        # The previous instance used its image's process defaults. A new approved
        # image may change those defaults; do not pin stale startup commands.
        pinned={"entrypoint":None,"command":None}
        expected=actual_process(new_image)
    else:
        # Preserve custom argv exactly (including an explicitly empty entrypoint).
        pinned=actual
        expected=actual
    require(expected["entrypoint"] or expected["command"], "No executable process in approved runtime configuration")
    return pinned,expected,actual


def decode_compose_config(value):
    """Config JSON escapes literal dollars for round-tripping YAML.

    Decode exactly once only for Compose config output, never Docker inspect.
    A literal double-dollar becomes four dollars in serialized config.
    """
    if isinstance(value,str):return value.replace("$$","$")
    if isinstance(value,list):return [decode_compose_config(v) for v in value]
    if isinstance(value,dict):return {k:decode_compose_config(v) for k,v in value.items()}
    return value


def resolved_compose(args):
    return decode_compose_config(json.loads(command(*args,"config","--format","json")))


def compose_differences(config, service_name, container, image, *, expected_environment=None, expected_process=None):
    """Return all differing field names only, never inspect/Compose values."""
    services=config.get("services",{})
    if not isinstance(services,dict) or service_name not in services:return ["service"]
    service=services[service_name]
    host=container["HostConfig"]
    differences=[]
    def check(field, predicate):
        try:
            if not predicate():differences.append(field)
        except (DeploymentError,ValueError,TypeError,KeyError,AttributeError,OSError):
            differences.append(field)
    def env_match():
        explicit=service.get("environment",{}) or {}
        require(isinstance(explicit,dict),"Unresolved Compose environment")
        effective=env_dict(image["Config"].get("Env")) | {k:str(v) for k,v in explicit.items() if v is not None}
        return effective==(env_dict(container["Config"].get("Env")) if expected_environment is None else expected_environment)
    def data_mounts():
        actual=mounts_actual(container)
        return sum(m[2]=="/data" and not m[3] for m in actual)==1 and sum(m[2]=="/music" for m in actual)==1
    def restart_match():
        restart=(service.get("restart") or "no").split(":")
        old=host.get("RestartPolicy",{}) or {}
        return restart[0]==(old.get("Name") or "no") and (len(restart)==1 or int(restart[1])==old.get("MaximumRetryCount",0))
    def networks_match():
        if service.get("network_mode"):
            return service["network_mode"]==host.get("NetworkMode")
        declared=service.get("networks") or {"default":None}
        return {config["networks"][name]["name"] for name in declared}==set(container.get("NetworkSettings",{}).get("Networks") or {})
    check("container_name",lambda:service.get("container_name")==CONTAINER or
          container["Name"]=="/"+CONTAINER and not service.get("container_name"))
    check("environment",env_match)
    check("mounts",lambda:mounts_config(config,service)==mounts_actual(container))
    check("mounts.data_music",data_mounts)
    check("ports",lambda:ports_config(service)==ports_actual(container))
    check("user",lambda:(service.get("user") or image["Config"].get("User") or "")==(container["Config"].get("User") or ""))
    check("cap_add",lambda:normalized_caps(service.get("cap_add"))==normalized_caps(host.get("CapAdd")))
    check("cap_drop",lambda:normalized_caps(service.get("cap_drop"))==normalized_caps(host.get("CapDrop")))
    check("security_opt",lambda:sorted(normalized_security_options(service.get("security_opt")))==
          sorted(normalized_security_options(host.get("SecurityOpt"))))
    check("privileged",lambda:bool(service.get("privileged",False))==bool(host.get("Privileged",False)))
    check("read_only",lambda:bool(service.get("read_only",False))==bool(host.get("ReadonlyRootfs",False)))
    check("restart",restart_match)
    check("networks",networks_match)
    for field in ("entrypoint","command"):
        check(field,lambda field=field:effective_process(service,image)[field]==
              (actual_process(container) if expected_process is None else expected_process)[field])
    return differences


def preflight_report(differences, reconciled):
    recovering=[field for field in differences if field in reconciled]
    blocking=[field for field in differences if field not in reconciled]
    print("Compose preflight (field names only): " + (", ".join(differences) or "no differences"),flush=True)
    if recovering:print("  Preserve actual runtime: " + ", ".join(recovering),flush=True)
    if blocking:print("  Blocking fields: " + ", ".join(blocking),flush=True)


def validate_compose(config, service_name, container, old_image, *, check_environment=True,
                     expected_environment=None, check_security=True,check_process=True,
                     expected_process=None,report_source=False):
    differences=compose_differences(config,service_name,container,old_image,
                                    expected_environment=expected_environment,expected_process=expected_process)
    reconciled=set()
    if not check_environment:reconciled.add("environment")
    if not check_security:reconciled.update(("cap_add","cap_drop","security_opt"))
    if not check_process:reconciled.update(("entrypoint","command"))
    if report_source:preflight_report(differences,reconciled)
    blockers=[field for field in differences if field not in reconciled]
    require(not blockers, "Compose preflight mismatch fields: " + ", ".join(blockers))
    return config["services"][service_name]


def discover(container, override, mappings, legacy_override=None):
    labels = container["Config"].get("Labels") or {}
    project = labels.get(LABEL_PREFIX + "project", "")
    service = labels.get(LABEL_PREFIX + "service", "")
    for value in (project, service):
        require(bool(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value)), "The running container is not a recognizable Compose service")
    raw_workdir = labels.get(LABEL_PREFIX + "project.working_dir")
    raw_configs = labels.get(LABEL_PREFIX + "project.config_files")
    require(raw_workdir and raw_configs, "Compose source labels are absent")
    workdir = path_on_host(raw_workdir, mappings, directory=True)
    files = []
    previous = []
    for raw in raw_configs.split(","):
        path = Path(raw)
        if path in (override, legacy_override):
            require(path.is_file() and not path.is_symlink() and not path.parent.is_symlink() and
                    path.stat().st_uid == os.getuid() and stat.S_IMODE(path.stat().st_mode) & 0o077 == 0
                    and path.read_text().startswith(MARKER), "Prior private image override is not recognized")
            previous += ["-f", str(path)]
        else:
            files.append(path_on_host(raw, mappings))
    require(len(previous) <= 2, "Multiple private Compose overrides; refusing ambiguous migration")
    require(files, "No original Compose configuration files")
    args = ["docker", "compose", "--project-name", project, "--project-directory", str(workdir)]
    raw_env = labels.get(LABEL_PREFIX + "project.environment_file")
    if raw_env:
        for raw in raw_env.split(","):
            args += ["--env-file", str(path_on_host(raw, mappings))]
    elif (workdir / "stack.env").is_file():
        # Portainer commonly writes its UI variables to stack.env.
        args += ["--env-file", str(workdir / "stack.env")]
    elif (workdir / ".env").is_file():
        args += ["--env-file", str(workdir / ".env")]
    for path in files:
        args += ["-f", str(path)]
    return args, service, previous


def project_args(args, project):
    result = list(args)
    result[result.index("--project-name") + 1] = project
    return result


def resource_pins(config, service_name):
    """Preserve existing physical named-volume/network names across project labels."""
    service = config["services"][service_name]
    pins = {"volumes": {}, "networks": {}}
    for mount in service.get("volumes", []) or []:
        if mount["type"] == "volume":
            key = mount["source"]
            name = config.get("volumes", {}).get(key, {}).get("name")
            require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name), "Unresolved named volume for project migration")
            pins["volumes"][key] = name
    if not service.get("network_mode"):
        for key in service.get("networks") or {"default": None}:
            name = config.get("networks", {}).get(key, {}).get("name")
            require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name), "Unresolved network for project migration")
            pins["networks"][key] = name
    elif service["network_mode"].startswith(("service:", "container:")):
        raise DeploymentError("Dependent container network mode requires manual project migration")
    return pins


def project_members(project):
    return set(command("docker", "ps", "-a", "--no-trunc", "--filter",
                       "label=" + LABEL_PREFIX + "project=" + project, "--format", "{{.ID}}").split())


def assert_migration_safe(config, service, container):
    require(set(config["services"]) == {service}, "Legacy src stack has unrelated services; migrate manually")
    require(project_members(LEGACY_PROJECT) == {container["Id"]}, "Legacy src stack has unrelated containers; migrate manually")
    require(not project_members(PROJECT), "A separate spdsongtag Compose project already exists; migrate manually")


def named_container():
    ids = command("docker", "ps", "-a", "--no-trunc", "--filter", "name=^/" + CONTAINER + "$", "--format", "{{.ID}}").split()
    require(len(ids) <= 1, "Container lookup is ambiguous")
    return inspect(ids[0]) if ids else None


# Read-only probe works in both the current and replacement container. A globally
# paused automatic job in queued state cannot be claimed by either worker; keep it
# in the backed-up database, but do not allow running jobs or queued manual writes.
STATE_PROBE = """
import hashlib, json, os, sqlite3
from pathlib import Path
path = Path(os.environ.get("SPDTAG_DATA_DIR", "/data")) / "spdsongtag.sqlite3"
c = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
settings = dict(c.execute("SELECT key,value FROM settings"))
account = [settings.get("password_hash"), settings.get("admin_username")]
if account[0] and account[1] is None: account[1] = json.dumps("admin")
a = json.loads(settings.get("automation", "{}"))
paused = not a or a.get("paused") is True
owner = " OR worker_active=1" if any(r[1]=="worker_active" for r in c.execute("PRAGMA table_info(jobs)")) else ""
active = c.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('running','cancelling')" + owner + " OR (state IN ('queued','waiting_provider','deferred') AND (?=0 OR json_extract(params,'$.automation_run') IS NULL))", (int(paused),)).fetchone()[0]
# Older versions could publish a terminal state while an item was still running.
# The same probe must reject that unsafe state before or after this upgrade.
tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "job_items" in tables:
    active += c.execute("SELECT COUNT(*) FROM job_items WHERE state='running'").fetchone()[0]
if "journal" in tables:
    active += c.execute("SELECT COUNT(*) FROM journal WHERE state IN ('prepared','replacing','undoing')").fetchone()[0]
if "organization_plans" in tables:
    active += c.execute("SELECT COUNT(*) FROM organization_plans WHERE state IN ('applying','undoing','rollback_apply','rollback_undo')").fetchone()[0]
if "tag_undo_temps" in tables:
    active += c.execute("SELECT COUNT(*) FROM tag_undo_temps").fetchone()[0]
frozen = c.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','waiting_provider','deferred') AND json_extract(params,'$.automation_run') IS NOT NULL").fetchone()[0] if paused else 0
print(json.dumps({"identity": hashlib.sha256(json.dumps(account).encode()).hexdigest(),
                  "configured": account[0] is not None, "active": active,
                  "frozen_automation": frozen, "automation_paused": paused}))
"""


def state(container):
    return json.loads(command("docker", "exec", container, "python", "-c", STATE_PROBE))


def assert_idle(status):
    require(status["configured"], "Refusing an upgrade of an uninitialized or unidentified installation")
    require(status["active"] == 0, "Wait until running tasks and queued manual tasks have finished or are explicitly paused before upgrading")
    require(status["automation_paused"], "Pause automation in the application before upgrading")


def backup_data(container, dest):
    # Source is already stopped; docker cp includes the SQLite WAL, journals, snapshots and configuration.
    partial = dest.with_suffix(dest.suffix + ".partial")
    require(not partial.exists() and not partial.is_symlink() and not dest.exists(), "Backup path is not new")
    proc = subprocess.Popen(["docker", "cp", container + ":/data/.", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        try:
            with partial.open("xb") as file:
                with gzip.GzipFile(fileobj=file, mode="wb", compresslevel=3) as out:
                    shutil.copyfileobj(proc.stdout, out, length=1024 * 1024)
                file.flush()
                os.fsync(file.fileno())
            require(proc.wait() == 0, "Backup copy failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        command("gzip", "-t", str(partial))
        with tarfile.open(partial, "r:gz") as archive:
            require(any(member.isfile() and Path(member.name).name == "spdsongtag.sqlite3" for member in archive),
                    "Backup does not contain the persistent SQLite database")
        os.replace(partial, dest)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def write_override(path, service, image, environment, pins=None, security=None, process=None):
    # Compose's !override resets the original environment mapping completely;
    # !reset removes env_file so a stale Portainer/.env value cannot leak in.
    # Compose interprets `$$` as a literal dollar; JSON-quoted YAML preserves
    # whitespace, empty strings, Unicode/newlines and punctuation.
    require(isinstance(environment, dict), "Invalid private environment snapshot")
    temp = path.with_suffix(path.suffix + ".tmp")
    require(not path.is_symlink() and not temp.is_symlink(), "Unsafe local override path")
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "w") as file:
            file.write(MARKER + "\nservices:\n  " + json.dumps(service) + ":\n    image: " + json.dumps(image) + "\n")
            file.write("    container_name: " + json.dumps(CONTAINER) + "\n")
            file.write("    env_file: !reset []\n")
            if process is not None:
                for field in ("entrypoint","command"):
                    argv=process[field]
                    if argv is None:
                        file.write("    "+field+": !reset null\n")
                    else:
                        file.write("    "+field+": !override "+
                                   json.dumps([v.replace("$","$$") for v in argv],ensure_ascii=False)+"\n")
            if security is not None:
                # Replace stale lists, including explicit empty arrays, never
                # merge them with a source manifest that differs from inspect.
                for field in ("cap_add", "cap_drop", "security_opt"):
                    values = security[field]
                    file.write("    " + field + ": !override " +
                               json.dumps([v.replace("$", "$$") for v in values],ensure_ascii=False) + "\n")
            if environment:
                file.write("    environment: !override\n")
                for key, value in sorted(environment.items()):
                    file.write("      " + json.dumps(key) + ": " + json.dumps(value.replace("$", "$$"), ensure_ascii=False) + "\n")
            else:
                file.write("    environment: !override {}\n")
            for kind in ("volumes", "networks"):
                resources = (pins or {}).get(kind, {})
                if resources:
                    file.write(kind + ":\n")
                    for key, name in sorted(resources.items()):
                        file.write("  " + json.dumps(key) + ": !override\n    name: " + json.dumps(name) + "\n    external: true\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
        require(stat.S_IMODE(path.stat().st_mode) == 0o600, "Private override must have mode 0600")
    finally:
        temp.unlink(missing_ok=True)


def verify_upgrade(before, after, before_state, expected_image, expected_environment, expected_project=PROJECT, expected_service=None, expected_process=None):
    require(after["Image"] == expected_image, "Running image is not the selected image")
    labels = after["Config"].get("Labels") or {}
    require(after.get("Name") == "/" + CONTAINER and labels.get(LABEL_PREFIX + "project") == expected_project,
            "Compose project/container name did not normalize correctly")
    if expected_service is not None:
        require(labels.get(LABEL_PREFIX + "service") == expected_service, "Compose service label differs")
    require(mounts_actual(before) == mounts_actual(after), "Mounts changed during recreate")
    require(ports_actual(before) == ports_actual(after), "Ports changed during recreate")
    require(env_dict(after["Config"].get("Env")) == expected_environment, "Runtime environment changed during recreate")
    require((before["Config"].get("User") or "") == (after["Config"].get("User") or ""), "Runtime user changed during recreate")
    require(set(before.get("NetworkSettings", {}).get("Networks") or {}) ==
            set(after.get("NetworkSettings", {}).get("Networks") or {}), "Networks changed during recreate")
    require(security_equivalent(security_snapshot(before),after["HostConfig"]),
            "Runtime capability/security setting changed during recreate")
    require(actual_process(after)==(actual_process(before) if expected_process is None else expected_process),
            "Runtime entrypoint/command changed during recreate")
    for field in ("Privileged", "ReadonlyRootfs", "NetworkMode", "RestartPolicy"):
        require(before["HostConfig"].get(field) == after["HostConfig"].get(field), "Runtime protection or restart policy changed")
    new_state = state(CONTAINER)
    require(before_state["identity"] == new_state["identity"] and new_state["configured"], "Administrator identity changed")
    require(new_state["automation_paused"], "Automation unexpectedly active after recreate")
    command("docker", "exec", CONTAINER, "python", "-m", "spdsongtag.healthcheck")


def probe_image(image_id, user, environment=None, workdir=None):
    """Prove image code is readable/importable as runtime UID; no data mounts or network."""
    cmd=["docker","run","--rm","--network","none","--read-only","--cap-drop","ALL",
         "--security-opt","no-new-privileges"]
    if user:cmd+=["--user",user]
    if workdir:cmd+=["--workdir",workdir]
    # Only import/executable path variables are needed. Never copy secrets or
    # actual music/data mounts into the disposable probe container.
    env_keys=("PATH","PYTHONPATH","PYTHONHOME","PYTHONNOUSERSITE","PYTHONUSERBASE")
    env_path=None
    try:
        if environment is not None:
            fd,env_path=tempfile.mkstemp(prefix="spdsongtag-probe-env-")
            with os.fdopen(fd,"w") as out:
                for key in env_keys:
                    if key not in environment:continue
                    value=environment[key]
                    require("\n" not in value and "\r" not in value and "\x00" not in value,
                            "Import path environment cannot be probed safely")
                    out.write(key+"="+value+"\n")
            cmd+=["--env-file",env_path]
        probe=("import importlib.util,os; from pathlib import Path; "
               "p=Path('/app/backend/spdsongtag/__main__.py'); "
               "assert p.is_file() and os.access(p,os.R_OK); "
               "assert importlib.util.find_spec('spdsongtag.__main__').origin==str(p); "
               "assert os.access('/app/frontend/dist/index.html',os.R_OK); "
               "from spdsongtag import __version__; assert __version__=='0.7.6-beta.1'")
        try:
            command(*cmd,"--entrypoint","python",image_id,"-c",probe)
        except DeploymentError as exc:
            raise DeploymentError("Approved image module/frontend readability probe failed before stopping the application") from exc
    finally:
        if env_path is not None:Path(env_path).unlink(missing_ok=True)
    print("Approved image module and frontend readability verified as runtime user.",flush=True)


def prepare_image(sha, repo, log, digest=None):
    tagged = REPOSITORY + ("@" + digest if digest else ":" + VERSION)
    local = "spdsongtag:beta-" + sha
    pulled = command("docker", "pull", tagged, optional=True, log=log)
    if pulled is not None:
        image = image_inspect(tagged)
        labels = image["Config"].get("Labels") or {}
        if labels.get("org.opencontainers.image.revision") == sha and labels.get("org.opencontainers.image.version") == VERSION:
            command("docker", "tag", tagged, local)
            return local, image["Id"]
    print("Registry image unavailable or not pinned to the approved SHA; building locally.", flush=True)
    command("docker", "build", "--label", "org.opencontainers.image.revision=" + sha,
            "--label", "org.opencontainers.image.version=" + VERSION, "-t", local, str(repo), log=log)
    return local, image_inspect(local)["Id"]


def deploy(sha, repo, digest=None):
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "Full verified commit SHA required")
    require(not digest or re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Invalid verified manifest digest")
    require(command("git", "-C", str(repo), "rev-parse", "HEAD").strip() == sha and
            not command("git", "-C", str(repo), "status", "--porcelain", "--untracked-files=all").strip(),
            "Use a clean checkout of the exact verified commit")
    require(json.loads((repo / "frontend/package.json").read_text())["version"] == VERSION and
            re.search(r'__version__\s*=\s*["\']' + re.escape(VERSION) + r'["\']', (repo / "backend/spdsongtag/__init__.py").read_text()),
            "Approved checkout does not identify SPDsongtag 0.7.6-beta.1")
    initial = inspect(CONTAINER)
    require(initial["State"]["Running"], "SPDsongtag must be running before this upgrade")
    project = (initial["Config"].get("Labels") or {}).get(LABEL_PREFIX + "project", "")
    require(project in (PROJECT, LEGACY_PROJECT),
            "Unexpected Compose project; only the single-service legacy src stack can be normalized automatically")
    migrating = project == LEGACY_PROJECT
    base = Path.home() / ".spdsongtag" / "deploy" / PROJECT
    require(not any(path.is_symlink() for path in (base, base.parent, base.parent.parent)), "Unsafe backup/override directory")
    base.mkdir(parents=True, mode=0o700, exist_ok=True)
    require(base.stat().st_uid == os.getuid() and stat.S_IMODE(base.stat().st_mode) & 0o077 == 0,
            "Backup/override directory must be private")
    for mount in initial.get("Mounts", []):
        require(not base.resolve().is_relative_to(Path(mount["Source"]).resolve()), "Backup directory is inside application data/music")
    lockfd = os.open(base / "upgrade.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN): raise DeploymentError("Another upgrade is running") from exc
            raise
        override = base / "image-override.yaml"
        old_id = initial["Image"]
        legacy_override = base.parent / LEGACY_PROJECT / "image-override.yaml"
        compose, service, previous = discover(initial, override, portainer_mappings(), legacy_override)
        source_compose = compose + previous
        target_compose = project_args(compose, PROJECT)
        resolved = resolved_compose(source_compose)
        old_image = image_inspect(old_id)
        original_service = validate_compose(resolved, service, initial, old_image, check_environment=False,
                                            check_security=False,check_process=False,report_source=True)
        security_snapshot(initial)
        if migrating: assert_migration_safe(resolved, service, initial)
        before_state = state(CONTAINER)
        assert_idle(before_state)
        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        log = base / f"image-{timestamp}.log"
        backup = base / f"data-before-{timestamp}.tar.gz"
        require(not log.exists() and not backup.exists(), "Existing backup name collision")
        name, image_id = prepare_image(sha, repo, log, digest)
        if old_id == image_id and not migrating:
            print("This verified image is already running; no recreation.", flush=True)
            return
        rollback = "spdsongtag:rollback-" + timestamp
        command("docker", "tag", old_id, rollback)
        # Re-check current state immediately before stopping, after potentially long local build.
        current = inspect(CONTAINER)
        require(current["Id"] == initial["Id"] and current["State"]["Running"], "Container changed concurrently")
        require(current["Image"] == old_id, "Current image changed concurrently")
        resolved = resolved_compose(source_compose)
        original_service = validate_compose(resolved, service, current, old_image, check_environment=False,
                                            check_security=False,check_process=False)
        security = security_snapshot(current)
        if migrating: assert_migration_safe(resolved, service, current)
        pins = resource_pins(resolved, service)
        new_image = image_inspect(image_id)
        pinned_env, expected_env = preserved_environment(current, old_image, new_image, original_service)
        rollback_env = env_dict(current["Config"].get("Env"))
        pinned_process,expected_process,rollback_process=preserved_process(current,old_image,new_image)
        # Import using the effective runtime UID/path before stopping the old
        # service. This catches private checkout COPY permission failures.
        runtime_user=original_service.get("user") or new_image["Config"].get("User")
        runtime_workdir=original_service.get("working_dir") or new_image["Config"].get("WorkingDir")
        probe_image(image_id,runtime_user,expected_env,runtime_workdir)
        # Preflight the full temporary Compose override before stopping anything.
        # This also ensures the host Compose version supports !override / !reset.
        candidate = base / f"preflight-{timestamp}.yaml"
        rollback_plan = base / f"rollback-{timestamp}.yaml"
        require(not candidate.exists() and not candidate.is_symlink() and
                not rollback_plan.exists() and not rollback_plan.is_symlink(), "Private preflight/rollback path already exists")
        try:
            write_override(candidate, service, name, pinned_env, pins, security, pinned_process)
            validate_compose(resolved_compose(target_compose+["-f",str(candidate)]),
                             service, current, new_image, expected_environment=expected_env, expected_process=expected_process)
            write_override(candidate, service, rollback, rollback_env, pins, security, rollback_process)
            validate_compose(resolved_compose(compose+["-f",str(candidate)]),
                             service, current, old_image, expected_environment=rollback_env, expected_process=rollback_process)
            # Retain exact old Compose override for deliberate recovery. It is
            # never activated against data touched by the new image.
            os.replace(candidate, rollback_plan)
        finally:
            candidate.unlink(missing_ok=True)
        before_state = state(CONTAINER)
        assert_idle(before_state)
        # Conservatively reserve enough space for the uncompressed data tree.
        data_bytes = int(command("docker", "exec", current["Id"], "python", "-c",
                                 "import os; print(sum(os.lstat(os.path.join(p,f)).st_size for p,_,fs in os.walk('/data',followlinks=False) for f in fs))").strip())
        require(shutil.disk_usage(base).free > data_bytes + max(64 * 1024 * 1024, data_bytes // 20),
                "Insufficient free space for a complete private /data backup")
        print("Stopping only SPDsongtag, then making a full private /data backup.", flush=True)
        if override.exists() or override.is_symlink():
            require(override.is_file() and not override.is_symlink() and override.stat().st_uid == os.getuid()
                    and stat.S_IMODE(override.stat().st_mode) & 0o077 == 0
                    and override.read_text().startswith(MARKER), "Prior private image override is not recognized")
        prior_override = override.read_text() if override.is_file() else None
        stopped = False
        override_written = False
        recreated = False
        new_start_attempted = False
        try:
            if migrating: assert_migration_safe(resolved, service, current)
            command("docker", "stop", "--time", "60", current["Id"])
            stopped = True
            require(inspect(CONTAINER)["State"].get("ExitCode") != 137, "The application did not stop gracefully")
            backup_data(CONTAINER, backup)
            write_override(override, service, name, pinned_env, pins, security, pinned_process)
            override_written = True
            selected = target_compose + ["-f", str(override)]
            validate_compose(resolved_compose(selected), service, current,
                             new_image, expected_environment=expected_env, expected_process=expected_process)
            if migrating:
                # The stopped old container owns the fixed name. Remove only
                # this exact ID, never volumes/networks or unrelated containers.
                assert_migration_safe(resolved, service, current)
                recreated = True
                command("docker", "rm", current["Id"])
                require(not project_members(PROJECT), "New target project appeared concurrently; refusing recreate")
            recreated = True
            # Compose up may run database migrations even if health/startup
            # subsequently fails. Once invoked, old-image rollback requires
            # restoring the pre-update /data backup first.
            new_start_attempted = True
            command(*selected, "up", "-d", "--no-deps", "--force-recreate", "--no-build", "--pull", "never",
                    "--wait", "--wait-timeout", "180", service)
            verify_upgrade(current, inspect(CONTAINER), before_state, image_id, expected_env, PROJECT, service, expected_process)
        except (Exception, KeyboardInterrupt):
            if new_start_attempted:
                print("Upgrade was not accepted after a possible new-image startup. Automatic old-image rollback is blocked because /data may have been migrated.", file=sys.stderr, flush=True)
                try:
                    found = named_container()
                    if found is not None:
                        labels = found["Config"].get("Labels") or {}
                        original = found["Id"] == current["Id"] and found["Image"] == old_id
                        target = (labels.get(LABEL_PREFIX + "project") == PROJECT and
                                  labels.get(LABEL_PREFIX + "service") == service and found["Image"] == image_id)
                        require(original or target, "Recovery found an unrelated container; refusing to stop it")
                        if found["State"]["Running"]:
                            command("docker", "stop", "--time", "60", found["Id"])
                        require(not inspect(found["Id"])["State"]["Running"], "Failed container is still running")
                    print("Application stopped; failed container and current data retained for inspection.", file=sys.stderr)
                except Exception:
                    print("Could not verify the failed application is stopped. Stop only the matching SPDsongtag container before recovery.", file=sys.stderr)
                print(f"Pre-upgrade private /data backup: {backup}", file=sys.stderr)
                print(f"Preserved rollback image: {rollback}", file=sys.stderr)
                print(f"Private old Compose override: {rollback_plan}", file=sys.stderr)
                print("Do not start the old image or run another upgrade. Preserve the current failed /data separately, restore the complete pre-upgrade backup into the original /data mount with the application stopped, verify SQLite integrity, then use the old project and rollback override. Restore deliberately; /music is not part of this restore.", file=sys.stderr, flush=True)
                raise
            print("Upgrade was not accepted before new-image startup; attempting safe rollback of this one service.", file=sys.stderr, flush=True)
            if recreated:
                try:
                    original_still_exists = False
                    if migrating:
                        found = named_container()
                        if found is not None:
                            found_labels = found["Config"].get("Labels") or {}
                            original_still_exists = found["Id"] == current["Id"]
                            if not original_still_exists:
                                require(found_labels.get(LABEL_PREFIX + "project") == PROJECT and
                                        found_labels.get(LABEL_PREFIX + "service") == service and found["Image"] == image_id,
                                        "Rollback found an unrelated container; refusing removal")
                                if found["State"]["Running"]:
                                    command("docker", "stop", "--time", "60", found["Id"])
                                command("docker", "rm", found["Id"])
                    write_override(override, service, rollback, rollback_env, pins, security, rollback_process)
                    if original_still_exists:
                        if not found["State"]["Running"]:
                            command("docker", "start", current["Id"])
                    else:
                        if migrating:
                            require(not project_members(LEGACY_PROJECT), "Rollback source project contains unrelated containers")
                        selected = compose + ["-f", str(override)]
                        validate_compose(resolved_compose(selected), service, current,
                                         old_image, expected_environment=rollback_env, expected_process=rollback_process)
                        command(*selected, "up", "-d", "--no-deps", "--force-recreate", "--no-build", "--pull", "never",
                                "--wait", "--wait-timeout", "180", service)
                    verify_upgrade(current, inspect(CONTAINER), before_state, old_id, rollback_env, project, service, rollback_process)
                except Exception:
                    print("Rollback failed. Stop further attempts; use the preserved old image and private backup.", file=sys.stderr)
            elif stopped:
                # Original container still exists. Do not retain an unaccepted image override.
                if override_written:
                    if prior_override is None:
                        override.unlink()
                    else:
                        require(prior_override.startswith(MARKER), "Prior override is not recognized")
                        restore = override.with_suffix(".restore")
                        fd = os.open(restore, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                        with os.fdopen(fd, "w") as file:
                            file.write(prior_override); file.flush(); os.fsync(file.fileno())
                        os.replace(restore, override)
                command("docker", "start", current["Id"])
            raise
        print(f"SPDsongtag {VERSION} is healthy; exact commit {sha}; Compose project {PROJECT}.", flush=True)
        print(f"Private /data backup: {backup}", flush=True)
        print(f"Rollback image: {rollback}", flush=True)
        print("Original Compose/Portainer manifest was not edited; the private image/environment override (mode 0600) is used by this updater.")
    finally:
        os.close(lockfd)


def diagnose():
    """Read-only preflight of the existing container and Compose; no files written."""
    current=inspect(CONTAINER)
    project=(current["Config"].get("Labels") or {}).get(LABEL_PREFIX+"project","")
    require(project in (PROJECT,LEGACY_PROJECT),"Unexpected Compose project; inspect manually")
    base=Path.home()/".spdsongtag"/"deploy"/PROJECT
    override=base/"image-override.yaml"
    compose,service,previous=discover(current,override,portainer_mappings(),base.parent/LEGACY_PROJECT/"image-override.yaml")
    config=resolved_compose(compose+previous)
    image=image_inspect(current["Image"])
    validate_compose(config,service,current,image,check_environment=False,check_security=False,check_process=False,report_source=True)
    # Verify actual reconstructability even when the source differs.
    env_dict(current["Config"].get("Env"))
    security_snapshot(current)
    preserved_process(current,image,image)
    if project==LEGACY_PROJECT:assert_migration_safe(config,service,current)
    print("Read-only preflight passed. No container, data, or configuration was changed.",flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:]==["--diagnose"]:
            diagnose()
            sys.exit(0)
        require(len(sys.argv) in (3, 4), "Usage: deploy-local-dev.sh <verified SHA> [verified manifest digest] or deploy_local_dev.py --diagnose")
        deploy(sys.argv[1], Path(sys.argv[2]).resolve(), sys.argv[3] if len(sys.argv) == 4 else None)
    except (DeploymentError, OSError, ValueError, KeyError) as error:
        # Docker/Compose raw data is never included in DeploymentError messages.
        print("SPDsongtag upgrade stopped: " + (str(error) if isinstance(error, DeploymentError) else type(error).__name__), file=sys.stderr)
        sys.exit(1)
