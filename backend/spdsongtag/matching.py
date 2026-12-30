"""Release-aware matching. A recording alone does not establish a release."""
import unicodedata
import re
from difflib import SequenceMatcher
from .db import loads
from .providers import is_id
from .tags import number

def norm(s):
    return " ".join(re.sub(r"[^\w]+"," ",unicodedata.normalize("NFKC",str(s or "")).casefold()).split())

def sim(a,b):
    if not norm(a) or not norm(b):return 0.0
    return SequenceMatcher(None,norm(a),norm(b),autojunk=False).ratio()

def credits(credit):
    if not isinstance(credit,list):return ""
    return "".join(str(x.get("name") or x.get("artist",{}).get("name",""))+str(x.get("joinphrase","")) for x in credit if isinstance(x,dict))

def credit_id(credit):
    if not isinstance(credit,list):return ""
    return "; ".join(x["artist"]["id"] for x in credit if is_id(x.get("artist",{}).get("id")))

def credit_fields(credit):
    """Only explicit structured MusicBrainz featuring credits identify guests."""
    if not isinstance(credit,list) or not credit:return {}
    items=[x for x in credit if isinstance(x,dict)]
    names=[str(x.get("name") or (x.get("artist") or {}).get("name") or "") for x in items]
    joins=[str(x.get("joinphrase") or "") for x in items]
    fields={"artist_credits":[{"name":n,"joinphrase":j,"id":(x.get("artist") or {}).get("id","")} for n,j,x in zip(names,joins,items)]}
    if not all(names):return fields
    feat=[i for i,j in enumerate(joins[:-1]) if re.search(r"\bfeat(?:uring)?\.?\b",j,re.I)]
    if not feat:
        if len(names)==1:fields["mainartist"]=names[0]
        return fields
    if len(feat)!=1:return fields
    i=feat[0]
    fields["mainartist"]="".join(names[k]+(joins[k] if k<i else "") for k in range(i+1))
    fields["guest"]="".join(names[k]+(joins[k] if k<len(names)-1 else "") for k in range(i+1,len(names)))
    return fields

def flatten(release):
    tracks=[]
    media=release.get("media") or []
    for i,medium in enumerate(media,1):
        pp=medium.get("position") or i
        for j,t in enumerate(medium.get("tracks") or [],1):
            rec=t.get("recording") or {}
            ac=t.get("artist-credit") or rec.get("artist-credit")
            tracks.append(dict(title=t.get("title") or rec.get("title",""),artist=credits(ac),
                               artist_id=credit_id(ac), **credit_fields(ac),
                               track=number(t.get("position")) or j,disc=number(pp) or i,
                               length=(t.get("length") or rec.get("length") or 0)/1000,
                               tracktotal=len(medium.get("tracks") or []),disctotal=len(media),track_id=t.get("id",""),recording_id=rec.get("id","")))
    return tracks

def _named_similarity(value,title):
    # The trailing explicit feature text is a title presentation convention.
    # This never derives a guest artist from the filename.
    return max(sim(value,title),sim(re.sub(r"\s*[\[(]\s*feat(?:uring)?\.?\s+.*[\])]\s*$","",str(value or ""),flags=re.I),title))

def _title_evidence(file,t):
    tags=loads(file["tags"],{})
    h=loads(file["hint"],{})
    name=h.get("filename_title") or h.get("title")
    named=_named_similarity(name,t["title"])
    tagged=_named_similarity(tags.get("title"),t["title"])
    # Generic filename/title is not evidence; strong metadata can rescue it.
    if re.fullmatch(r"(?:file|track|audio|untitled|song)?[ _.-]*\d+[ _.-]*",str(name or ""),re.I):named=0
    return max(named,tagged*.97),named,tagged

def _artist_evidence(file,t):
    tags=loads(file["tags"],{})
    h=loads(file["hint"],{})
    values=[h.get("filename_artist"),h.get("folder_artist"),h.get("artist"),tags.get("artist")]
    return max((max(sim(v,t["artist"]),sim(v,t.get("mainartist"))) for v in values),default=0)

