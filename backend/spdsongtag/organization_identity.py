"""Rebase applied rename journals only after a proven SPDsongtag tag replacement.

Never modify pending previews, adopt externally altered content, or weaken any
filesystem check. A replacement's exact old/new identities are recorded durably
before the atomic rename; readback and this update share the tag commit.
"""
from .db import dumps, loads, now
from .filesystem import stored_identity


def initialize_rebase(c):
    c.execute("""CREATE TABLE IF NOT EXISTS organization_tag_rebases(
        operation_id TEXT NOT NULL REFERENCES journal(id), direction TEXT NOT NULL,
        before_identity TEXT NOT NULL, after_identity TEXT NOT NULL,
        PRIMARY KEY(operation_id,direction))""")


def journal_rebase(c, operation_id, direction, before, after):
    c.execute("""INSERT INTO organization_tag_rebases VALUES(?,?,?,?)
                 ON CONFLICT(operation_id,direction) DO UPDATE SET
                 before_identity=excluded.before_identity,after_identity=excluded.after_identity""",
              (operation_id, direction, dumps(list(before)), dumps(list(after))))


def refresh_applied_organization_plans(c, operation_id, direction, previous, current):
    if not previous or not current or previous["id"] != current["id"] or previous["path"] != current["path"] or previous["group_key"] != current["group_key"]:
        return
    if previous["missing"] or previous["error"] or current["missing"] or current["error"]:
        return
    proof = c.execute("SELECT * FROM organization_tag_rebases WHERE operation_id=? AND direction=?",
                      (operation_id,direction)).fetchone()
    journal = c.execute("SELECT * FROM journal WHERE id=?", (operation_id,)).fetchone()
    if not proof or not journal:
        # Legacy interrupted operations can still recover their own tag journal,
        # but no rename plan may be rebased from hash-only evidence.
        return
    old_hash,new_hash = ((journal["before_hash"],journal["after_hash"]) if direction == "apply"
                        else (journal["after_hash"],journal["before_hash"]))
    old_identity=list(stored_identity(dict(previous)))
    new_identity=list(stored_identity(dict(current)))
    if (previous["digest"] != old_hash or current["digest"] != new_hash
            or old_identity != loads(proof["before_identity"]) or new_identity != loads(proof["after_identity"])):
        return
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='organization_plans'").fetchone():
        return
    old_tags, new_tags = loads(previous["tags"],{}), loads(current["tags"],{})
    old_entry=["file",*old_identity,old_hash]
    new_entry=["file",*new_identity,new_hash]
    rows=c.execute("""SELECT p.id,p.document FROM organization_plans p JOIN albums a ON a.id=p.album_id
                      WHERE p.state='applied' AND a.group_key=? ORDER BY p.created DESC""",
                   (previous["group_key"],)).fetchall()
    # A prior plan may be an earlier link in a chain of verified renames; use
    # stable file id AND exact file identity/hash/tags, not a string path alone.
    # Require at least one plan's after-path to be the actual current location.
    matches=[]
    for row in rows:
        doc=loads(row["document"],{})
        file=next((x for x in doc.get("files",[]) if x.get("file_id")==previous["id"]),None)
        if not file or file.get("identity")!=old_identity or file.get("digest")!=old_hash or file.get("tags")!=old_tags:
            continue
        if doc.get("before_inventory",{}).get(file["before"])!=old_entry or doc.get("after_inventory",{}).get(file["after"])!=old_entry:
            continue
        matches.append((row["id"],doc,file))
    if not any(file["after"]==previous["path"] for _,_,file in matches):
        return
    for plan_id,doc,file in matches:
        file.update(identity=new_identity,digest=new_hash,tags=new_tags)
        doc["before_inventory"][file["before"]]=new_entry
        doc["after_inventory"][file["after"]]=new_entry
        for step in doc["steps"]:
            if step["expected"]==old_entry:
                step["expected"]=new_entry
        c.execute("UPDATE organization_plans SET document=?,updated=? WHERE id=? AND state='applied'",
                  (dumps(doc),now(),plan_id))
