"""Explicit, reversible organization of confirmed albums, never implicit tag-side renames.

Only operations inside configured relative directories are permitted. Plans and progress
are durable in SQLite. Filesystem operations are Linux no-clobber renames on the same
filesystem; symlinks, hardlinks, mixed albums, and ambiguous metadata fail closed.
"""
import ctypes
import errno
import os
import re
import stat
import string
import threading
import time
import unicodedata
import uuid
from pathlib import PurePosixPath

from .db import dumps, loads, now
from .events import record_event
from .capabilities import require_write_root, require_writable_directory, write_status
from .filesystem import (SafetyError, components, directory_fd, digest_file, identity,
                         parent_fd, regular_fd, safe_file, scope_prefix, stored_identity, within_scope)
from .tags import EXTENSIONS, infer, read_organization_tags

DEFAULT_FOLDER = "{album_artist_upper} - {year} - {album}"
DEFAULT_FILE = "{artist_upper} - {track_number} - {title}{feat}"
FOLDER_TOKENS = ("album_artist", "album_artist_upper", "year", "original_year", "release_year", "album")
FILE_TOKENS = (*FOLDER_TOKENS, "artist", "artist_upper", "title", "track", "disc", "disctotal", "track_number", "guest", "feat")
DEFAULT = {"roots": [], "excluded": [], "rename_folders": False, "rename_files": False,
           "folder_template": DEFAULT_FOLDER, "file_template": DEFAULT_FILE}
SCHEMA = """
CREATE TABLE IF NOT EXISTS organization_plans(
 id TEXT PRIMARY KEY, album_id INTEGER NOT NULL REFERENCES albums(id), state TEXT NOT NULL,
 document TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL, error TEXT
);
CREATE INDEX IF NOT EXISTS organization_album ON organization_plans(album_id,state);
CREATE INDEX IF NOT EXISTS organization_created ON organization_plans(created);
"""
# Ordinary sidecars travel with an album folder but never have their own names rewritten.
SYSTEM_SIDECARS = {"thumbs.db"}
SIDECARS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".pdf",
            ".txt", ".nfo", ".cue", ".log", ".m3u", ".m3u8", ".lrc", ".sfv", ".md5", ".asc"}
VARIOUS_ARTISTS = "89ad4ac3-39f7-470e-963a-56509c546377"
FEAT = re.compile(r"\s+(?:feat(?:uring)?\.?|ft\.?)\s+", re.I)
FEAT_SUFFIX = re.compile(r"\s*\(\s*(?:feat(?:uring)?\.?|ft\.?)\s+([^()]+)\s*\)\s*$", re.I)


class OrganizationReason(SafetyError):
    """Stable machine reason plus bounded, user-visible diagnostic detail."""
    def __init__(self, code, reason, field=None):
        super().__init__(code)
        self.detail = {"reason": reason, **({"field": str(field)[:240]} if field else {})}


def folded(value):
    return unicodedata.normalize("NFC", value).casefold()


def clean_component(value, extension=""):
    """Keep title spelling, preserve spaces, normalize unsafe separators to a dash."""
    value = unicodedata.normalize("NFC", value)
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "-", value)
    value = re.sub(r"\s+", " ", value).strip().rstrip(". ")
    if not value or value in {".", ".."}:
        raise SafetyError("empty_name")
    if re.fullmatch(r"(?i)(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", value):
        value = "_" + value
    name = value + extension
    if len(os.fsencode(name)) > 240:
        raise SafetyError("name_too_long")
    return name


def template_fields(template, allowed):
    if not isinstance(template, str) or not 1 <= len(template) <= 400:
        raise SafetyError("invalid_template")
    fields = []
    try:
        for literal, field, spec, convert in string.Formatter().parse(template):
            if any(char in literal for char in ("/", "\\", "\x00", "\r", "\n")):
                raise SafetyError("invalid_template")
            if field is not None:
                if field not in allowed or spec or convert:
                    raise SafetyError("invalid_template")
                fields.append(field)
    except ValueError as exc:
        raise SafetyError("invalid_template") from exc
    if not fields:
        raise SafetyError("invalid_template")
    return fields


def render(template, values, fields, extension=""):
    required = template_fields(template, fields)
    missing = sorted(field for field in required if not values.get(field) and field not in {"guest", "feat"})
    if missing:
        raise OrganizationReason("missing_name_metadata", "missing_template_fields", ", ".join(missing))
    return clean_component(template.format_map(values), extension)


def valid_year(date):
    if not isinstance(date, str):
        return ""
    match = re.fullmatch(r"(\d{4})(?:-\d{2}(?:-\d{2})?)?", date.strip())
    if not match or not 1000 <= int(match.group(1)) <= 9999:
        return ""
    return match.group(1)


def text_field(value, field=None):
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise OrganizationReason("missing_name_metadata", "missing_field", field)
    return value.strip()


def positive(value):
    if isinstance(value, bool):
        raise SafetyError("invalid_track_number")
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise SafetyError("invalid_track_number") from None
    if str(value) not in {str(result), f"{result:02d}"} or not 1 <= result <= 65535:
        raise SafetyError("invalid_track_number")
    return result


def album_values(candidate):
    artist = text_field(candidate.get("artist"), "albumartist")
    title = text_field(candidate.get("title"), "album")
    original = valid_year(candidate.get("originaldate"))
    release = valid_year(candidate.get("date"))
    return {"album_artist": artist, "album_artist_upper": artist.upper(), "album": title,
            "year": original or release, "original_year": original, "release_year": release}


def track_values(candidate, track):
    values = album_values(candidate)
    complete_artist = text_field(track.get("artist"), "artist")
    main = text_field(track.get("mainartist") or complete_artist)
    guest = track.get("guest") or ""
    if not isinstance(guest, str) or len(guest) > 1024:
        raise SafetyError("ambiguous_guest")
    guest = guest.strip()
    # Existing release candidates made before structured artist credits were persisted cannot
    # safely be split. A new match (or explicitly structured credit) is necessary.
    if not track.get("mainartist") and (guest or FEAT.search(complete_artist)):
        raise SafetyError("ambiguous_guest")
    title = text_field(track.get("title"), "title")
    suffix = FEAT_SUFFIX.search(title)
    if guest and suffix:
        if folded(suffix.group(1).strip()) != folded(guest):
            raise SafetyError("ambiguous_guest")
        title = text_field(title[:suffix.start()])
    disc, total, number = (positive(track.get(key)) for key in ("disc", "disctotal", "track"))
    if disc > total:
        raise SafetyError("invalid_track_number")
    guest = guest.upper()
    return {**values, "artist": main, "artist_upper": main.upper(), "title": title,
            "track": f"{number:02d}", "disc": f"{disc:02d}", "disctotal": str(total),
            "track_number": f"CD{disc:02d}-{number:02d}" if total > 1 else f"{number:02d}",
            "guest": guest, "feat": f" (Feat {guest})" if guest else ""}