def pair_evidence(file,t):
    tags=loads(file["tags"],{})
    hint=loads(file["hint"],{})
    title,named,tagged=_title_evidence(file,t)
    artist=_artist_evidence(file,t)
    delta=abs((file.get("length") or 0)-t["length"]) if t["length"] and file.get("length") else None
    duration=0 if delta is None else max(0,1-max(0,delta-2)/18)
    n=number(hint.get("track"));d=number(hint.get("disc"))
    track=1 if n and n==t["track"] else .45 if not n else 0
    disc=1 if d==t["disc"] else 0
    explicit=tags.get("recording_id")
    fingerprint=file.get("fingerprint_ids",[])
    identified=(explicit and explicit==t["recording_id"]) or t["recording_id"] in fingerprint
    conflict=bool((explicit and is_id(explicit) and explicit!=t["recording_id"]) or (fingerprint and t["recording_id"] not in fingerprint))
    number_conflict=bool(number(hint.get("filename_track")) and track==0 or number(hint.get("filename_disc")) and disc==0)
    if identified:title=max(title,.98);artist=max(artist,.9)
    quality=0 if conflict else .49*title+.12*artist+.21*duration+.13*track+.05*disc
    coherent=bool(not (conflict or number_conflict) and title>=.8 and artist>=.7 and
                  ((delta is not None and delta<=5) or identified))
    return dict(quality=quality,coherent=coherent,title=round(title,3),filename=round(named,3),tag=round(tagged,3),
                artist=round(artist,3),length_delta=round(delta,3) if delta is not None else None,
                recording_identity=bool(identified),conflict=conflict,number_conflict=number_conflict)

def pair(file,t):
    return pair_evidence(file,t)["quality"]

def assign(files,tracks):
    # Global one-to-one assignment, deterministic. The Hungarian algorithm maximizes sum
    # of similarities; a missing track is represented by a zero-valued dummy column.
    if not files or not tracks or max(len(files),len(tracks))>350:return [],0
    n=len(files);m=max(n,len(tracks))
    scores=[[pair(f,t) for t in tracks]+[0.0]*(m-len(tracks)) for f in files]
    u=[0.]*(n+1);v=[0.]*(m+1);p=[0]*(m+1);way=[0]*(m+1)
    for i in range(1,n+1):
        p[0]=i;j0=0;minv=[float("inf")]*(m+1);used=[False]*(m+1)
        while True:
            used[j0]=True;i0=p[j0];delta=float("inf");j1=0
            for j in range(1,m+1):
                if used[j]:continue
                cur=1-scores[i0-1][j-1]-u[i0]-v[j]
                if cur<minv[j]:minv[j]=cur;way[j]=j0
                if minv[j]<delta:delta=minv[j];j1=j
            for j in range(m+1):
                if used[j]:u[p[j]]+=delta;v[j]-=delta
                else:minv[j]-=delta
            j0=j1
            if p[j0]==0:break
        while True:
            j1=way[j0];p[j0]=p[j1];j0=j1
            if j0==0:break
    mapping=[]
    for j in range(1,m+1):
        i=p[j]
        if i and j<=len(tracks) and scores[i-1][j-1]>=.68:
            mapping.append({"file_id":files[i-1]["id"],"track":tracks[j-1],"quality":round(scores[i-1][j-1],4),"evidence":pair_evidence(files[i-1],tracks[j-1])})
    return mapping,sum(x["quality"] for x in mapping)/n

