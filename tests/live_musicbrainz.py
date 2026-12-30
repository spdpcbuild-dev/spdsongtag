"""One real catalog lookup, metadata only, no music downloads."""
import tempfile
from pathlib import Path
from spdsongtag.db import DB,dumps
from spdsongtag.config import Config
from spdsongtag.providers import Providers
from spdsongtag.matching import evaluate,candidate_changes,flatten
with tempfile.TemporaryDirectory() as d:
    p=Path(d);cfg=Config(p/"music",p/"data")
    db=DB(cfg.data/"db");provider=Providers(db,cfg)
    try:
        results=provider.search_releases("Kind of Blue","Miles Davis")
        assert results.get("releases"),"release search returned nothing"
        item=results["releases"][0]
        release=provider.release(item["id"]);tracks=flatten(release)
        assert tracks,"missing release tracklist"
        t=tracks[0]
        recordings=provider.search_recordings(t["title"],t["artist"])
        assert recordings.get("recordings"),"recording search returned nothing"
        file={"id":1,"tags":dumps({"artist":t["artist"],"title":t["title"]}),"hint":dumps({"artist":t["artist"],"title":t["title"],"track":str(t["track"]),"disc":str(t["disc"])}),"length":t["length"]}
        candidate=evaluate({"title":release["title"],"artist":"Miles Davis"},[file],release)
        assert candidate and candidate_changes(candidate,candidate["mapping"][0])["release_id"]==release["id"]
        print("MusicBrainz live catalog verification passed")
    finally:provider.close()
