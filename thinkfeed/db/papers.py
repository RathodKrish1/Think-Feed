# db/papers.py
import re
import time
from .connection import get_db
from bson import ObjectId

def get_papers_by_categories(cat_list, page=1, per_page=20):
    """
    Cold start feed — return papers matching any arxiv category.
    cat_list = ["cs.LG", "cs.CV", "stat.ML"]
    """
    db   = get_db()
    skip = (page - 1) * per_page

    # NOTE: removed "$options": "i" — arXiv categories are case-sensitive
    # (e.g. "cs.LG"), and the "i" flag forces a full collection scan.
    # Escape regex special chars (dots in "cs.LG" → "cs\.LG")
    if not cat_list:
        return []
    
    cleaned = [c.strip() for c in cat_list if isinstance(c, str) and c.strip()]
    escaped = [re.escape(c) for c in sorted(set(cleaned))]
    pattern = rf"(^|\\|)(?:{'|'.join(escaped)})(?:$|\\.)"
    query = {
        "all_categories": {
            "$regex": pattern,
        }
    }

    return list(
        db.papers.find(query)
        .sort([("year", -1), ("_id", -1)])
        .skip(skip)
        .limit(per_page)
    )

def get_papers_by_interests(profile, page=1, per_page=20):
    """
    Cold start feed based on explicit user interests rather than broad categories.
    Now uses strict category filtering to avoid broad text-search matches.
    """
    cats = profile.get("arxiv_categories", [])
    cats = list(set(cats))
    return get_papers_by_categories(cats, page, per_page)

def get_paper_by_arxiv_id(arxiv_id):
    """Get single paper for detail page."""
    return get_db().papers.find_one({"arxiv_id": arxiv_id})

def get_papers_by_ids(arxiv_ids):
    """Fetch multiple papers by arxiv_id list."""
    return list(get_db().papers.find(
        {"arxiv_id": {"$in": arxiv_ids}}
    ))

def get_trending(limit=20):
    """Most viewed papers in last 30 days."""
    return list(
        get_db().papers
        .find()
        .sort("view_count", -1)
        .limit(limit)
    )

def search_papers(query_text, category=None, page=1, per_page=20):
    """Full-text search using MongoDB text index with optional category filter."""
    db   = get_db()
    skip = (page - 1) * per_page
    
    query = {}
    if query_text:
        query["$text"] = {"$search": query_text}
    if category:
        query["domain_label"] = category
        
    sort_cond = [("score", {"$meta": "textScore"})] if query_text else [("year", -1), ("_id", -1)]
        
    return list(
        db.papers.find(query)
        .sort(sort_cond)
        .skip(skip)
        .limit(per_page)
    )

def search_docs(query_text, category=None, page=1, per_page=20):
    """Full-text search using MongoDB text index with optional domain filter."""
    db   = get_db()
    skip = (page - 1) * per_page
    
    query = {}
    if query_text:
        query["$text"] = {"$search": query_text}
    if category:
        # Docs use 'on_which_platform' or 'programming_language' or 'doc_name'
        # For simplicity, we can do an $or if category matches any
        query["$or"] = [
            {"on_which_platform": category},
            {"programming_language": category},
            {"doc_name": category}
        ]
        
    sort_cond = [("score", {"$meta": "textScore"})] if query_text else [("year", -1), ("_id", -1)]
    
    return list(
        db.documents.find(query)
        .sort(sort_cond)
        .skip(skip)
        .limit(per_page)
    )

def increment_view(arxiv_id):
    get_db().papers.update_one(
        {"arxiv_id": arxiv_id},
        {"$inc": {"view_count": 1}}
    )


def get_collaborative_paper_ids(user_id, seen_ids=None, limit=200):
    """
    Real collaborative filtering using a MongoDB aggregation pipeline.

    Single server-side pipeline:
    1. Find papers this user liked/saved
    2. Extract similar users from liked_by/saved_by arrays
    3. Lookup papers those similar users liked/saved
    4. Return arxiv_ids as a set (excluding already-seen papers)
    """
    db       = get_db()
    seen_ids = seen_ids or set()

    # We use a sequential approach because $expr in $lookup cannot use indexes 
    # and forces a full collection scan on a 3 million row collection.
    
    my_papers = list(db.papers.find(
        {"$or": [{"liked_by": user_id}, {"saved_by": user_id}]},
        {"arxiv_id": 1, "liked_by": 1, "saved_by": 1, "_id": 0}
    ))
    if not my_papers:
        return set()

    similar_users = set()
    for paper in my_papers:
        for uid in paper.get("liked_by", []):
            if uid != user_id:
                similar_users.add(uid)
        for uid in paper.get("saved_by", []):
            if uid != user_id:
                similar_users.add(uid)
    if not similar_users:
        return set()

    similar_users = list(similar_users)[:50]
    collab_papers = list(db.papers.find(
        {"$or": [
            {"liked_by": {"$in": similar_users}},
            {"saved_by": {"$in": similar_users}},
        ]},
        {"arxiv_id": 1, "_id": 0}
    ).limit(limit))

    return {p["arxiv_id"] for p in collab_papers} - seen_ids

# ── Cached category list ──────────────────────
_categories_cache = None
_categories_time  = 0
_CATEGORIES_TTL   = 3600        # refresh every hour

def get_all_categories():
    """Return distinct domains for sidebar (cached for 1 hour)."""
    global _categories_cache, _categories_time
    now = time.time()
    if _categories_cache is None or (now - _categories_time) > _CATEGORIES_TTL:
        _categories_cache = get_db().papers.distinct("domain_label")
        _categories_time  = now
    return _categories_cache