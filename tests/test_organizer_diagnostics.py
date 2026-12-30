"""Grouping, declared-format detection and organizer diagnostics using synthetic data only."""
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from spdsongtag.config import Config
from spdsongtag.db import DB, dumps, loads, now
from spdsongtag.filesystem import SafetyError, safe_file
from spdsongtag.organizer import Organizer
from spdsongtag.tags import HINT_VERSION, infer, read_audio, write_audio

from test_matching_evidence import release, uid, file as fixture_file
from spdsongtag.matching import evaluate

class GroupingDiagnosticsTest(unittest.TestCase):
    def test_collection_prefixes_artist_album_and_title_hyphen(self):
        a = infer("_Albumy/FIXTURE ARTIST - Fixture Album - Extra/01 - Track One.flac", {"artist":"Fixture Artist"})
        b = infer("_Albumy/FIXTURE ARTIST - Fixture Album - Extra/FIXTURE ARTIST - 02 - Track Two.flac",
                  {"artist":"Fixture Artist", "album":"Fixture Album - Extra"})
        self.assertEqual(a["group_key"], b["group_key"])
        self.assertEqual(a["group_key"], "album:_Albumy/FIXTURE ARTIST - Fixture Album - Extra")
        self.assertEqual(a["album"], "Fixture Album - Extra")
        self.assertEqual(a["artist"], "FIXTURE ARTIST")
        self.assertFalse(a["recording_only"])
        self.assertEqual(a["version"], HINT_VERSION)
        self.assertEqual(b["track"], "02")

    def test_soundtracks_and_discography_are_collection_parents(self):
        a = infer("_Soundtracks/OST - FIXTURE ARTIST - Fixture Soundtrack/01.flac", {})
        b = infer("_Soundtracks/OST - FIXTURE ARTIST - Fixture Soundtrack/02.flac", {})
        self.assertEqual(a["group_key"], b["group_key"])
        self.assertEqual(a["artist"], "FIXTURE ARTIST")
        self.assertEqual(a["album"], "Fixture Soundtrack")
        c = infer("_Dyskografie/FIXTURE ARTIST/Fixture Album/01.flac", {})
        self.assertEqual(c["artist"], "FIXTURE ARTIST")
        self.assertEqual(c["album"], "Fixture Album")
        direct = infer("_Soundtracks/Fixture Artist - Fixture Song.flac", {"album":"Fixture Album"})
        self.assertTrue(direct["recording_only"])

    def test_decorated_compilation_remains_recording_only(self):
        a = infer("_Składanki/Fixture Artist - Fixture Album/Fixture Artist - Track One.flac", {})
        b = infer("_Składanki/Fixture Artist - Fixture Album/Fixture Artist - Track Two.flac", {})
        self.assertTrue(a["recording_only"])
        self.assertTrue(b["recording_only"])
        self.assertNotEqual(a["group_key"], b["group_key"])
        self.assertTrue(infer("_Albumy/Track.flac", {"album":"Fixture Album"})["recording_only"])
        unsorted = infer("_Unsorted/FIXTURE ARTIST - Fixture Album/01 - Track.flac",{})
        self.assertFalse(unsorted["recording_only"])

    def test_contradictory_confirmed_album_kept_separate(self):
        path = "_Albumy/FIXTURE ARTIST - Fixture Album/"
        same = infer(path+"01 - Song.flac", {"album":"Fixture Album", "release_id":uid(1)})
        different = infer(path+"02 - Other.flac", {"album":"Different Album","release_id":uid(2)})
        self.assertFalse(same["recording_only"])
        self.assertTrue(different["recording_only"])
        self.assertNotEqual(same["group_key"], different["group_key"])
        # If both claim the same album name but different editions/IDs, the
        # shared path is only a hypothesis. Matcher must block the conflict.
        rows = [fixture_file(1, path+"CD1/01 - Fixture Song.flac", {"album":"Fixture Album","release_id":uid(1)}),
                fixture_file(2, path+"CD2/01 - Fixture Duo.flac", {"album":"Fixture Album","release_id":uid(2)})]
        candidate=evaluate({"title":"Fixture Album","artist":"Fixture Artist"}, rows, release())
        self.assertIsNotNone(candidate)
        self.assertTrue(candidate["id_conflict"])
        self.assertLessEqual(candidate["score"],74)
        self.assertFalse(candidate["auto_eligible"])


class AudioDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()
    def synth(self, name, codec, rate=44100, extra=()):
        p=self.root/name
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",f"anullsrc=r={rate}:cl=mono","-t","0.21","-c:a",codec,*extra,str(p)],check=True)
        return p

    def test_anonymous_mpeg2_mp3_declared_parser_roundtrip(self):
        p=self.synth("Fixture.MP3","libmp3lame",22050,("-id3v2_version","0","-write_id3v1","0","-write_xing","0"))
        with safe_file(self.root,p.name) as f:
            self.assertIsInstance(f.name,int)
            # Deterministically simulate generic header discovery failing. A
            # strict MP3 parser still must validate actual stream content.
            with patch("spdsongtag.tags.mutagen.File",return_value=None):
                info=read_audio(f,p.name)
        self.assertEqual(info["format"],"MP3")
        self.assertGreater(info["length"],0)
        with p.open("r+b") as f, patch("spdsongtag.tags.mutagen.File",return_value=None):
            write_audio(f,{"title":"Synthetic fixture"},path_hint=p.name)
        with p.open("rb") as f:
            self.assertEqual(read_audio(f)["tags"]["title"],"Synthetic fixture")

    def test_flac_with_leading_id3_header(self):
        p=self.synth("Fixture.FLAC","flac")
        # FLAC readers permit a legacy ID3 prefix. Header-only guessing may
        # see only ID3, but FLAC's parser must verify its stream marker.
        p.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00"+p.read_bytes())
        with safe_file(self.root,p.name) as f:
            info=read_audio(f,p.name)
        self.assertEqual(info["format"],"FLAC")
        self.assertGreater(info["length"],0)
        with p.open("r+b") as f:
            write_audio(f,{"title":"Synthetic fixture"},path_hint=p.name)
        with p.open("rb") as f:
            self.assertEqual(read_audio(f,p.name)["tags"]["title"],"Synthetic fixture")

    def test_mismatch_and_invalid_payload_are_not_written(self):
        p=self.synth("fixture.flac","flac")
        wrong=self.root/"wrong.mp3"
        p.rename(wrong)
        before=wrong.read_bytes()
        with safe_file(self.root,wrong.name) as f:
            with self.assertRaisesRegex(ValueError,"audio_format_mismatch"):
                read_audio(f,wrong.name)
        with wrong.open("r+b") as f:
            with self.assertRaisesRegex(ValueError,"audio_format_mismatch"):
                write_audio(f,{"title":"Must not be written"},path_hint=wrong.name)
        self.assertEqual(wrong.read_bytes(),before)
        invalid=self.root/"bad.mp3"
        bad=b"fixture invalid payload"
        invalid.write_bytes(bad)
        with safe_file(self.root,invalid.name) as f:
            with self.assertRaisesRegex(ValueError,"audio_parse_error"):
                read_audio(f,invalid.name)
        with invalid.open("r+b") as f:
            with self.assertRaisesRegex(ValueError,"audio_parse_error"):
                write_audio(f,{"title":"Must not be written"},path_hint=invalid.name)
        self.assertEqual(invalid.read_bytes(),bad)


class OrganizerBlockedPreviewTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();base=pathlib.Path(self.temp.name)
        self.root=base/"library";self.root.mkdir()
        (self.root/"Albums"/"Fixture Album").mkdir(parents=True)
        (self.root/"Albums"/"Subfolder").mkdir()
        (self.root/"Albums-sibling").mkdir()
        (self.root/"Other").mkdir()
        self.db=DB(base/"db.sqlite3")
        self.org=Organizer(self.db,Config(self.root,base/"data",write_enabled=True))
    def tearDown(self):
        self.temp.cleanup()
    def test_exclusion_must_be_strict_descendant_and_saved_invalid_remains_visible(self):
        root_settings={"roots":["Albums"],"excluded":["Albums/Subfolder"]}
        self.org.save(root_settings)
        for invalid in ("Albums","Albums-sibling","Other"):
            with self.assertRaisesRegex(SafetyError,"exclusion_outside_scope"):
                self.org.save({"roots":["Albums"],"excluded":[invalid]})
        with self.assertRaisesRegex(SafetyError,"exclusion_outside_scope"):
            self.org.save({"roots":["Albums","Albums/Subfolder"],"excluded":["Albums/Subfolder"]})
        # Old invalid settings remain visible rather than silently deleting exclusions.
        existing=self.org._settings()
        existing["roots"]=["Other"]
        self.db.set_setting("organization",existing)
        self.assertEqual(self.org.settings()["excluded"],["Albums/Subfolder"])
        with self.assertRaisesRegex(SafetyError,"exclusion_outside_scope"):
            self.org.save({"roots":["Other"],"excluded":["Albums/Subfolder"]})
        self.assertEqual(self.org.save({"excluded":[]})["excluded"],[])
    def test_skipped_rows_distinguish_recordings_and_do_not_claim_success(self):
        folder="Albums/Fixture Album"
        self.org.save({"roots":["Albums"],"excluded":[],"rename_files":True})
        with self.db.connect() as c:
            for n in (1,2):
                path=f"{folder}/Fixture {n}.flac";group="file:"+path
                c.execute("INSERT INTO albums(group_key,folder,title,artist,updated) VALUES(?,?,?,?,?)",
                          (group,folder,f"Fixture {n}","Fixture Artist",now()))
                hint=infer(path,{})
                c.execute("""INSERT INTO files(path,folder,group_key,tags,hint,format,missing,scanned)
                             VALUES(?,?,?,?,?,?,0,?)""",(path,folder,group,dumps({}),dumps(hint),"FLAC",now()))
        result=self.org.preview()
        self.assertEqual(result["page_counts"],{"ready":0,"skipped":2,"unchanged":0})
        self.assertEqual({row["album_title"] for row in result["items"]},{"Fixture 1","Fixture 2"})
        for row in result["items"]:
            self.assertTrue(row["recording_only"])
            self.assertEqual(row["indexed_files"],1)
            self.assertEqual(row["file_changes"],0)
            self.assertEqual(row["state"],"skipped")
            self.assertEqual(row["error"],"release_not_confirmed")
        history=self.org.history()
        self.assertEqual({r["album_title"] for r in history["items"]},{"Fixture 1","Fixture 2"})
        self.assertEqual(self.db.one("SELECT count(*) n FROM audit_events WHERE category='organizer'")["n"],0)