def local_number(value):
    """Existing tags can be zero-padded beyond two digits."""
    if isinstance(value,bool) or not re.fullmatch(r"[0-9]{1,5}",str(value)):
        raise SafetyError("invalid_track_number")
    number=int(value)
    if not 1<=number<=65535:
        raise SafetyError("invalid_track_number")
    return number


def common_value(values, *, required=False, field=None):
    clean=[text_field(x, field) for x in values if x]
    if required and len(clean)!=len(values):
        raise OrganizationReason("missing_name_metadata", "missing_field", field)
    if len({folded(x) for x in clean})>1:
        raise OrganizationReason("local_metadata_conflict", "conflicting_field", field)
    return clean[0] if clean else ""


def common_year(values, *, field=None):
    years=[]
    for value in values:
        if value:
            year=valid_year(value)
            if not year:
                raise OrganizationReason("local_metadata_conflict", "invalid_year", field)
            years.append(year)
    if len(set(years))>1:
        raise OrganizationReason("local_metadata_conflict", "conflicting_field", field)
    return years[0] if years else ""


def local_credits(tags):
    artist=text_field(tags.get("artist"), "artist")
    main=tags.get("mainartist") or ""
    guest=tags.get("guest") or ""
    title=text_field(tags.get("title"), "title")
    split=FEAT.split(artist)
    if len(split)>2:
        raise SafetyError("ambiguous_guest")
    if len(split)==2:
        explicit_main,explicit_guest=map(text_field,split)
        if main and folded(main)!=folded(explicit_main) or guest and folded(guest)!=folded(explicit_guest):
            raise SafetyError("ambiguous_guest")
        main,guest=explicit_main,explicit_guest
    else:
        if main and folded(main)!=folded(artist):
            raise SafetyError("ambiguous_guest")
        main=main or artist
    suffix=FEAT_SUFFIX.search(title)
    if suffix:
        suffix_guest=text_field(suffix.group(1))
        if guest and folded(guest)!=folded(suffix_guest):
            raise SafetyError("ambiguous_guest")
        guest=suffix_guest
    return text_field(main),guest,title


def local_candidate(rows, embedded):
    """Internal formatting evidence only; never create a fake release ID,
    candidate, match score, proposal, or a provider-confirmed album.
    All files must belong to a coherent locally tagged single-artist album.
    """
    tags=[embedded[row["id"]] for row in rows]
    title=common_value([t.get("album") for t in tags],required=True,field="album")
    credits=[local_credits(t) for t in tags]
    artist=common_value([t.get("albumartist") for t in tags],field="albumartist") or common_value([x[0] for x in credits],required=True,field="artist")
    if compilation({"artist":artist}) or any(folded(x[0])!=folded(artist) for x in credits):
        raise SafetyError("compilation_excluded")
    # Consistent existing release identifiers are allowed, but no identifier
    # is inferred or used as remote confirmation.
    common_value([t.get("release_id") for t in tags],field="release_id")
    common_value([t.get("albumartist_id") for t in tags],field="albumartist_id")
    if any(VARIOUS_ARTISTS in str(t.get("albumartist_id","")).split("; ") for t in tags):
        raise SafetyError("compilation_excluded")
    original=common_year([t.get("originaldate") for t in tags],field="originaldate")
    release=common_year([t.get("date") for t in tags],field="date")
    discs=[local_number(t["disc"]) if t.get("disc") else 1 for t in tags]
    declared_discs={local_number(t["disctotal"]) for t in tags if t.get("disctotal")}
    total=max(discs)
    if len(declared_discs)>1 or declared_discs and next(iter(declared_discs))!=total or set(discs)!=set(range(1,total+1)):
        raise OrganizationReason("local_metadata_conflict", "disc_numbering")
    if total>1 and any(not t.get("disc") for t in tags):
        raise OrganizationReason("local_metadata_conflict", "missing_field", "disc")
    tracks={}
    for row,t,credit,disc in zip(rows,tags,credits,discs):
        number=local_number(t.get("track"))
        # Explicit disc number must agree with a conventional CD subfolder.
        leaf=PurePosixPath(row["path"]).parent.name
        match=re.fullmatch(r"(?:cd|disc|disk|dysk|płyta)[\s_.-]*(\d+)",leaf,re.I)
        if match and local_number(match.group(1))!=disc:
            raise OrganizationReason("local_metadata_conflict", "disc_folder_conflict", leaf)
        main,guest,track_title=credit
        tracks[row["id"]]={"title":track_title,"artist":t["artist"],"mainartist":main,
                           "guest":guest,"disc":disc,"disctotal":total,"track":number}
    for disc in set(discs):
        group=[(tracks[row["id"]]["track"],t) for row,t,d in zip(rows,tags,discs) if d==disc]
        numbers=[n for n,_ in group]
        declared={local_number(t["tracktotal"]) for _,t in group if t.get("tracktotal")}
        # Never rename incomplete, duplicate, or ambiguously numbered albums.
        if len(set(numbers))!=len(numbers):
            raise OrganizationReason("local_metadata_conflict", "duplicate_tracks", disc)
        if set(numbers)!=set(range(1,len(numbers)+1)):
            raise OrganizationReason("local_metadata_conflict", "track_numbering_gap", disc)
        if declared and declared!={len(numbers)}:
            raise OrganizationReason("local_metadata_conflict", "tracktotal_conflict", disc)
    return {"artist":artist,"title":title,"originaldate":original,"date":release,"_local_tags":True},tracks


def sample_values():
    # Shown to users as the name template preview.
    candidate = {"artist": "Example Artist", "title": "Example Album", "originaldate": "2020", "date": "2024"}
    single = {"artist": "Example Artist", "mainartist": "Example Artist", "title": "Example Track",
              "track": 1, "disc": 1, "disctotal": 1}
    multi = {**single, "artist": "Example Artist feat. Guest Artist", "guest": "Guest Artist",
             "track": 3, "disc": 2, "disctotal": 2}
    return {"folder": album_values(candidate), "file_single": track_values(candidate, single),
            "file_multi": track_values(candidate, multi)}


def compilation(candidate):
    types = candidate.get("release_group_types") or []
    if not isinstance(types, list):
        return True
    artist_id = candidate.get("albumartist_id") or ""
    return ("compilation" in {str(value).casefold() for value in types}
            or VARIOUS_ARTISTS in str(artist_id).split("; ")
            or folded(str(candidate.get("artist", ""))) in {"various artists", "various", "v.a.", "va", "różni wykonawcy"})


def join_path(parent, leaf):
    return f"{parent}/{leaf}" if parent else leaf


def parent_name(relative):
    path = PurePosixPath(relative)
    return "" if str(path.parent) == "." else str(path.parent)


