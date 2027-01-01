"""Lossless metadata-only editing through Mutagen. Only requested fields changed."""
from pathlib import PurePosixPath
import math
import os
import re
import struct
import unicodedata
import mutagen
from mutagen.id3 import ID3, TIT2, TPE1, TPE2, TALB, TDRC, TCON, TRCK, TPOS, TCOM, TXXX, UFID, APIC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, MP4FreeForm, MP4Cover
from mutagen.flac import FLAC, Picture
from mutagen.oggvorbis import OggVorbis
from mutagen.oggopus import OggOpus
from base64 import b64encode,b64decode

EXTENSIONS = {".mp3",".flac",".m4a",".mp4",".ogg",".oga",".opus"}
HINT_VERSION = 5
_AUDIO_TYPES = (MP3, MP4, FLAC, OggVorbis, OggOpus)
_FORMATS = {MP3:"MP3", MP4:"M4A", FLAC:"FLAC", OggVorbis:"OGG", OggOpus:"OPUS"}
_EXPECTED_TYPES = {".mp3": (MP3,), ".flac": (FLAC,), ".m4a": (MP4,), ".mp4": (MP4,),
                   ".ogg": (OggVorbis, OggOpus), ".oga": (OggVorbis, OggOpus), ".opus": (OggOpus,)}
_PARSER_ERRORS = (mutagen.MutagenError, ValueError, TypeError, EOFError, IndexError, struct.error)

BASE_FIELDS = ("title","artist","album","albumartist","date","genre","track","tracktotal","disc","disctotal","composer",
               "release_id","release_group_id","recording_id","track_id","artist_id","albumartist_id","originaldate","barcode","catalog","mainartist","guest")
ID3_FRAMES = {"title":TIT2,"artist":TPE1,"albumartist":TPE2,"album":TALB,"date":TDRC,"genre":TCON,"composer":TCOM}
ID3_CUSTOM = {"release_id":"MusicBrainz Album Id","release_group_id":"MusicBrainz Release Group Id",
              "track_id":"MusicBrainz Release Track Id","artist_id":"MusicBrainz Artist Id","albumartist_id":"MusicBrainz Album Artist Id",
              "originaldate":"originaldate","barcode":"BARCODE","catalog":"CATALOGNUMBER","mainartist":"SPD MAIN ARTIST","guest":"SPD FEATURED ARTISTS"}
VORBIS = {"title":"title","artist":"artist","album":"album","albumartist":"albumartist","date":"date","genre":"genre",
          "track":"tracknumber","tracktotal":"tracktotal","disc":"discnumber","disctotal":"disctotal","composer":"composer",
          "release_id":"musicbrainz_albumid","release_group_id":"musicbrainz_releasegroupid","recording_id":"musicbrainz_trackid",
          "track_id":"musicbrainz_releasetrackid","artist_id":"musicbrainz_artistid","albumartist_id":"musicbrainz_albumartistid",
          "originaldate":"originaldate","barcode":"barcode","catalog":"catalognumber","mainartist":"spd_main_artist","guest":"spd_featured_artists"}
MP4_FIELDS = {"title":"\xa9nam","artist":"\xa9ART","album":"\xa9alb","albumartist":"aART","date":"\xa9day","genre":"\xa9gen","composer":"\xa9wrt"}
MP4_CUSTOM = {**ID3_CUSTOM,"recording_id":"MusicBrainz Track Id"}
FREEFORM = "----:com.apple.iTunes:"

def first(value):
    if isinstance(value, (tuple,list)):
        return str(value[0]) if value else ""
    return str(value) if value is not None else ""

def parts(value):
    raw = first(value).split("/",1)
    return raw[0], raw[1] if len(raw)>1 else ""

def number(value):
    try: return int(first(value).split("/")[0])
    except (ValueError,TypeError): return 0

def _extension(obj, path_hint=None):
    # The scanner opens an already validated dirfd. Its file object's name may
    # be an integer, so pass the known relative path as a hint only, never open
    # a path supplied to this function.
    name = path_hint if path_hint is not None else getattr(obj, "name", None)
    if not isinstance(name, (str, os.PathLike)):
        return ""
    return PurePosixPath(os.fspath(name)).suffix.casefold()


def _io_cause(exc):
    # Mutagen wraps some real I/O failures. Preserve underlying errno-bearing
    # errors for the scanner's mount / permission safety classification.
    visited = set()
    while exc is not None and id(exc) not in visited:
        visited.add(id(exc))
        if isinstance(exc, OSError) and (exc.errno is not None or isinstance(exc, PermissionError)):
            raise exc
        exc = exc.__cause__ or exc.__context__