def evaluate(album,files,release):
    tracks=flatten(release)
    if not tracks:return None
    mapping,avg=assign(files,tracks)
    if not mapping:return None
    coverage=len(mapping)/len(files)
    complete=min(len(files),len(tracks))/max(len(files),len(tracks))
    al=sim(album["title"],release.get("title",""))
    al=max(al,sim(re.sub(r"\s*[\[(][^\])]*(?:remaster|deluxe|expanded|anniversary|edition)[^\])]*[\])]\s*$","",album["title"],flags=re.I),release.get("title","")))
    ar=sim(album["artist"],credits(release.get("artist-credit")))
    hints=[loads(f["hint"],{}) for f in files]
    tagsets=[loads(f["tags"],{}) for f in files]
    ids={t.get("release_id") for t in tagsets if is_id(t.get("release_id"))}
    exact_id=len(ids)==1 and release.get("id") in ids
    id_conflict=bool(ids and not exact_id)
    dates={str(t.get("date",""))[:4] for t in tagsets if re.match(r"^\d{4}",str(t.get("date","")))}
    date=str(release.get("date",""))
    rg=release.get("release-group") or {}
    originaldate=rg.get("first-release-date","") or ""
    folder_dates={h.get("folder_year") for h in hints if h.get("folder_year")}
    year_conflict=bool(folder_dates and not folder_dates.intersection({date[:4],originaldate[:4]}))
    date_match=bool(len(dates)==1 and date[:4] in dates or folder_dates and date[:4] in folder_dates)
    barcode=str(release.get("barcode") or "")
    codes={str(t["barcode"]) for t in tagsets if t.get("barcode")}
    exact_barcode=bool(barcode and codes=={barcode})
    barcode_conflict=bool(barcode and codes and not exact_barcode)
    catalogs={str(t["catalog"]).casefold().strip() for t in tagsets if t.get("catalog")}
    release_catalogs={str(x["catalog-number"]).casefold().strip() for x in (release.get("label-info") or []) if x.get("catalog-number")}
    exact_catalog=bool(catalogs and catalogs.issubset(release_catalogs))
    catalog_conflict=bool(catalogs and release_catalogs and not exact_catalog)
    strong_edition=exact_id or exact_barcode or exact_catalog
    folder_editions={norm(h.get("folder_edition")) for h in hints if h.get("folder_edition")}
    edition_description=norm(" ".join([release.get("title") or "",release.get("disambiguation") or ""]))
    edition_conflict=bool(folder_editions and not all(e in edition_description or (e.startswith("remaster") and "remaster" in edition_description) for e in folder_editions))
    score=round(100*(.72*avg+.13*complete+.10*al+.05*ar))
    if date_match:score=min(100,score+2)
    if strong_edition:score=min(100,score+4)
    release_conflict=id_conflict or barcode_conflict or catalog_conflict or year_conflict or edition_conflict
    if release_conflict:score=min(score,74)
    coherent=all(x["evidence"]["coherent"] for x in mapping) and (strong_edition or (al>=.75 and (not album["artist"] or ar>=.75)))
    if coverage<1 or complete<1 or not coherent:score=min(score,94)
    # Compilation content is not necessarily a compilation *folder*. A release
    # can still be scored for explicit album groups but rename is independently
    # guarded by its release group type.
    types=[rg.get("primary-type")]+list(rg.get("secondary-types") or [])
    return {"id":release["id"],"title":release.get("title",""),"artist":credits(release.get("artist-credit")),"albumartist_id":credit_id(release.get("artist-credit")),
            "date":date,"originaldate":originaldate,"country":release.get("country",""),"format":", ".join(sorted(set(x.get("format","") for x in release.get("media",[]) if x.get("format")))),
            "release_group_id":rg.get("id",""),"release_group_types":[x for x in types if x],"barcode":barcode,"catalog":"; ".join(str(x.get("catalog-number") or "") for x in (release.get("label-info") or []) if x.get("catalog-number")),
            "genre":(sorted(release.get("genres",[]) or [],key=lambda g:g.get("count",0),reverse=True)[0].get("name","") if release.get("genres") else ""),
            "has_cover":bool((release.get("cover-art-archive") or {}).get("front")),"score":score,"count":len(tracks),"mapped":len(mapping),"coverage":round(coverage,3),"complete":complete==1,"strong_edition":strong_edition,
            "id_conflict":id_conflict,"release_conflict":release_conflict,"recording_only":False,"coherent":coherent,"auto_eligible":False,
            "mapping":mapping,"signature":[(norm(t["title"]),t["disc"],t["track"]) for t in tracks],
            "reasons":{"coverage":len(mapping),"local":len(files),"release_tracks":len(tracks),"average":round(avg*100),"album_similarity":round(al*100),"artist_similarity":round(ar*100),"date_match":date_match,"edition_evidence":strong_edition,
                       "barcode_conflict":barcode_conflict,"catalog_conflict":catalog_conflict,"folder_year_conflict":year_conflict,"edition_conflict":edition_conflict,"coherent":coherent,"algorithm":"folder-recording-v2"}}

def candidate_changes(candidate,mapping):
    t=mapping["track"]
    values={"title":t["title"],"artist":t["artist"],"recording_id":t.get("recording_id"),"artist_id":t.get("artist_id"),
            "mainartist":t.get("mainartist"),"guest":t.get("guest")}
    if not candidate.get("recording_only"):
        values.update({"album":candidate["title"],"albumartist":candidate["artist"],
            "date":candidate["date"],"originaldate":candidate["originaldate"],"genre":candidate.get("genre"),"track":t["track"],"tracktotal":t["tracktotal"],"disc":t["disc"],"disctotal":t["disctotal"],
            "release_id":candidate["id"],"release_group_id":candidate["release_group_id"],"track_id":t["track_id"],
            "albumartist_id":candidate["albumartist_id"],"barcode":candidate.get("barcode"),"catalog":candidate.get("catalog")})
    return {k:str(v) for k,v in values.items() if v not in (None,"",0)}