def normalized_path(value):
    return folded(value)


def scope_allows(settings, relative):
    return (any(within_scope(relative, root) for root in settings["roots"])
            and not any(within_scope(relative, root) for root in settings["excluded"]))


def valid_exclusions(settings):
    # Excluding an allowed root itself or a sibling is an invalid
    # configuration, not a way to make the scope implicit. Old persisted
    # invalid selections remain visible in settings for explicit correction.
    roots = settings["roots"]
    return all(excluded not in roots and any(excluded.startswith(root + "/") for root in roots)
               for excluded in settings["excluded"])


def _ordinary_error(exc):
    if isinstance(exc, SafetyError):
        return str(exc)[:160]
    if isinstance(exc, PermissionError):
        return "permission_denied"
    if isinstance(exc, FileNotFoundError):
        return "file_missing"
    if isinstance(exc, OSError):
        return "filesystem_error"
    return "organization_error"


class Organizer:
    def __init__(self, db, cfg):
        self.db = db
        self.cfg = cfg
        self._sort_lock = threading.Lock()
        self._sort_cache = None
        self.automatic_settings = None  # set by OrganizerAutomation
        with self.db.connect() as c:
            c.executescript(SCHEMA)

    def _settings(self):
        value = self.db.setting("organization", DEFAULT)
        if not isinstance(value, dict):
            raise SafetyError("invalid_organization_settings")
        settings = {key: value.get(key, default) for key, default in DEFAULT.items()}
        # Fail closed on damaged persisted values, without rebuilding an implicit root.
        for key in ("roots", "excluded"):
            if not isinstance(settings[key], list) or any(
                not isinstance(x, str) or not x or scope_prefix(x) != x for x in settings[key]
            ):
                raise SafetyError("invalid_organization_settings")
        for key in ("rename_folders", "rename_files"):
            if type(settings[key]) is not bool:
                raise SafetyError("invalid_organization_settings")
        template_fields(settings["folder_template"], FOLDER_TOKENS)
        template_fields(settings["file_template"], FILE_TOKENS)
        return settings

    def settings(self):
        settings = self._settings()
        samples = sample_values()
        return {**settings, "tokens": {"folder": list(FOLDER_TOKENS), "file": list(FILE_TOKENS)},
                "sample_values": samples,
                "examples": {"folder": render(settings["folder_template"], samples["folder"], FOLDER_TOKENS),
                             "file_single": render(settings["file_template"], samples["file_single"], FILE_TOKENS, ".flac"),
                             "file_multi": render(settings["file_template"], samples["file_multi"], FILE_TOKENS, ".flac")},
                **write_status(self.cfg)}

    def save(self, payload):
        if not isinstance(payload, dict):
            raise SafetyError("invalid_organization_settings")
        settings = {**self._settings(), **{key: payload[key] for key in DEFAULT if key in payload}}
        for key in ("roots", "excluded"):
            if not isinstance(settings[key], list) or len(settings[key]) > 100:
                raise SafetyError("invalid_organization_settings")
            unique = []
            for root in settings[key]:
                if not isinstance(root, str) or len(root) > 4096:
                    raise SafetyError("unsafe_path")
                scope = scope_prefix(root)
                if not scope:
                    raise SafetyError("explicit_scope_required")
                # Validate actual available directories, and never allow selection through a symlink.
                try:
                    with directory_fd(self.cfg.root, scope):
                        pass
                except OSError as exc:
                    raise SafetyError("folder_unavailable") from exc
                if scope not in unique:
                    unique.append(scope)
            settings[key] = unique
        if not valid_exclusions(settings):
            raise SafetyError("exclusion_outside_scope")
        for key in ("rename_folders", "rename_files"):
            if type(settings[key]) is not bool:
                raise SafetyError("invalid_organization_settings")
        samples = sample_values()
        render(settings["folder_template"], samples["folder"], FOLDER_TOKENS)
        render(settings["file_template"], samples["file_single"], FILE_TOKENS, ".flac")
        render(settings["file_template"], samples["file_multi"], FILE_TOKENS, ".flac")
        self.db.set_setting("organization", settings)
        return self.settings()

    def folders(self, scope="", page=1, limit=100, sort="name", direction="asc"):
        scope = scope_prefix(scope)
        try:
            with directory_fd(self.cfg.root, scope) as fd:
                with os.scandir(fd) as entries:
                    items = [{"path": join_path(scope, e.name), "name": e.name} for e in entries
                             if not e.name.startswith(".spdsongtag-") and e.is_dir(follow_symlinks=False)
                             and "\\" not in e.name]
        except OSError as exc:
            raise SafetyError("folder_unavailable") from exc
        items.sort(key=lambda item: (folded(item[sort]), item[sort]), reverse=direction=="desc")
        return {"items": items[(page-1)*limit:page*limit], "total": len(items), "page": page, "limit": limit}

    def _inventory(self, folder, settings=None):
        """Hash complete album tree so no unindexed audio or changed sidecar moves silently."""
        entries = {}
        pending = [folder]
        device = None
        while pending:
            current = pending.pop()
            if settings and not scope_allows(settings, current):
                raise SafetyError("outside_scope")
            components(current)
            with directory_fd(self.cfg.root, current) as fd:
                s = os.fstat(fd)
                if device is None:
                    device = s.st_dev
                if s.st_dev != device:
                    raise SafetyError("nested_mount")
                entries[current] = ["dir", s.st_dev, s.st_ino]
                with os.scandir(fd) as children:
                    names = set()
                    for child in children:
                        if len(entries) + len(pending) >= 2000:
                            raise SafetyError("album_too_large")
                        if child.name.startswith(".spdsongtag-"):
                            raise SafetyError("pending_filesystem_operation")
                        path = join_path(current, child.name)
                        components(path)
                        key = folded(child.name)
                        if key in names:
                            raise SafetyError("name_collision")
                        names.add(key)
                        if settings and not scope_allows(settings, path):
                            raise SafetyError("outside_scope")
                        if child.is_symlink():
                            raise SafetyError("unsafe_file")
                        if child.is_dir(follow_symlinks=False):
                            pending.append(path)
                            continue
                        before = child.stat(follow_symlinks=False)
                        suffix = PurePosixPath(child.name).suffix.lower()
                        if suffix not in EXTENSIONS and suffix not in SIDECARS and child.name.casefold() not in SYSTEM_SIDECARS:
                            raise OrganizationReason("unsupported_album_entry", "entry_name", child.name)
                        if before.st_dev != device:
                            raise SafetyError("nested_mount")
                        with os.fdopen(regular_fd(fd, child.name, write=True), "rb") as f:
                            s = os.fstat(f.fileno())
                            if identity(s) != identity(before):
                                raise SafetyError("changed_file")
                            digest = digest_file(f)
                            if identity(os.fstat(f.fileno())) != identity(s):
                                raise SafetyError("changed_file")
                        entries[path] = ["file", *identity(s), digest]
        return entries

    def _collision(self, relative, destination, moving=()):
        if relative == destination:
            return
        if parent_name(relative) != parent_name(destination):
            raise SafetyError("cross_directory_move")
        with parent_fd(self.cfg.root, relative) as (fd, source):
            target = PurePosixPath(destination).name
            if len(os.fsencode(destination)) > 4095:
                raise SafetyError("path_too_long")
            with os.scandir(fd) as entries:
                if any(folded(entry.name) == folded(target) and entry.name != source
                       and join_path(parent_name(relative), entry.name) not in moving for entry in entries):
                    raise SafetyError("name_collision")

    def _steps(self, moves, inventory, plan_id):
        # Move every changing source to a unique, journaled temporary name first.
        # This permits closed swaps/cycles without ever replacing another entry.
        # The allowlist is used only during preview; every execution hop still
        # validates the exact source identity and performs RENAME_NOREPLACE.
        changes = [(before, after) for before, after in moves if before != after]
        moving = {before for before, _ in changes}
        if len(moving) != len(changes) or len({normalized_path(after) for _, after in changes}) != len(changes):
            raise SafetyError("name_collision")
        staging, final = [], []
        for i, (before, after) in enumerate(changes):
            self._collision(before, after, moving)
            expected = inventory[before]
            temporary = join_path(parent_name(before), f".spdsongtag-organize-{plan_id}-{i}")
            self._collision(before, temporary)
            staging.append({"before": before, "after": temporary, "expected": expected})
            final.append({"before": temporary, "after": after, "expected": expected})
        return staging + final

    def _plan(self, album, settings, plan_id, source='matched'):
        if album['deferred']:
            raise SafetyError('album_deferred')
        if not valid_exclusions(settings):
            raise SafetyError("exclusion_outside_scope")
        if not (settings["rename_folders"] or settings["rename_files"]):
            raise SafetyError("organization_disabled")
        folder = scope_prefix(album["folder"])
        if not folder or not scope_allows(settings, folder):
            raise SafetyError("outside_scope")
        if source not in {"matched","tags"}:
            raise SafetyError("invalid_organization_source")
        if not album["group_key"].startswith("album:"):
            raise SafetyError("release_not_confirmed" if source=="matched" else "local_album_unverified")
        if source=="matched" and (album["state"] not in {"matched","selected","partial","applied"} or not album["version"] or not album["selected"]):
            raise SafetyError("release_not_confirmed")
        if self.db.one("SELECT 1 FROM organization_plans WHERE album_id=? AND state IN ('applying','undoing','rollback_apply','rollback_undo','conflict')", (album["id"],)):
            raise SafetyError("organization_conflict")
        rows = self.db.all("SELECT * FROM files WHERE group_key=? AND missing=0 ORDER BY path LIMIT 351", (album["group_key"],))
        if not rows or len(rows) > 350 or any(row["error"] for row in rows):
            raise SafetyError("album_unverified")
        if source=="matched":
            candidate = next((r for r in loads(album["candidates"], []) if r.get("id") == album["selected"]), None)
            if not candidate or compilation(candidate):
                raise SafetyError("compilation_excluded" if candidate else "release_not_confirmed")
            if not candidate.get("release_group_types"):
                raise SafetyError("release_type_unverified")
            if (not candidate.get("complete") or candidate.get("coverage") != 1
                    or candidate.get("id_conflict") or candidate.get("score", 0) < 75):
                raise SafetyError("release_not_confirmed")
            if len(candidate.get("mapping") or []) != len(rows):
                raise SafetyError("album_unverified")
            mapping = {}
            numbers = set()
            for item in candidate["mapping"]:
                if item.get("file_id") in mapping or item.get("quality", 0) < .83:
                    raise SafetyError("release_not_confirmed")
                track = item.get("track") or {}
                key = (track.get("disc"), track.get("track"))
                if key in numbers:
                    raise SafetyError("release_not_confirmed")
                numbers.add(key)
                mapping[item["file_id"]] = track
            if set(mapping) != {row["id"] for row in rows}:
                raise SafetyError("album_unverified")
        inventory = self._inventory(folder, settings)
        audio = {name for name, value in inventory.items() if value[0] == "file" and PurePosixPath(name).suffix.lower() in EXTENSIONS}
        if audio != {row["path"] for row in rows}:
            raise SafetyError("mixed_or_unindexed_album")
        if source=="tags":
            embedded={}
            for row in rows:
                expected=inventory[row["path"]]
                if expected[1:5]!=list(stored_identity(row)) or expected[5]!=row["digest"]:
                    raise SafetyError("changed_file")
                with safe_file(self.cfg.root,row["path"],write=True) as f:
                    if identity(os.fstat(f.fileno()))!=tuple(expected[1:5]):
                        raise SafetyError("changed_file")
                    tags,is_compilation=read_organization_tags(f,row["path"])
                    if identity(os.fstat(f.fileno()))!=tuple(expected[1:5]):
                        raise SafetyError("changed_file")
                if is_compilation:
                    raise SafetyError("compilation_excluded")
                if tags!=loads(row["tags"],{}):
                    raise SafetyError("changed_file")
                embedded[row["id"]]=tags
            candidate,mapping=local_candidate(rows,embedded)

        # An allowlisted directory itself is not moved outside the user's configured scope.
        folder_after = folder
        if settings["rename_folders"]:
            if any(within_scope(path, folder) for path in (*settings["roots"], *settings["excluded"])):
                raise SafetyError("scope_root_protected")
            new_name = render(settings["folder_template"], album_values(candidate), FOLDER_TOKENS)
            folder_after = join_path(parent_name(folder), new_name)
            if not scope_allows(settings, folder_after):
                raise SafetyError("outside_scope")
            self._collision(folder, folder_after)

        def relocate(path):
            return folder_after + path[len(folder):] if folder != folder_after else path

        moves, files, destinations = [], [], set()
        group_after = "album:" + folder_after
        source_paths = {}
        for row in rows:
            path = row["path"]
            if not within_scope(path, folder) or not scope_allows(settings, path):
                raise SafetyError("outside_scope")
            expected = inventory[path]
            if expected[1:5] != list(stored_identity(row)) or expected[5] != row["digest"]:
                raise SafetyError("changed_file")
            tags = loads(row["tags"], {})
            track = mapping[row["id"]]
            if source=="matched" and tags.get("release_id") and tags["release_id"] != candidate["id"]:
                raise SafetyError("release_conflict")
            if source=="matched" and tags.get("recording_id") and tags["recording_id"] != track.get("recording_id"):
                raise SafetyError("release_conflict")
            # A user-entered manual title/artist cannot be silently discarded by the organizer.
            manual = self.db.one("SELECT source,new FROM proposals WHERE file_id=? AND version=?", (row["id"], album["version"]))
            manual_new = loads(manual["new"], {}) if manual else {}
            manual_fields = set(manual_new.get("_manual_fields", [k for k in manual_new if not k.startswith("_")] if manual and manual["source"]=="manual" else []))
            if manual_fields & {"title", "artist", "mainartist", "guest", "album", "albumartist", "date", "originaldate", "disc", "disctotal", "track"}:
                raise SafetyError("manual_metadata_review")
            if self.db.one("SELECT 1 FROM journal WHERE file_id=? AND state IN ('prepared','replacing','undoing','conflict')", (row["id"],)):
                raise SafetyError("pending_tag_operation")
            name = PurePosixPath(path).name
            if settings["rename_files"]:
                name = render(settings["file_template"], track_values(candidate, track), FILE_TOKENS, PurePosixPath(path).suffix)
            intermediate = join_path(parent_name(path), name)
            final = relocate(intermediate)
            key = normalized_path(final)
            if key in destinations:
                raise SafetyError("name_collision")
            destinations.add(key)
            # Only other members of this exact indexed album may be displaced;
            # an external or old missing row must remain untouched. Unchanged
            # members are caught by final destination uniqueness below.
            if final != path:
                occupant = self.db.one("SELECT id FROM files WHERE path=? AND id!=?", (final, row["id"]))
                if occupant and occupant["id"] not in {r["id"] for r in rows}:
                    raise SafetyError("index_collision")
            if not scope_allows(settings, final):
                raise SafetyError("outside_scope")
            # A user may deliberately pick a safe template that a generic path parser
            # would not recognise. Existing confirmed release identity, full folder
            # inventory and content hashes establish the grouping here. Full scans keep
            # this hint only while the same indexed file identity and digest still match.
            hint = infer(final, tags)
            hint.update({"organized_confirmed": True, "group_key": group_after, "folder": parent_name(final),
                         "album_folder": folder_after, "recording_only": False,
                         "album": candidate["title"], "artist": candidate["artist"], "title": track["title"],
                         "track": str(track["track"]), "disc": str(track["disc"]),
                         "folder_artist": candidate["artist"], "folder_album": candidate["title"],
                         "folder_year": album_values(candidate)["year"]})
            source_paths[path] = intermediate
            moves.append((path, intermediate))
            files.append({"file_id": row["id"], "before": path, "after": final, "before_hint": loads(row["hint"]),
                          "after_hint": hint, "tags": tags, "digest": row["digest"], "identity": expected[1:5]})
        if self.db.one("SELECT 1 FROM albums WHERE group_key=? AND id!=?", (group_after, album["id"])):
            raise SafetyError("index_collision")
        # Every changed source is staged before its final destination is claimed.
        # Unrelated names remain protected both at preview and by renameat2.
        steps = self._steps(moves, inventory, plan_id) + self._steps([(folder, folder_after)], inventory, plan_id + "d")
        after_inventory = {relocate(source_paths.get(path, path)): value for path, value in inventory.items()}
        if len(after_inventory) != len(inventory):
            raise SafetyError("name_collision")
        return {"album_id": album["id"], "source":source, "state_before":album["state"], "version": album["version"], "selected": album["selected"],
                "album_title":candidate["title"], "album_artist":candidate["artist"],
                "folder_before": folder, "folder_after": folder_after, "group_before": album["group_key"], "group_after": group_after,
                "files": files, "steps": steps, "before_inventory": inventory, "after_inventory": after_inventory,
                "settings": settings}

    def preview(self, album_ids=None, scope="", page=1, limit=50, sort="folder", direction="asc", source="matched", matched_only=False, background_sort=False):
        if source not in {"matched","tags"}:
            raise SafetyError("invalid_organization_source")
        settings = self._settings()
        scope = scope_prefix(scope)
        album_ids = list(dict.fromkeys(album_ids or []))
        if not album_ids and not settings["roots"]:
            return {"items": [], "total": 0, "page": page, "limit": limit}
        where, args = [], []
        if album_ids:
            where.append("a.id IN (" + ",".join("?" for _ in album_ids) + ")")
            args += album_ids
        else:
            where.append("EXISTS (SELECT 1 FROM files f WHERE f.group_key=a.group_key AND f.missing=0)")
            where.append("(" + " OR ".join("(a.folder=? OR substr(a.folder,1,length(?)+1)=?||'/')" for _ in settings["roots"]) + ")")
            args += [root for root in settings["roots"] for _ in range(3)]
        if scope:
            where.append("(a.folder=? OR substr(a.folder,1,length(?)+1)=?||'/')")
            args += [scope]*3
        # Recognition, manual release selection and tag application all update
        # albums.updated; an ordinary unchanged scan does not. Keep matching and
        # rename eligibility separate: planning must still check every safety guard.
        confirmed = "a.deferred=0 AND a.state IN ('matched','selected','partial','applied') AND a.selected IS NOT NULL AND a.version IS NOT NULL"
        if matched_only:
            where.append("(" + confirmed + ")")
        query = " FROM albums a WHERE " + " AND ".join(where)
        total = self.db.one("SELECT COUNT(*) AS n" + query, args)["n"]
        matched_stamp = "(CASE WHEN " + confirmed + " THEN COALESCE((SELECT MAX(COALESCE(j.changed,j.created)) FROM proposals p JOIN journal j ON j.proposal_id=p.id WHERE p.album_id=a.id AND p.version=a.version AND p.applied=1 AND j.state='applied'),a.updated) ELSE 0 END)"
        columns = {"folder": "search_casefold(a.folder)", "album_id": "a.id",
                   "title": "search_casefold(a.title)", "artist": "search_casefold(a.artist)",
                   "indexed_files": "indexed_files", "recent": matched_stamp}
        select = """SELECT a.*,(SELECT COUNT(*) FROM files f
             WHERE f.group_key=a.group_key AND f.missing=0) AS indexed_files,
             """ + matched_stamp + " AS matched_at"
        def plan(album):
            plan_id = uuid.uuid4().hex
            try:
                document = self._plan(album, settings, plan_id, source)
                state = "ready" if document["steps"] else "unchanged"
                error = None
            except (SafetyError, OSError, ValueError, TypeError, KeyError) as exc:
                document = {"album_id": album["id"], "folder_before": album["folder"], "folder_after": album["folder"], "files": []}
                state, error = "skipped", _ordinary_error(exc)
                if isinstance(exc, OrganizationReason):
                    document["error_detail"] = exc.detail
            return plan_id, document, state, error
        if sort in {"state", "file_changes", "title", "artist"}:
            # Preview outcomes and canonical names require checking real files.
            # Only one asynchronous read-only index pass at a time; retain small
            # sort keys, not thousands of plans. Replan only the visible page.
            light = select.replace("SELECT a.*", "SELECT a.id,a.updated,a.state,a.version,a.selected,a.deferred")
            candidates = self.db.all(light + query + " ORDER BY a.id", args)
            signature = tuple((row["id"],row["updated"],row["state"],row["version"],row["selected"],row["deferred"],row["indexed_files"]) for row in candidates)
            def full(album_id):
                return self.db.one(select + " FROM albums a WHERE a.id=?", (album_id,))
            def calculate(cache=None):
                keys = {}
                for item in candidates:
                    if cache is not None and cache["cancelled"].is_set():
                        return
                    album = full(item["id"])
                    if album is None:
                        if cache is not None:
                            cache["error"] = "preview_changed"
                            return
                        raise SafetyError("preview_changed")
                    _, document, state, _ = plan(album)
                    keys[item["id"]] = {
                        "state": state,
                        "file_changes": sum(f["before"] != f["after"] for f in document["files"]),
                        "title": folded(document.get("album_title", album["title"])),
                        "artist": folded(document.get("album_artist", album["artist"])),
                    }
                    if cache is not None:
                        cache["done"] = len(keys)
                if cache is None:
                    return keys
                cache["keys"] = keys
                cache["completed_at"] = time.monotonic()
            if background_sort:
                cache_key = (dumps(settings),scope,tuple(album_ids),source,matched_only,signature)
                with self._sort_lock:
                    cache = self._sort_cache
                    if cache and (cache["key"] != cache_key or cache["cancelled"].is_set()) and cache["thread"].is_alive():
                        cache["cancelled"].set()
                        return {"sorting": True, "done": 0, "total": total}
                    if cache is None or cache["key"] != cache_key or cache["cancelled"].is_set() or (cache["keys"] is not None and time.monotonic()-cache.get("completed_at",0)>300):
                        cache = {"key":cache_key,"cancelled":threading.Event(),"done":0,"keys":None,"error":None}
                        def run():
                            try:
                                calculate(cache)
                            except Exception:
                                cache["error"] = "organization_error"
                        cache["thread"] = threading.Thread(target=run, daemon=True, name="organizer-preview-order")
                        self._sort_cache = cache
                        cache["thread"].start()
                    if cache["error"]:
                        cache["cancelled"].set()
                        raise SafetyError(cache["error"])
                    if cache["keys"] is None:
                        return {"sorting": True, "done": cache["done"], "total": total}
                    keys = cache["keys"]
            else:
                keys = calculate()
            candidates.sort(key=lambda album: keys[album["id"]][sort], reverse=direction=="desc")
            albums = [full(row["id"]) for row in candidates[(page-1)*limit:page*limit]]
            if any(album is None for album in albums):
                raise SafetyError("preview_changed")
        else:
            order = columns[sort] + (" DESC" if direction == "desc" else " ASC")
            albums = self.db.all(select + query + " ORDER BY " + order + ",a.id LIMIT ? OFFSET ?", (*args, limit, (page-1)*limit))
        result = []
        for album in albums:
            plan_id, document, state, error = plan(album)
            if sort in {"state","file_changes","title","artist"}:
                actual = {"state":state,"file_changes":sum(f["before"]!=f["after"] for f in document["files"]),
                          "title":folded(document.get("album_title",album["title"])),
                          "artist":folded(document.get("album_artist",album["artist"]))}
                if actual[sort] != keys[album["id"]][sort]:
                    self.cancel_preview_sort()
                    raise SafetyError("preview_changed")
            # Store a readable identity at preview time. Several distinct
            # album/recording groups can legitimately share one physical
            # folder, including skipped individual tracks. Never conflate
            # them solely because their folder label matches.
            document.update({"source":source, "album_title": document.get("album_title",album["title"]), "album_artist":document.get("album_artist",album["artist"]),
                             "recording_only": not album["group_key"].startswith("album:"),
                             "indexed_files": album["indexed_files"], "matched_at": album["matched_at"]})
            timestamp = now()
            with self.db.connect(immediate=True) as c:
                c.execute("INSERT INTO organization_plans(id,album_id,state,document,created,updated,error) VALUES(?,?,?,?,?,?,?)",
                          (plan_id, album["id"], state, dumps(document), timestamp, timestamp, error))
            result.append(self._display({"id": plan_id, "album_id": album["id"], "state": state,
                                         "document": dumps(document), "created": timestamp, "updated": timestamp, "error": error}))
        return {"items": result, "total": total, "page": page, "limit": limit, "source":source,
                "page_counts": {state: sum(item["state"] == state for item in result)
                                for state in ("ready", "skipped", "unchanged")}}

    def cancel_preview_sort(self):
        with self._sort_lock:
            if self._sort_cache:
                self._sort_cache["cancelled"].set()

    @staticmethod
    def _display(row):
        doc = loads(row["document"], {})
        files = [{"before": x["before"], "after": x["after"]} for x in doc.get("files", [])]
        return {"id": row["id"], "album_id": row["album_id"], "state": row["state"], "source":doc.get("source","matched"),
                "album_title": doc.get("album_title", row.get("current_album_title", "")),
                "album_artist": doc.get("album_artist", row.get("current_album_artist", "")),
                "recording_only": doc.get("recording_only", not row.get("current_group_key", "album:").startswith("album:")),
                "indexed_files": doc.get("indexed_files", row.get("current_indexed_files", len(files))), "matched_at": doc.get("matched_at", 0),
                "file_changes": sum(x["before"] != x["after"] for x in files),
                "folder_before": doc.get("folder_before", ""), "folder_after": doc.get("folder_after", ""),
                "files": files, "error": row["error"], "error_detail": doc.get("error_detail"), "created": row["created"], "updated": row["updated"]}

    def history(self, page=1, limit=30, sort="created", direction="desc", state="all"):
        if state not in {"all", "applied", "undone", "ready", "skipped", "unchanged", "failed", "conflict"}:
            raise SafetyError("invalid_state")
        where, args = ("", []) if state == "all" else (" WHERE p.state=?", [state])
        order = {"created": "p.created", "updated": "p.updated", "state": "p.state",
                 "folder": "search_casefold(json_extract(p.document,'$.folder_before'))", "album_id": "p.album_id",
                 "title": "search_casefold(COALESCE(json_extract(p.document,'$.album_title'),a.title))",
                 "artist": "search_casefold(COALESCE(json_extract(p.document,'$.album_artist'),a.artist))",
                 "indexed_files": "COALESCE(json_extract(p.document,'$.indexed_files'),(SELECT COUNT(*) FROM files f WHERE f.group_key=a.group_key AND f.missing=0))",
                 "file_changes": "(SELECT COUNT(*) FROM json_each(p.document,'$.files') j WHERE json_extract(j.value,'$.before')!=json_extract(j.value,'$.after'))"}[sort]
        order += " DESC" if direction == "desc" else " ASC"
        rows = self.db.all("""SELECT p.*,a.title AS current_album_title,a.artist AS current_album_artist,
                           a.group_key AS current_group_key,
                           (SELECT COUNT(*) FROM files f WHERE f.group_key=a.group_key AND f.missing=0)
                             AS current_indexed_files
                           FROM organization_plans p JOIN albums a ON a.id=p.album_id """
                           + where + " ORDER BY " + order + ",p.id LIMIT ? OFFSET ?", (*args, limit, (page-1)*limit))
        total = self.db.one("SELECT COUNT(*) AS n FROM organization_plans p" + where, args)["n"]
        return {"items": [self._display(row) for row in rows], "total": total, "page": page, "limit": limit}

    @staticmethod
    def _direction(doc, undo):
        if not undo:
            return doc["steps"]
        return [{"before": step["after"], "after": step["before"], "expected": step["expected"]} for step in reversed(doc["steps"])]

    def _verify_index(self, doc, undo, c=None):
        album_id = doc["album_id"]
        album_sql = "SELECT * FROM albums WHERE id=?"
        def one(sql, args):
            return c.execute(sql,args).fetchone() if c is not None else self.db.one(sql,args)
        album = one(album_sql, (album_id,))
        suffix = "after" if undo else "before"
        if not album or album["group_key"] != doc["group_"+suffix] or album["folder"] != doc["folder_"+suffix]:
            raise SafetyError("stale_plan")
        if not undo:
            if album["deferred"]:
                raise SafetyError("album_deferred")
            if album["version"]!=doc["version"] or album["selected"]!=doc["selected"]:
                raise SafetyError("stale_plan")
            if doc.get("source","matched")=="tags":
                if album["state"]!=doc.get("state_before"):
                    raise SafetyError("stale_plan")
            elif album["state"] not in {"matched","selected","partial","applied"}:
                raise SafetyError("stale_plan")
        for file in doc["files"]:
            row = one("SELECT * FROM files WHERE id=?", (file["file_id"],))
            if (not row or row["missing"] or row["error"] or row["path"] != file[suffix] or row["group_key"]!=doc["group_"+suffix] or row["digest"] != file["digest"]
                    or list(stored_identity(dict(row))) != file["identity"] or loads(row["tags"], {}) != file["tags"]):
                raise SafetyError("stale_plan")
            if one("SELECT 1 FROM journal WHERE file_id=? AND state IN ('prepared','replacing','undoing','conflict')", (file["file_id"],)):
                raise SafetyError("pending_tag_operation")

    def _verify_manifest(self, doc, undo, settings=None):
        suffix = "after" if undo else "before"
        if self._inventory(doc["folder_"+suffix], settings) != doc[suffix+"_inventory"]:
            raise SafetyError("changed_file")

    def _ensure_parent_still_inside(self, relative, fd):
        with parent_fd(self.cfg.root, relative) as (current, _):
            a, b = os.fstat(current), os.fstat(fd)
            if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                raise SafetyError("changed_file")

    def _exact_identity(self, relative):
        # Directory listing uses exact case; stat alone may resolve both names on a
        # case-insensitive filesystem and confuse crash recovery for a case-only move.
        with parent_fd(self.cfg.root, relative) as (fd, name):
            with os.scandir(fd) as entries:
                if not any(entry.name == name for entry in entries):
                    return None
            try:
                s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return None
            if stat.S_ISDIR(s.st_mode):
                return ["dir", s.st_dev, s.st_ino]
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
                return ["unsafe"]
            with os.fdopen(regular_fd(fd, name, write=True), "rb") as f:
                if identity(os.fstat(f.fileno())) != identity(s):
                    return ["changed"]
                digest = digest_file(f)
                if identity(os.fstat(f.fileno())) != identity(s):
                    return ["changed"]
            return ["file", *identity(s), digest]

    def _moved(self, step):
        before, after, expect = step["before"], step["after"], step["expected"]
        source, dest = self._exact_identity(before), self._exact_identity(after)
        if source == expect and dest != expect:
            return False
        if source is None and dest == expect:
            return True
        raise SafetyError("recovery_conflict")

    def _move(self, step):
        before, after, expect = step["before"], step["after"], step["expected"]
        if self._exact_identity(before) != expect:
            raise SafetyError("changed_file")
        if self._exact_identity(after) is not None:
            raise SafetyError("name_collision")
        self._collision(before, after)
        if parent_name(before) != parent_name(after):
            raise SafetyError("cross_directory_move")
        # Linux renameat2(RENAME_NOREPLACE) is the authoritative collision gate,
        # including a destination created between preview and this syscall.
        libc = ctypes.CDLL(None, use_errno=True)
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise SafetyError("rename_no_replace_unavailable")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        with parent_fd(self.cfg.root, before) as (fd, name):
            self._ensure_parent_still_inside(before, fd)
            require_writable_directory(fd)
            s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (expect[0] == "file" and (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or list(identity(s)) != expect[1:5])) or (
                expect[0] == "dir" and (not stat.S_ISDIR(s.st_mode) or [s.st_dev, s.st_ino] != expect[1:3])
            ):
                raise SafetyError("changed_file")
            if rename(fd, os.fsencode(name), fd, os.fsencode(PurePosixPath(after).name), 1) != 0:
                code = ctypes.get_errno()
                if code in {errno.EEXIST, errno.ENOTEMPTY}:
                    raise SafetyError("name_collision")
                if code in {errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.EXDEV}:
                    raise SafetyError("rename_no_replace_unavailable")
                raise OSError(code, os.strerror(code))
            os.fsync(fd)
        if self._exact_identity(after) != expect or self._exact_identity(before) is not None:
            raise SafetyError("readback_failed")

    def _progress(self, plan_id, progress):
        with self.db.connect(immediate=True) as c:
            c.execute("UPDATE organization_plans SET progress=?,updated=? WHERE id=?", (progress, now(), plan_id))

    def _state(self, plan_id, state, error=None, progress=None):
        with self.db.connect(immediate=True) as c:
            if progress is None:
                c.execute("UPDATE organization_plans SET state=?,updated=?,error=? WHERE id=?", (state, now(), error, plan_id))
            else:
                c.execute("UPDATE organization_plans SET state=?,updated=?,error=?,progress=? WHERE id=?", (state, now(), error, progress, plan_id))

    def _finish(self, plan_id, doc, undo):
        previous, following = ("after", "before") if undo else ("before", "after")
        self._verify_manifest(doc, not undo)
        with self.db.connect(immediate=True) as c:
            self._verify_index(doc, undo, c)
            # The SQLite path column is unique. Stage only changing indexed
            # paths inside this atomic transaction, never modifying the disk here.
            member_ids = {file["file_id"] for file in doc["files"]}
            for file in doc["files"]:
                occupant = c.execute("SELECT id FROM files WHERE path=?", (file[following],)).fetchone()
                if occupant and occupant["id"] not in member_ids:
                    raise SafetyError("index_collision")
            for file in doc["files"]:
                if file[previous] != file[following]:
                    c.execute("UPDATE files SET path=? WHERE id=?",
                              (f".spdsongtag-index-{plan_id}-{file['file_id']}", file["file_id"]))
            for file in doc["files"]:
                hint = file[following+"_hint"]
                c.execute("UPDATE files SET path=?,folder=?,group_key=?,hint=?,scanned=? WHERE id=?",
                          (file[following], hint["folder"], doc["group_"+following], dumps(hint), now(), file["file_id"]))
                c.execute("UPDATE journal SET path=? WHERE file_id=? AND path=?",
                          (file[following], file["file_id"], file[previous]))
            c.execute("UPDATE albums SET folder=?,group_key=?,updated=? WHERE id=?",
                      (doc["folder_"+following], doc["group_"+following], now(), doc["album_id"]))
            c.execute("UPDATE organization_plans SET state=?,progress=0,updated=?,error=NULL WHERE id=?",
                      ("undone" if undo else "applied", now(), plan_id))
            changes = []
            folder_before = doc["folder_" + previous]
            folder_after = doc["folder_" + following]
            if folder_before != folder_after:
                changes.append({"field": "folder", "before": folder_before, "after": folder_after})
            changes.extend({"field": "file", "before": file[previous], "after": file[following]}
                           for file in doc["files"] if file[previous] != file[following])
            # Only record actual changes after filesystem and index readback,
            # in the same success transaction. Preview/skips remain plans,
            # not claims of successful renaming.
            record_event(self.db, category="organizer", action="undo" if undo else "rename",
                         state="undone" if undo else "applied", c=c, album_id=doc["album_id"],
                         path=folder_after, detail="undo_verified" if undo else "rename_verified",
                         operation_id=plan_id, changes=changes)

    def _rollback(self, row, detail):
        plan_id = row["id"]
        doc = loads(row["document"])
        undo = row["state"] in {"undoing", "rollback_undo"}
        steps = self._direction(doc, undo)
        progress = row["progress"]
        try:
            if row["state"] in {"applying", "undoing"}:
                # The last syscall may have completed without the following SQLite update.
                if progress < len(steps) and self._moved(steps[progress]):
                    progress += 1
                self._state(plan_id, "rollback_undo" if undo else "rollback_apply", detail, progress)
            while progress:
                step = steps[progress-1]
                if self._moved(step):
                    reverse = {"before": step["after"], "after": step["before"], "expected": step["expected"]}
                    self._move(reverse)
                progress -= 1
                self._progress(plan_id, progress)
            self._verify_manifest(doc, undo)
            self._verify_index(doc, undo)
            self._state(plan_id, "applied" if undo else "failed", detail, 0)
        except Exception:
            self._state(plan_id, "conflict", "recovery_conflict")
            raise SafetyError("organization_conflict") from None

    def _check_writable_plan(self, doc, undo):
        """Check each current source parent before any plan-state mutation."""
        require_write_root(self.cfg)
        suffix = "after" if undo else "before"
        parents = set()
        if doc["folder_before"] != doc["folder_after"]:
            parents.add(parent_name(doc["folder_" + suffix]))
        for file in doc["files"]:
            if PurePosixPath(file["before"]).name != PurePosixPath(file["after"]).name:
                parents.add(parent_name(file[suffix]))
        for parent in parents:
            with directory_fd(self.cfg.root, parent) as fd:
                require_writable_directory(fd)

    def _execute(self, plan_id, params, undo, current=None):
        require_write_root(self.cfg)
        if params.get("confirmed") is not True:
            raise SafetyError("confirmation_required")
        row = self.db.one("SELECT * FROM organization_plans WHERE id=?", (plan_id,))
        if not row:
            raise SafetyError("plan_not_found")
        done, expected = ("undone", "applied") if undo else ("applied", "ready")
        if row["state"] == done:
            return  # Idempotent retry of a successfully completed job item.
        if row["state"] != expected:
            raise SafetyError("plan_not_ready")
        doc = loads(row["document"])
        if self.db.one("SELECT 1 FROM organization_plans WHERE album_id=? AND id!=? AND state IN ('applying','undoing','rollback_apply','rollback_undo','conflict')", (row["album_id"], plan_id)):
            raise SafetyError("organization_conflict")
        paths = (*doc["before_inventory"], *doc["after_inventory"])
        current = current or self._settings
        settings = current()
        if undo and doc.get("automatic") and self.automatic_settings and not all(scope_allows(settings, p) for p in paths):
            current = self.automatic_settings
            settings = current()
        # A changed configuration invalidates an unapplied plan. Undo is allowed even if
        # rules later changed, but only when both paths are still inside the current scope.
        try:
            if not valid_exclusions(settings):
                raise SafetyError("exclusion_outside_scope")
            if (not undo and settings != doc["settings"]) or any(
                not scope_allows(settings, path) for path in paths
            ):
                raise SafetyError("scope_changed")
            self._verify_index(doc, undo)
            self._verify_manifest(doc, undo, settings)
            self._check_writable_plan(doc, undo)
        except (SafetyError, OSError) as exc:
            detail = _ordinary_error(exc)
            self._state(plan_id, "applied" if undo else "failed", detail, 0)
            raise SafetyError(detail) from exc
        self._state(plan_id, "undoing" if undo else "applying", progress=0)
        try:
            steps = self._direction(doc, undo)
            for i, step in enumerate(steps, 1):
                if current() != settings:
                    raise SafetyError("scope_changed")
                self._move(step)
                self._progress(plan_id, i)
            if current() != settings:
                raise SafetyError("scope_changed")
            self._finish(plan_id, doc, undo)
        except Exception as exc:
            detail = _ordinary_error(exc)
            active = self.db.one("SELECT * FROM organization_plans WHERE id=?", (plan_id,))
            if active["state"] in {"applying", "undoing", "rollback_apply", "rollback_undo"}:
                self._rollback(active, detail)
            raise SafetyError(detail) from exc

    def apply(self, plan_id, params):
        self._execute(plan_id, params, False)

    def undo(self, plan_id, params):
        self._execute(plan_id, params, True)

    def recover(self):
        # Called by the single worker before processing any queued jobs or scans. A failed
        # or ambiguous recovery is retained as a conflict; never continue a partial rename.
        for row in self.db.all("SELECT * FROM organization_plans WHERE state IN ('applying','undoing','rollback_apply','rollback_undo') ORDER BY created"):
            try:
                require_write_root(self.cfg)
            except SafetyError as exc:
                self._state(row["id"], "conflict", "write_disabled_recovery" if str(exc)=="write_disabled" else str(exc))
                continue
            try:
                self._rollback(row, "interrupted_organization")
            except SafetyError:
                pass
