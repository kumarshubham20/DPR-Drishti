"""Dashboard statistics, the observation register across projects, activity / audit log,
notifications and global search. All results are limited to the projects the user may see."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from core.config import REVIEW_STATUSES
from core.db import db, one, rows
from core.security import accessible_project_ids, current_user
from services.analysis import merged_result

router = APIRouter(prefix="/api")
CONFIRMED = ("Accepted", "Modified", "Resolved")
NOTIFY = ("Analysis completed", "Analysis failed", "Observation reviewed", "Documents uploaded", "Project created",
          "Project updated", "Reference added", "Reference version added")
SEVERITIES = ("Critical", "Major", "Minor", "Advisory")


def _scope(ids, col="p.id"):
    """SQL fragment limiting rows to accessible projects (None = everything)."""
    if ids is None:
        return "", []
    return f" AND {col} IN ({','.join('?' * len(ids)) or 'NULL'})", list(ids)


def latest_runs(con, ids, project_id: int | None = None) -> list[dict]:
    """The latest completed analysis of each (non-archived) accessible project."""
    sc, args = _scope(ids)
    sql = f"""SELECT r.*, p.name AS project_name, p.code AS project_code FROM runs r JOIN projects p ON p.id = r.project_id
              WHERE r.status = 'done' AND p.archived = 0 {sc}
              AND r.created_at = (SELECT MAX(created_at) FROM runs r2 WHERE r2.project_id = r.project_id AND r2.status = 'done')"""
    if project_id:
        sql += " AND p.id = ?"
        args.append(project_id)
    return rows(con.execute(sql + " ORDER BY r.created_at DESC", args))


def register(con, ids, project_id=None) -> list[dict]:
    out = []
    for r in latest_runs(con, ids, project_id):
        res = merged_result(con, r["id"])
        if not res:
            continue
        for o in res["observations"]:
            ev = (o.get("evidence") or [{}])[0]
            out.append({"id": o["id"], "run_id": r["id"], "project_id": r["project_id"], "project_code": r["project_code"],
                        "project_name": r["project_name"], "title": o["title"], "severity": o["severity"], "area": o["area"],
                        "check": o["check"], "status": o.get("status") or "Pending officer review", "confidence": o["confidence"],
                        "document": ev.get("doc", ""), "page": ev.get("page"), "documents": sorted({e["doc"] for e in o.get("evidence", [])}),
                        "officer_note": o.get("officer_note", ""), "created": r["created_at"],
                        "reviewed_by": (o.get("history") or [{}])[-1].get("by", "") if o.get("history") else ""})
    return out


@router.get("/dashboard")
def dashboard(user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        sc, args = _scope(ids)
        projects = rows(con.execute(f"SELECT status, archived FROM projects p WHERE 1=1 {sc}", args))
        docs = con.execute(f"""SELECT COUNT(*), COALESCE(SUM(d.size),0) FROM documents d JOIN projects p ON p.id = d.project_id
                               WHERE d.state = 'active' {sc}""", args).fetchone()
        runs = con.execute(f"""SELECT COUNT(*), SUM(r.status='running') FROM runs r JOIN projects p ON p.id = r.project_id WHERE 1=1 {sc}""",
                           args).fetchone()
        reg = register(con, ids)
        sev = {s: sum(1 for o in reg if o["severity"] == s and o["status"] != "Rejected") for s in SEVERITIES}
        status = {s: sum(1 for o in reg if o["status"] == s) for s in REVIEW_STATUSES}
        recent = rows(con.execute(f"""SELECT p.id, p.code, p.name, p.nh_number, p.state, p.status, p.updated_at, p.is_sample,
                   (SELECT COUNT(*) FROM documents d WHERE d.project_id = p.id AND d.state = 'active') AS documents,
                   (SELECT r.id FROM runs r WHERE r.project_id = p.id ORDER BY r.created_at DESC LIMIT 1) AS last_run,
                   (SELECT r.status FROM runs r WHERE r.project_id = p.id ORDER BY r.created_at DESC LIMIT 1) AS last_run_status,
                   (SELECT r.total FROM runs r WHERE r.project_id = p.id AND r.status='done' ORDER BY r.created_at DESC LIMIT 1) AS observations,
                   (SELECT r.critical FROM runs r WHERE r.project_id = p.id AND r.status='done' ORDER BY r.created_at DESC LIMIT 1) AS critical
                   FROM projects p WHERE p.archived = 0 {sc} ORDER BY p.updated_at DESC LIMIT 6""", args))
        activity = _activity(con, user, ids, limit=12)
    by_area = {}
    for o in reg:
        if o["status"] != "Rejected":
            by_area[o["area"]] = by_area.get(o["area"], 0) + 1
    return {
        "projects": {"total": sum(1 for p in projects if not p["archived"]), "archived": sum(1 for p in projects if p["archived"]),
                     "by_status": {s: sum(1 for p in projects if p["status"] == s and not p["archived"]) for s in
                                   ("Draft", "Active", "Under Review", "Completed", "On Hold")}},
        "documents": {"total": docs[0], "bytes": docs[1]},
        "analyses": {"total": runs[0] or 0, "running": runs[1] or 0},
        "observations": {"total": sum(sev.values()), "by_severity": sev, "by_status": status, "by_area": by_area,
                         "pending": status["Pending officer review"], "confirmed": sum(status[s] for s in CONFIRMED),
                         "rejected": status["Rejected"]},
        "recent_projects": recent, "activity": activity,
    }


@router.get("/observations")
def observations(project_id: int | None = None, severity: str = "", status: str = "", area: str = "", document: str = "",
                 origin: str = "", q: str = "", user: dict = Depends(current_user)):
    """Observation register: findings of the latest analysis of every accessible project, filterable.
    origin=ai → machine findings not yet confirmed; origin=confirmed → confirmed by an officer; origin=open → all but rejected."""
    with db() as con:
        ids = accessible_project_ids(con, user)
        if project_id and ids is not None and project_id not in ids:
            raise HTTPException(403, "You are not assigned to this project")
        reg = register(con, ids, project_id)
    facets = {"areas": sorted({o["area"] for o in reg}), "documents": sorted({d for o in reg for d in o["documents"]}),
              "projects": sorted({(o["project_id"], o["project_code"], o["project_name"]) for o in reg})}
    if severity:
        reg = [o for o in reg if o["severity"] == severity]
    if status:
        reg = [o for o in reg if o["status"] == status]
    if area:
        reg = [o for o in reg if o["area"] == area]
    if document:
        reg = [o for o in reg if document in o["documents"]]
    if origin == "ai":
        reg = [o for o in reg if o["status"] not in CONFIRMED and o["status"] != "Rejected"]
    elif origin == "open":                       # everything except findings an officer rejected (what the dashboard counts)
        reg = [o for o in reg if o["status"] != "Rejected"]
    elif origin == "confirmed":
        reg = [o for o in reg if o["status"] in CONFIRMED]
    if q.strip():
        ql = q.strip().lower()
        reg = [o for o in reg if ql in o["title"].lower() or ql in o["id"].lower() or ql in o["check"].lower()]
    order = {s: i for i, s in enumerate(SEVERITIES)}
    reg.sort(key=lambda o: (order.get(o["severity"], 9), o["project_code"], o["id"]))
    return {"items": reg, "facets": {"areas": facets["areas"], "documents": facets["documents"],
                                     "projects": [{"id": p[0], "code": p[1], "name": p[2]} for p in facets["projects"]]}}


def _activity(con, user, ids, project_id=None, limit=50, before: int | None = None, action: str = "", user_id: int | None = None):
    sql = """SELECT a.*, u.full_name AS by_name, p.code AS project_code, p.name AS project_name FROM activity a
             LEFT JOIN users u ON u.id = a.user_id LEFT JOIN projects p ON p.id = a.project_id WHERE 1=1"""
    args: list = []
    if ids is not None:      # non-admins: their accessible projects, plus library news and their own actions
        sql += f" AND (a.project_id IN ({','.join('?' * len(ids)) or 'NULL'}) OR a.entity = 'reference' OR a.user_id = ?)"
        args += list(ids) + [user["id"]]
    if project_id:
        sql += " AND a.project_id = ?"
        args.append(project_id)
    if before:
        sql += " AND a.id < ?"
        args.append(before)
    if action:
        sql += " AND a.action = ?"
        args.append(action)
    if user_id:
        sql += " AND a.user_id = ?"
        args.append(user_id)
    return rows(con.execute(sql + " ORDER BY a.id DESC LIMIT ?", args + [max(1, min(limit, 200))]))


@router.get("/activity")
def activity(project_id: int | None = None, limit: int = 50, before: int | None = None, action: str = "", user_id: int | None = None,
             user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        if project_id and ids is not None and project_id not in ids:
            raise HTTPException(403, "You are not assigned to this project")
        if user_id and user["role"] != "admin" and user_id != user["id"]:
            raise HTTPException(403, "Only administrators can filter the audit log by user")
        items = _activity(con, user, ids, project_id, limit, before, action, user_id)
        actions = [r[0] for r in con.execute("SELECT DISTINCT action FROM activity ORDER BY action").fetchall()]
    return {"items": items, "actions": actions}


@router.get("/notifications")
def notifications(user: dict = Depends(current_user)):
    with db() as con:
        ids = accessible_project_ids(con, user)
        sql = f"""SELECT a.*, u.full_name AS by_name, p.code AS project_code FROM activity a LEFT JOIN users u ON u.id = a.user_id
                  LEFT JOIN projects p ON p.id = a.project_id
                  WHERE a.action IN ({','.join('?' * len(NOTIFY))})
                  AND (a.user_id IS NULL OR a.user_id != ? OR a.action IN ('Analysis completed','Analysis failed'))"""
        args: list = list(NOTIFY) + [user["id"]]
        if ids is not None:
            sql += f" AND (a.project_id IN ({','.join('?' * len(ids)) or 'NULL'}) OR a.entity = 'reference')"
            args += list(ids)
        items = rows(con.execute(sql + " ORDER BY a.id DESC LIMIT 30", args))
        seen = one(con.execute("SELECT notif_seen FROM users WHERE id = ?", (user["id"],)))["notif_seen"]
    for i in items:
        i["unread"] = i["id"] > seen
    return {"items": items, "unread": sum(1 for i in items if i["unread"])}


@router.post("/notifications/seen")
def notifications_seen(user: dict = Depends(current_user)):
    with db() as con:
        top = con.execute("SELECT COALESCE(MAX(id), 0) FROM activity").fetchone()[0]
        con.execute("UPDATE users SET notif_seen = ? WHERE id = ?", (top, user["id"]))
    return {"ok": True}


@router.get("/search")
def global_search(q: str, user: dict = Depends(current_user)):
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(400, "Type at least 2 characters")
    like = f"%{q[:80]}%"
    with db() as con:
        ids = accessible_project_ids(con, user)
        sc, args = _scope(ids)
        projects = rows(con.execute(f"""SELECT id, code, name, nh_number, state, status FROM projects p
                                        WHERE (code LIKE ? OR name LIKE ? OR nh_number LIKE ? OR state LIKE ?) {sc} LIMIT 8""",
                                    [like] * 4 + args))
        documents = rows(con.execute(f"""SELECT d.id, d.name, d.category, d.project_id, p.code AS project_code FROM documents d
                                         JOIN projects p ON p.id = d.project_id WHERE d.state = 'active' AND d.name LIKE ? {sc} LIMIT 8""",
                                     [like] + args))
        refs = rows(con.execute("SELECT id, ref_no, title, version, status FROM refs WHERE ref_no LIKE ? OR title LIKE ? LIMIT 6", [like] * 2))
        ql = q.lower()
        obs = [o for o in register(con, ids) if ql in o["title"].lower() or ql == o["id"].lower()][:10]
    return {"query": q, "projects": projects, "documents": documents, "references": refs, "observations": obs}
