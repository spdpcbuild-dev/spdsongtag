"""Read-only, user-facing labels for job targets (never change durable target IDs)."""

def describe_target(db, kind, target):
    """Resolve stable IDs to indexed album names and relative paths.

    Nullable values retain the caller's raw target fallback for old or deleted rows.
    No filesystem access and no private absolute host paths are needed.
    """
    if target is None:
        return {"path": None, "album": None}
    target = str(target)
    if kind == "scan":
        return {"path": target.removeprefix("!directory:") or ".", "album": None}
    if kind in ("match", "auto_cover", "auto_organize"):
        row = db.one("SELECT folder AS path,title AS album FROM albums WHERE id=?", (target,))
    elif kind == "apply":
        row = db.one("""SELECT f.path,a.title AS album FROM proposals p
            JOIN files f ON f.id=p.file_id JOIN albums a ON a.id=p.album_id
            WHERE p.id=?""", (target,))
    elif kind == "undo":
        row = db.one("""SELECT COALESCE(f.path,j.path) AS path,a.title AS album FROM journal j
            LEFT JOIN files f ON f.id=j.file_id LEFT JOIN albums a ON a.group_key=f.group_key
            WHERE j.id=?""", (target,))
    elif kind in ("organize", "organize_undo"):
        # A failed rename or Undo may leave the album at either location; show current indexed
        # folder first rather than a guessed path. The stable plan ID remains in the API.
        row = db.one("""SELECT a.folder AS path,a.title AS album FROM organization_plans o
            JOIN albums a ON a.id=o.album_id WHERE o.id=?""", (target,))
    else:
        row = None
    return row or {"path": None, "album": None}