def evaluate_recording(file,rec):
    if not is_id(rec.get("id")):return None
    ac=rec.get("artist-credit")
    track=dict(title=rec.get("title",""),artist=credits(ac),artist_id=credit_id(ac),
               **credit_fields(ac),recording_id=rec["id"],length=(rec.get("length") or 0)/1000,
               disc=0,track=0)
    if not track["title"] or not track["artist"]:return None
    title,named,tagged=_title_evidence(file,track)
    artist=_artist_evidence(file,track)
    e=pair_evidence(file,track)
    delta=e["length_delta"]
    duration=0 if delta is None else max(0,1-max(0,delta-2)/18)
    # Recording-only does not depend on album, track number, disc or edition;
    # neither exact title nor exact filename alone can authorize a write.
    identified=e["recording_identity"]
    coherent=bool(not e["conflict"] and (title>=.85 and artist>=.8 and delta is not None and delta<=5 or
                                        identified and (title>=.8 or artist>=.8 or duration>=.8)))
    score=round(100*(.5*title+.25*artist+.25*duration))
    if identified:score=max(score,98 if coherent else score)
    if e["conflict"]:score=min(score,50)
    return dict(id=rec["id"],title=track["title"],artist=track["artist"],date="",originaldate="",country="",format="Recording",
                release_group_id="",release_group_types=[],has_cover=False,score=score,count=1,mapped=1,coverage=1,complete=True,
                strong_edition=False,id_conflict=e["conflict"],release_conflict=False,recording_only=True,coherent=coherent,
                auto_eligible=False,mapping=[dict(file_id=file["id"],track=track,quality=score/100,
                evidence={**e,"title":round(title,3),"artist":round(artist,3),"number_conflict":False,"coherent":coherent})],
                signature=[rec["id"]],reasons=dict(recording_only=True,filename=round(named*100),tag=round(tagged*100),
                artist_similarity=round(artist*100),length_delta=delta,recording_identity=identified,coherent=coherent,algorithm="folder-recording-v2"))

def finish(candidates,threshold,min_margin,truncated):
    candidates.sort(key=lambda c:(c["score"],c["strong_edition"],c["mapped"]),reverse=True)
    if not candidates:return [],"no_match"
    top=candidates[0];second=candidates[1] if len(candidates)>1 else None
    margin=top["score"]-(second["score"] if second else 0)
    # A same-tracklist release is ambiguous even if different recording IDs
    # were used by the catalog, unless strong edition-specific evidence exists.
    same=any(c["signature"]==top["signature"] and c["id"]!=top["id"] for c in candidates[1:])
    for c in candidates:
        c["matching_truncated"]=bool(truncated)
        c["reasons"]["truncated"]=bool(truncated)
    top["reasons"].update(margin=margin,minimum_margin=min_margin,threshold=threshold,ambiguous_edition=same and not top["strong_edition"])
    high=(top["score"]>=threshold and top["coverage"]==1 and top["complete"] and top["coherent"] and not top["id_conflict"] and not top["release_conflict"] and
          (not second or margin>=min_margin and margin>0) and (not same or top["strong_edition"]) and
          (not truncated or top["strong_edition"]))
    top["auto_eligible"]=bool(high)
    return candidates,"matched" if high else "review"

def find_recordings(provider,file,acoustid_key):
    h=loads(file["hint"],{});t=loads(file["tags"],{})
    recs={};truncated=False
    def add(rec):
        if is_id(rec.get("id")) and rec["id"] not in recs:recs[rec["id"]]=rec
    explicit=t.get("recording_id")
    if is_id(explicit):
        rec=provider.recording(explicit)
        if rec:add(rec)
    filename=h.get("filename_title") or h.get("title") or ""
    clean_title=re.sub(r"\s*[\[(]\s*feat(?:uring)?\.?\s+.*[\])]\s*$","",filename,flags=re.I)
    searches=[(clean_title,h.get("filename_artist") or h.get("artist")),
              (t.get("title"),t.get("artist"))]
    seen=set()
    for title,artist in searches:
        if not title or (norm(title),norm(artist)) in seen:continue
        seen.add((norm(title),norm(artist)))
        response=provider.search_recordings(title,artist) or {}
        results=response.get("recordings",[])
        # All returned plausible candidates participate in margin comparison.
        if response.get("count",len(results))>len(results):truncated=True
        for rec in results:
            if rec.get("score",100)>=70:add(rec)
    if acoustid_key:
        fps=provider.fingerprint(file["path"],acoustid_key)
        file["fingerprint_ids"]=[x["id"] for x in fps if is_id(x.get("id"))]
        for rec in fps:
            if is_id(rec.get("id")) and rec["id"] not in recs:
                detail=provider.recording(rec["id"])
                if detail:add(detail)
    candidates=[]
    for rec in recs.values():
        candidate=evaluate_recording(file,rec)
        if candidate:candidates.append(candidate)
    return candidates,truncated