def _load_audio(obj, path_hint=None):
    expected = _EXPECTED_TYPES.get(_extension(obj, path_hint), ())
    obj.seek(0)
    guess = None
    guessed_error = False
    try:
        # Supply a neutral name only to the scorer, never the existing
        # extension: Mutagen uses a non-empty filename ahead of frame headers
        # on some score ties. The object itself remains the single open source.
        guess = mutagen.File(fileobj=obj, filename="stream")
    except _PARSER_ERRORS as exc:
        _io_cause(exc)
        guessed_error = True

    if isinstance(guess, _AUDIO_TYPES) and (not expected or isinstance(guess, expected)):
        audio = guess
    elif isinstance(guess, _AUDIO_TYPES) and expected:
        # Recognized content of a different supported kind is not a request
        # to re-encode or rename it. A leading ID3 tag is the documented
        # exception: FLAC's strict parser may validate a FLAC behind it.
        obj.seek(0)
        if expected != (FLAC,) or not isinstance(guess, MP3) or obj.read(3) != b"ID3":
            raise ValueError("audio_format_mismatch")
        try:
            obj.seek(0)
            audio = FLAC(obj)
        except _PARSER_ERRORS as exc:
            _io_cause(exc)
            raise ValueError("audio_format_mismatch") from exc
    elif expected and (guess is None or
                       isinstance(guess, mutagen.id3.ID3FileType)):
        # Header detection alone misses some anonymous-descriptor MPEG streams
        # and a FLAC carrying a leading ID3 tag. The declared format parser
        # still validates audio content; no extension-based blind acceptance.
        audio = None
        for parser in expected:
            try:
                obj.seek(0)
                audio = parser(obj)
                break
            except _PARSER_ERRORS as exc:
                _io_cause(exc)
        if audio is None:
            if isinstance(guess, _AUDIO_TYPES):
                raise ValueError("audio_format_mismatch")
            raise ValueError("audio_parse_error")
    elif guess is not None:
        raise ValueError("unsupported_audio")
    else:
        raise ValueError("audio_parse_error" if guessed_error else "unsupported_audio")

    if isinstance(audio, MP3) and getattr(audio.info, "layer", 3) != 3:
        raise ValueError("unsupported_audio")
    return audio


def read_audio(obj, path_hint=None):
    audio = _load_audio(obj, path_hint)
    try:
        return _read_metadata(audio)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid_audio_metadata") from exc


def read_organization_tags(obj, path_hint=None):
    """Read the actual embedded metadata and a conservative compilation marker.
    No provider requests, audio conversion or metadata writes are performed.
    """
    audio = _load_audio(obj, path_hint)
    try:
        info = _read_metadata(audio)
        tags = audio.tags or {}
        markers = []
        if isinstance(audio, MP3):
            frame = tags.get("TCMP")
            if frame:
                markers.extend(getattr(frame,"text",[]))
            for frame in tags.getall("TXXX") if hasattr(tags,"getall") else ():
                if str(getattr(frame,"desc","")).casefold() in {"compilation","tcmp"}:
                    markers.extend(getattr(frame,"text",[]))
        elif isinstance(audio, MP4):
            if "cpil" in tags:
                markers.append(tags["cpil"])
        else:
            for field in ("compilation","tcmp"):
                if field in tags:
                    value=tags[field]
                    markers.extend(value if isinstance(value,(list,tuple)) else [value])
        # Only explicit false/zero is safe. Unknown nonempty markers require review.
        compiled = any(str(x).strip().casefold() not in {"","0","false","no","none"} for x in markers)
        return info["tags"],compiled
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid_audio_metadata") from exc


