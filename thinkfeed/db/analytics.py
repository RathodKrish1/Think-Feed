# db/analytics.py
from .connection import get_db
from datetime import datetime, timedelta


# ──────────────────────────────────────────────────────────
# GLOBAL ANALYTICS  (all-time or rolling N-day window)
# ──────────────────────────────────────────────────────────

def get_reading_patterns(user_id, days=7):
    """Rolling N-day per-day interaction counts (includes today)."""
    db = get_db()
    start = datetime.utcnow() - timedelta(days=days)
    return _reading_patterns_in_window(db, user_id, start, datetime.utcnow(), days=days + 1)


def get_state_of_mind(user_id, since=None):
    """
    Category / domain distribution based on meaningful interactions
    (likes and saves only) by this specific user.
    Pass `since` (datetime) to scope to a time window.
    """
    db = get_db()
    match = {
        "user_id": int(user_id),
        "interaction_type": {"$in": ["like", "save"]},  # only meaningful interactions
    }
    if since:
        match["created_at"] = {"$gte": since}

    interactions = list(db.interactions.find(match).sort("created_at", -1).limit(200))

    # Deduplicate so each paper/doc only contributes once to its category
    paper_ids = list(set(i["arxiv_id"] for i in interactions if "arxiv_id" in i))
    doc_ids   = list(set(i["doc_id"]   for i in interactions if "doc_id"   in i))

    category_counts = {}

    if paper_ids:
        papers = list(db.papers.find({"arxiv_id": {"$in": paper_ids}}, {"all_categories": 1, "arxiv_id": 1}))
        for p in papers:
            cats = p.get("all_categories", "").split("|")
            for c in cats:
                c = c.strip()
                if c:
                    category_counts[c] = category_counts.get(c, 0) + 1

    if doc_ids:
        docs = list(db.documents.find({"doc_id": {"$in": doc_ids}}, {"domain": 1, "doc_id": 1}))
        for d in docs:
            domain = d.get("domain", "").strip()
            if domain:
                category_counts[domain] = category_counts.get(domain, 0) + 1

    sorted_cats = sorted(category_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    return [{"category": c[0], "count": c[1]} for c in sorted_cats]


def get_top_papers_of_week(user_id):
    """Top-5 papers in the last 7 days by interaction weight."""
    db = get_db()
    start = datetime.utcnow() - timedelta(days=7)
    return _top_papers_in_window(db, user_id, start)


# ──────────────────────────────────────────────────────────
# SESSION-SCOPED ANALYTICS
# ──────────────────────────────────────────────────────────

def get_session_reading_patterns(user_id, session_start, session_end=None):
    """Per-hour interaction counts during the session window."""
    db  = get_db()
    end = session_end or datetime.utcnow()
    return _reading_patterns_in_window(db, user_id, session_start, end, window_hours=True)


def get_session_state_of_mind(user_id, session_start):
    """Category distribution scoped to since session_start."""
    return get_state_of_mind(user_id, since=session_start)


def get_session_top_items(user_id, session_start, session_end=None):
    """Top 5 papers AND top 5 docs interacted with during the session."""
    db  = get_db()
    end = session_end or datetime.utcnow()
    return {
        "papers": _top_papers_in_window(db, user_id, session_start, end),
        "docs":   _top_docs_in_window(db, user_id, session_start, end),
    }


def get_session_summary_stats(user_id, session_start, session_end=None):
    """Simple counts: views, likes, saves, read_full during the session."""
    db  = get_db()
    end = session_end or datetime.utcnow()

    pipeline = [
        {"$match": {
            "user_id":    int(user_id),
            "created_at": {"$gte": session_start, "$lte": end},
        }},
        {"$group": {
            "_id":   "$interaction_type",
            "count": {"$sum": 1},
        }},
    ]
    results = list(db.interactions.aggregate(pipeline))
    counts = {"view": 0, "like": 0, "save": 0, "read_full": 0}
    for r in results:
        key = r["_id"]
        if key in counts:
            counts[key] = r["count"]
    return counts


# ──────────────────────────────────────────────────────────
# PAST-SESSION LIST WITH STATS
# ──────────────────────────────────────────────────────────

def get_past_sessions_with_stats(user_id):
    """
    Returns ended sessions enriched with per-session summary stats.
    Limited to the 20 most recent.
    """
    db = get_db()
    sessions = list(
        db.reading_sessions.find(
            {"user_id": int(user_id), "is_active": False, "end_time": {"$ne": None}}
        ).sort("start_time", -1).limit(20)
    )
    result = []
    for s in sessions:
        stats = get_session_summary_stats(user_id, s["start_time"], s["end_time"])
        duration_mins = max(1, int((s["end_time"] - s["start_time"]).total_seconds() / 60))
        result.append({
            "session":       s,
            "stats":         stats,
            "duration_mins": duration_mins,
            "topics": (
                s.get("tech_domains",    []) +
                s.get("nontech_domains", []) +
                s.get("languages",       []) +
                s.get("frameworks",      [])
            ),
        })
    return result


# ──────────────────────────────────────────────────────────
# INTERNAL HELPERS
# ──────────────────────────────────────────────────────────

def _reading_patterns_in_window(db, user_id, start, end, days=None, window_hours=False):
    """
    Aggregates interactions in [start, end].
    window_hours=True  → group by hour (session view)
    days given         → fill exactly N day slots (global view)
    """
    group_fmt = "%Y-%m-%dT%H:00" if window_hours else "%Y-%m-%d"

    pipeline = [
        {"$match": {
            "user_id":    int(user_id),
            "created_at": {"$gte": start, "$lte": end},
        }},
        {"$group": {
            "_id": {
                "slot": {"$dateToString": {"format": group_fmt, "date": "$created_at"}},
                "type": "$interaction_type",
            },
            "count": {"$sum": 1},
        }},
        {"$sort": {"_id.slot": 1}},
    ]

    results  = list(db.interactions.aggregate(pipeline))
    formatted = {}
    for r in results:
        slot  = r["_id"]["slot"]
        itype = r["_id"]["type"]
        if slot not in formatted:
            formatted[slot] = {"view": 0, "like": 0, "save": 0}
        if itype in formatted[slot]:
            formatted[slot][itype] = r["count"]

    final_data = []
    if window_hours:
        total_hours = max(1, int((end - start).total_seconds() / 3600) + 1)
        for i in range(total_hours):
            slot = (start + timedelta(hours=i)).strftime(group_fmt)
            final_data.append({
                "date":  slot,
                "views": formatted.get(slot, {}).get("view", 0),
                "likes": formatted.get(slot, {}).get("like", 0),
                "saves": formatted.get(slot, {}).get("save", 0),
            })
    else:
        n = days or 7
        for i in range(n):
            slot = (start + timedelta(days=i)).strftime(group_fmt)
            final_data.append({
                "date":  slot,
                "views": formatted.get(slot, {}).get("view", 0),
                "likes": formatted.get(slot, {}).get("like", 0),
                "saves": formatted.get(slot, {}).get("save", 0),
            })

    return final_data


def _top_papers_in_window(db, user_id, start, end=None):
    end = end or datetime.utcnow()
    pipeline = [
        {"$match": {
            "user_id":    int(user_id),
            "arxiv_id":   {"$exists": True},
            "created_at": {"$gte": start, "$lte": end},
        }},
        {"$group": {"_id": "$arxiv_id", "score": {"$sum": "$weight"}}},
        {"$sort":  {"score": -1}},
        {"$limit": 5},
    ]
    top = list(db.interactions.aggregate(pipeline))
    ids = [t["_id"] for t in top]
    if not ids:
        return []
    papers    = list(db.papers.find({"arxiv_id": {"$in": ids}}))
    order_map = {aid: i for i, aid in enumerate(ids)}
    return sorted(papers, key=lambda p: order_map.get(p["arxiv_id"], 999))


def _top_docs_in_window(db, user_id, start, end=None):
    end = end or datetime.utcnow()
    pipeline = [
        {"$match": {
            "user_id":    int(user_id),
            "doc_id":     {"$exists": True},
            "created_at": {"$gte": start, "$lte": end},
        }},
        {"$group": {"_id": "$doc_id", "score": {"$sum": "$weight"}}},
        {"$sort":  {"score": -1}},
        {"$limit": 5},
    ]
    top = list(db.interactions.aggregate(pipeline))
    ids = [t["_id"] for t in top]
    if not ids:
        return []
    docs      = list(db.documents.find({"doc_id": {"$in": ids}}))
    order_map = {did: i for i, did in enumerate(ids)}
    return sorted(docs, key=lambda d: order_map.get(d.get("doc_id", ""), 999))
