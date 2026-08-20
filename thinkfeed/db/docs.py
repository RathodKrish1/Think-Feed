# db/docs.py
import re
import time
from .connection import get_db

def get_docs_by_categories(cat_list, page=1, per_page=20):
    db   = get_db()
    skip = (page - 1) * per_page

    if not cat_list:
        return []
    
    escaped = [re.escape(c) for c in cat_list]
    query = {
        "domain": {
            "$regex": "|".join(escaped),
            "$options": "i"
        }
    }

    return list(
        db.documents.find(query)
        .sort([("year", -1), ("_id", -1)])
        .skip(skip)
        .limit(per_page)
    )

def get_docs_by_interests(profile, page=1, per_page=20):
    interests = []
    interests.extend(profile.get("tech_domains", []))
    interests.extend(profile.get("languages", []))
    interests.extend(profile.get("frameworks", []))
    
    interests = list(set(interests))
    return get_docs_by_categories(interests, page, per_page)

def get_doc_by_id(doc_id):
    return get_db().documents.find_one({"doc_id": doc_id})

def get_docs_by_ids(doc_ids):
    return list(get_db().documents.find(
        {"doc_id": {"$in": doc_ids}}
    ))

def increment_doc_view(doc_id):
    get_db().documents.update_one(
        {"doc_id": doc_id},
        {"$inc": {"view_count": 1}}
    )

def get_collaborative_doc_ids(user_id, seen_ids=None, limit=200):
    db       = get_db()
    seen_ids = seen_ids or set()

    my_docs = list(db.documents.find(
        {"$or": [
            {"liked_by": user_id},
            {"saved_by": user_id},
        ]},
        {"doc_id": 1, "liked_by": 1, "saved_by": 1, "_id": 0}
    ))

    if not my_docs:
        return set()

    similar_users = set()
    for doc in my_docs:
        for uid in doc.get("liked_by", []):
            if uid != user_id:
                similar_users.add(uid)
        for uid in doc.get("saved_by", []):
            if uid != user_id:
                similar_users.add(uid)

    if not similar_users:
        return set()

    similar_users = list(similar_users)[:50]

    collab_docs = list(db.documents.find(
        {"$or": [
            {"liked_by": {"$in": similar_users}},
            {"saved_by": {"$in": similar_users}},
        ]},
        {"doc_id": 1, "_id": 0}
    ).limit(limit))

    collab_ids = {p["doc_id"] for p in collab_docs if "doc_id" in p} - seen_ids
    return collab_ids

_domains_cache = None
_domains_time  = 0
_DOMAINS_TTL   = 3600

def get_all_doc_domains():
    global _domains_cache, _domains_time
    now = time.time()
    if _domains_cache is None or (now - _domains_time) > _DOMAINS_TTL:
        try:
            _domains_cache = get_db().documents.distinct("tag")
        except:
            _domains_cache = []
        _domains_time  = now
    return _domains_cache

def search_docs(query_text,domain=None, page=1, per_page=20):
    db   = get_db()
    skip = (page - 1) * per_page
    query = {}
    if query_text:
        query["$text"] = {"$search": query_text}
    if domain:
        query["tag"] = domain

    try:
        if query_text:
            return list(
                db.documents.find(query)
                .sort([("score", {"$meta": "textScore"})])
                .skip(skip)
                .limit(per_page)
            )
        else:
            return list(
                db.documents.find(query)
                .skip(skip)
                .limit(per_page)
            )
    except Exception:
        # Fallback if no index
        fallback_query = {}
        if query_text:
            fallback_query["title"] = {"$regex": re.escape(query_text), "$options": "i"}
        if domain:
            fallback_query["tag"] = domain
            
        return list(
            db.documents.find(fallback_query)
            .skip(skip)
            .limit(per_page)
        )