def _read_metadata(audio):
    t = audio.tags
    result = {}
    if isinstance(audio,MP3):
        if t:
            for field, frame in ID3_FRAMES.items():
                item = t.get(frame.__name__)
                if item: result[field] = first(item.text)
            for field, desc in ID3_CUSTOM.items():
                item = t.get("TXXX:"+desc)
                if item: result[field] = first(item.text)
            if not result.get("originaldate") and t.get("TDOR"):
                result["originaldate"]=first(t["TDOR"].text)
            rec = t.get("UFID:http://musicbrainz.org")
            if rec: result["recording_id"] = rec.data.decode("utf-8", "replace")
            for key, n, total in (("TRCK","track","tracktotal"),("TPOS","disc","disctotal")):
                if t.get(key):
                    result[n],result[total] = parts(t[key].text)
            result["has_cover"] = bool(t.getall("APIC"))
    elif isinstance(audio,MP4):
        t=t or {}
        for field,key in MP4_FIELDS.items():
            if key in t: result[field]=first(t[key])
        for field,desc in MP4_CUSTOM.items():
            val=t.get(FREEFORM+desc)
            if val: result[field]=bytes(val[0]).decode("utf-8","replace")
        for key,n,total in (("trkn","track","tracktotal"),("disk","disc","disctotal")):
            if t.get(key):
                result[n],result[total] = (str(v) if v else "" for v in t[key][0])
        result["has_cover"]=bool(t.get("covr"))
    else:
        t=t or {}
        for field,key in VORBIS.items():
            if key in t: result[field]=first(t[key])
        for n,total in (("track","tracktotal"),("disc","disctotal")):
            if result.get(n):
                base, count=parts(result[n]);result[n]=base
                if count and not result.get(total): result[total]=count
        result["has_cover"] = bool(audio.pictures) if isinstance(audio,FLAC) else bool(t.get("metadata_block_picture"))
    fmt = next(value for audio_type, value in _FORMATS.items() if isinstance(audio, audio_type))
    length = float(audio.info.length)
    bitrate = int(getattr(audio.info,"bitrate",0) or 0)
    if not math.isfinite(length) or length <= 0 or bitrate < 0:
        raise ValueError("invalid_audio_metadata")
    return dict(tags={k:v for k,v in result.items() if v != ""},format=fmt,
                length=length,bitrate=bitrate)

def artwork_matches(obj, data, path_hint=None):
    """Verify exact new embedded bytes, not just presence of an artwork tag."""
    obj.seek(0)
    audio=_load_audio(obj,path_hint)
    t=audio.tags or {}
    if isinstance(audio,MP3):pics=[bytes(x.data) for x in t.getall("APIC")]
    elif isinstance(audio,MP4):pics=[bytes(x) for x in t.get("covr",[])]
    elif isinstance(audio,FLAC):pics=[bytes(x.data) for x in audio.pictures]
    else:pics=[bytes(Picture(b64decode(x)).data) for x in t.get("metadata_block_picture",[])]
    return pics==[data]

def write_audio(obj, changes, cover=None, path_hint=None, replace_artwork=False):
    audio = _load_audio(obj, path_hint)
    # Reject malformed/unsupported metadata before altering a single byte.
    try:
        _read_metadata(audio)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid_audio_metadata") from exc
    if audio.tags is None: audio.add_tags()
    t=audio.tags
    for field,val in changes.items():
        if field not in BASE_FIELDS or not isinstance(val,str) or not val.strip():
            raise ValueError("invalid_tag")
    if isinstance(audio,MP3):
        for field,frame in ID3_FRAMES.items():
            if field in changes:
                t.setall(frame.__name__,[frame(encoding=3,text=[changes[field]])])
        for field,desc in ID3_CUSTOM.items():
            if field in changes:
                t.add(TXXX(encoding=3,desc=desc,text=[changes[field]]))
        if "recording_id" in changes:
            t.add(UFID(owner="http://musicbrainz.org",data=changes["recording_id"].encode()))
        for key,cls,n,total in (("TRCK",TRCK,"track","tracktotal"),("TPOS",TPOS,"disc","disctotal")):
            if n in changes or total in changes:
                oldn,oldt=parts(t[key].text) if key in t else ("","")
                a,b=changes.get(n,oldn),changes.get(total,oldt)
                if a: t.setall(key,[cls(encoding=3,text=[a+("/"+b if b else "")])])
        if cover:
            if replace_artwork:t.delall("APIC")
            t.add(APIC(encoding=3,mime=cover[0],type=3,desc="Front cover",data=cover[1]))
        version=3 if t.version[:2] == (2,3) else 4
        obj.seek(0)
        audio.save(obj,v2_version=version)
    elif isinstance(audio,MP4):
        for field,key in MP4_FIELDS.items():
            if field in changes: t[key]=[changes[field]]
        for field,desc in MP4_CUSTOM.items():
            if field in changes: t[FREEFORM+desc]=[MP4FreeForm(changes[field].encode())]
        for key,n,total in (("trkn","track","tracktotal"),("disk","disc","disctotal")):
            if n in changes or total in changes:
                oldn,oldt=t.get(key,[(0,0)])[0]
                t[key]=[(int(changes.get(n,oldn)),int(changes.get(total,oldt)))]
        if cover: t["covr"]=[MP4Cover(cover[1],imageformat=MP4Cover.FORMAT_PNG if cover[0]=="image/png" else MP4Cover.FORMAT_JPEG)]
        obj.seek(0)
        audio.save(obj)
    else:
        for field,key in VORBIS.items():
            if field in changes: t[key]=[changes[field]]
        if cover:
            pic=Picture();pic.type=3;pic.mime=cover[0];pic.desc="Front cover";pic.data=cover[1]
            if isinstance(audio,FLAC):
                if replace_artwork:audio.clear_pictures()
                audio.add_picture(pic)
            else: t["metadata_block_picture"]=[b64encode(pic.write()).decode("ascii")]
        obj.seek(0)
        audio.save(obj)