def find_candidates(provider,album,files,acoustid_key=None,*,threshold=95,min_margin=10):
    if not files:return [],"no_match"
    if len(files)>350:return [],"large_group"
    hints=[loads(f["hint"],{}) for f in files]
    if any(h.get("recording_only") for h in hints):
        if len(files)!=1:return [],"mixed_group"
        candidates,truncated=find_recordings(provider,files[0],acoustid_key)
        return finish(candidates,threshold,min_margin,truncated)
    ordered=[];seen=set();truncated=False
    def add(id):
        if is_id(id) and id not in seen:
            seen.add(id);ordered.append(id)
    for f in files:add(loads(f["tags"],{}).get("release_id"))
    # Folder-derived artist/album hypotheses take priority. Preserve tag-based
    # query as independent fallback, not an override of the folder evidence.
    queries=[(album["title"],album["artist"])]
    folder_titles=[(h.get("folder_album"),h.get("folder_artist")) for h in hints]
    queries=[x for x in folder_titles if x[0]]+queries
    for h in hints[:2]:
        if h.get("folder_edition") and h.get("folder_album"):
            stripped=re.sub(r"\s*[\[(]?\s*(?:(?:19|20)\d{2}\s+)?"+re.escape(h["folder_edition"])+r"[^\])]*[\])]?\s*$","",h["folder_album"],flags=re.I).strip()
            if stripped:queries.append((stripped,h.get("folder_artist") or album["artist"]))
    query_seen=set()
    for title,artist in queries:
        q=(norm(title),norm(artist))
        if not title or q in query_seen:continue
        query_seen.add(q)
        search=provider.search_releases(title,artist) or {}
        rs=search.get("releases",[])
        for r in rs:
            if r.get("score",100)>=70:add(r.get("id"))
        if search.get("count",len(rs))>len(rs):truncated=True
        if len(query_seen)>=3:break
    if not ordered:
        for f in files[:2]:
            t=loads(f["tags"],{})
            title=t.get("album")
            artist=t.get("albumartist") or t.get("artist")
            if not title or (norm(title),norm(artist)) in query_seen:continue
            query_seen.add((norm(title),norm(artist)))
            search=provider.search_releases(title,artist) or {}
            rs=search.get("releases",[])
            for r in rs:
                if r.get("score",100)>=70:add(r.get("id"))
            if search.get("count",len(rs))>len(rs):truncated=True
    if not ordered:
        h=hints[0]
        search=provider.search_recordings(h.get("title"),h.get("filename_artist") or h.get("artist"))
        for rec in (search or {}).get("recordings",[])[:4]:
            for rel in rec.get("releases",[]):add(rel.get("id"))
            if not rec.get("releases") and is_id(rec.get("id")):
                obj=provider.recording(rec["id"]) or {}
                for rel in obj.get("releases",[]):add(rel.get("id"))
    if not ordered and album["title"]:
        data=provider.search_groups(album["title"],album["artist"])
        for g in (data or {}).get("release-groups",[])[:2]:
            for rel in provider.group_releases(g.get("id")):add(rel.get("id"))
    if acoustid_key and (not ordered or len(ordered)>1):
        for f in files[:2]:
            recs=provider.fingerprint(f["path"],acoustid_key)
            f["fingerprint_ids"]=[x["id"] for x in recs]
            for rec in recs[:2]:
                for rel in rec.get("releases",[]):add(rel.get("id"))
                if not rec.get("releases"):
                    obj=provider.recording(rec["id"]) or {}
                    for rel in obj.get("releases",[]):add(rel.get("id"))
    if len(ordered)>10:truncated=True
    candidates=[]
    for release_id in ordered[:10]:
        release=provider.release(release_id)
        if release:
            result=evaluate(album,files,release)
            if result:candidates.append(result)
    return finish(candidates,threshold,min_margin,truncated)