# Generic collection names do not constitute an album or artist.
_COLLECTION = re.compile(r"^(?:(?:all|mixed|various|random|loose|compilations?|playlists?|singles?|music|songs?|tracks?|audio|albums?|discographies|disco(?:graphy)?|składanki|kompilacje|muzyka|utwory|pliki|albumy|dyskografie|soundtracks?|ost|unsorted|nieposortowane|różne|rozne|wszystko(?: i nic)?)(?:[ _-]+(?:music|songs|tracks|luzem|utwory))?)$", re.I)
_CD = re.compile(r"(?:cd|disc|disk|dysk|płyta)[\s_.-]*(\d+)",re.I)
_SPLIT = re.compile(r"\s+[-–—]\s+")
_NUM = re.compile(r"^(?:(?:cd)?(\d{1,2})[-._](\d{1,3})|(\d{1,3}))[\s._-]+(.+)$", re.I)
_YEAR = re.compile(r"^(?:[\[(])?((?:19|20)\d{2})(?:[\])])?[\s._-]+(.+)$")
_EDITION = re.compile(r"\b(remaster(?:ed)?|deluxe|expanded|anniversary|special edition|reissue|collector(?:'s)? edition)\b",re.I)

_MIXED_NAMES = {"składanki", "skladanki", "kompilacje", "compilations", "compilation",
                "mixed", "playlists", "playlist", "loose", "random", "różne", "rozne",
                "wszystko i nic", "all in one", "all-in-one",
                "singles", "single", "various", "various artists"}
_SOUNDTRACK_NAMES = {"soundtrack", "soundtracks", "ost"}
_VARIOUS_ARTISTS = {"various artists", "various", "v.a", "va", "różni wykonawcy"}


def _label(value):
    """Normalize decorative collection-name separators, not a stored path."""
    value = unicodedata.normalize("NFC", str(value or "")).casefold().strip(" ._-")
    return re.sub(r"[\s_]+", " ", value)


def collection_name(value):
    name = _label(value)
    return not name or name in _MIXED_NAMES or name in _SOUNDTRACK_NAMES or bool(_COLLECTION.fullmatch(name))

def split_numbers(value):
    match=_NUM.match(value)
    if not match:return "", "", value
    return match.group(1) or "", match.group(2) or match.group(3), match.group(4)

def album_path(album_dir, tags=None):
    """Folder-derived hypotheses; a decorated collection is never an artist.

    Split only the first artist separator, or the artist/year separator pair;
    leave hyphens inside album names intact. In soundtrack collection folders
    recognize a conventional OST prefix without treating OST as the artist.
    """
    tags = tags or {}
    name=album_dir.name
    parent=album_dir.parent.name
    artist="" if collection_name(parent) else parent
    year=""; explicit=False
    parts=_SPLIT.split(name, maxsplit=2)
    if (len(parts)==3 and _label(parts[0]) in _SOUNDTRACK_NAMES and
            _label(parent) in _SOUNDTRACK_NAMES):
        # OST - ARTIST - ALBUM. Only drop the explicit genre prefix under the
        # soundtrack collection, not in an arbitrarily named artist folder.
        name = _SPLIT.split(name, maxsplit=1)[1]
        parts = _SPLIT.split(name, maxsplit=2)
    if len(parts)>=3 and re.fullmatch(r"(?:19|20)\d{2}",parts[1]):
        artist,year,name=parts;explicit=True
    else:
        prefix=_YEAR.match(name)
        if prefix:
            year,name=prefix.groups();explicit=True
        else:
            first, *rest = _SPLIT.split(name, maxsplit=1)
            tag_artist = tags.get("albumartist") or tags.get("artist", "")
            # Parent artist hierarchy wins unless the artist prefix agrees
            # with the hierarchy or embedded album artist.
            if (rest and not collection_name(first) and
                    (not artist or _label(first)==_label(artist) or _label(first)==_label(tag_artist))):
                artist,name=first,rest[0];explicit=True
    if not year:
        tail=re.search(r"\s*[\[(]((?:19|20)\d{2})[\])]\s*$",name)
        if tail:year=tail.group(1);name=name[:tail.start()].strip();explicit=True
        else:
            tail=re.search(r"\s+[-–—]\s+((?:19|20)\d{2})$",name)
            if tail:year=tail.group(1);name=name[:tail.start()].strip();explicit=True
    edition=_EDITION.search(name)
    return artist,name,year,edition.group(0) if edition else "",explicit

def infer(relative, tags):
    p=PurePosixPath(relative)
    folder="" if str(p.parent)=="." else str(p.parent)
    discmatch=_CD.fullmatch(p.parent.name)
    album_dir=p.parent.parent if discmatch else p.parent
    album_folder="" if str(album_dir)=="." else str(album_dir)
    folder_artist,folder_album,folder_year,edition,explicit=album_path(album_dir, tags)
    raw=p.stem
    fd,ft,filename_title=split_numbers(raw)
    filename_artist=""
    parts=_SPLIT.split(filename_title,maxsplit=1)
    if len(parts)==2 and (not ft or parts[0].casefold()==str(tags.get("artist") or folder_artist or "").casefold()):
        # Handles ARTIST - CD01-01 - Title and ARTIST - 01 - Title.
        filename_artist=parts[0]
        fd2,ft2,filename_title=split_numbers(parts[1])
        fd,ft=fd or fd2,ft or ft2
    filename_title=filename_title.replace("_"," ")
    # A generic folder or root is never a common release. Structured albums can
    # instead be identified by year/disc, matching folder/album metadata or
    # numbered files inside an artist/album hierarchy.
    tag_album=str(tags.get("album",""))
    tagged_folder=bool(tag_album and _label(tag_album)==_label(folder_album))
    tag_artist=tags.get("albumartist") or tags.get("artist","")
    agrees_artist=bool(folder_artist and tag_artist and _label(folder_artist)==_label(tag_artist))
    structured=bool(album_folder and not collection_name(album_dir.name))
    album_mode=bool(structured and
                    (discmatch or explicit or tagged_folder or
                     (folder_artist and ft and (not filename_artist or _label(filename_artist)==_label(folder_artist))) or
                     agrees_artist))
    if any(_label(part) in _MIXED_NAMES for part in album_dir.parts):
        album_mode=False
    elif not album_mode and structured and folder_artist and not filename_artist:
        # Artist/Album/Title needs no preexisting tags or track prefix.
        album_mode=True
    # A confirmed external release ID and strongly contradictory album title
    # together are evidence that an individual file belongs to another
    # release. Keep it separate rather than silently merging it. Plain stale
    # title/artist tags alone are not authoritative over explicit folder data.
    release_id=str(tags.get("release_id", ""))
    if (album_mode and re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", release_id, re.I)
            and tag_album and folder_album and _label(tag_album)!=_label(folder_album)):
        # A remaster/deluxe suffix can distinguish editions without representing
        # a different album title. Let the matcher evaluate edition evidence.
        base=re.sub(r"\s*[\[(][^\])]*(?:remaster|deluxe|expanded|anniversary|edition)[^\])]*[\])]\s*$",
                    "", folder_album, flags=re.I)
        if _label(tag_album)!=_label(base):
            album_mode=False
    if album_mode:
        group="album:"+album_folder
        # A year or other folder decoration must not turn the parent folder of a
        # tagged compilation into its artist.
        album_artist=tags.get("albumartist") if tagged_folder else ""
        if album_artist and explicit and _label(album_artist) not in _VARIOUS_ARTISTS:
            album_artist=""
        artist=album_artist or folder_artist or tag_artist or filename_artist
        album=folder_album
        title=filename_title or tags.get("title","")
    else:
        group="file:"+relative
        artist=filename_artist or tags.get("artist","")
        album=""
        title=filename_title or tags.get("title","")
    # Explicit file/dir numbering wins over stale numbering in metadata.
    return dict(version=HINT_VERSION, folder=folder,album_folder=album_folder if album_mode else folder,group_key=group,
                album=album,artist=artist,title=title,track=ft or tags.get("track",""),
                disc=(discmatch.group(1) if discmatch else fd) or tags.get("disc") or "1",
                recording_only=not album_mode, filename_title=filename_title, filename_artist=filename_artist,
                filename_track=ft, filename_disc=(discmatch.group(1) if discmatch else fd),
                folder_artist=folder_artist if album_mode else "", folder_album=folder_album if album_mode else "",
                folder_year=folder_year if album_mode else "", folder_edition=edition if album_mode else "",
                release_id=tags.get("release_id",""))
