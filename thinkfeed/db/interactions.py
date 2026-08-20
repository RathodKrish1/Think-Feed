# db/interactions.py
from .connection import get_db
from datetime import datetime

WEIGHTS = {
    "view"     : 1.0,
    "like"     : 2.0,
    "save"     : 3.0,
    "share"    : 4.0,
    "read_full": 5.0,
    "rate"     : 2.5,
}

def log_interaction(user_id, arxiv_id, interaction_type, value=None):
    db = get_db()

    # Rating logic — keep running aggregates on the paper
    if interaction_type == "rate" and value is not None:
        value = int(value)
        existing = db.interactions.find_one({
            "user_id"         : user_id,
            "arxiv_id"        : arxiv_id,
            "interaction_type": interaction_type,
        })
        
        if existing:
            old_value = existing.get("rating_value", 0)
            diff = value - old_value
            if diff != 0:
                db.papers.update_one(
                    {"arxiv_id": arxiv_id},
                    {"$inc": {"rating_sum": diff}}
                )
        else:
            db.papers.update_one(
                {"arxiv_id": arxiv_id},
                {"$inc": {"rating_sum": value, "rating_count": 1}}
            )

    # Toggle logic — both like and save should toggle on/off
    elif interaction_type in ("like", "save"):
        existing = db.interactions.find_one({
            "user_id"         : user_id,
            "arxiv_id"        : arxiv_id,
            "interaction_type": interaction_type,
        })
        if existing:
            db.interactions.delete_one({"_id": existing["_id"]})
            count_field = "like_count" if interaction_type == "like" else "save_count"
            array_field = "liked_by"   if interaction_type == "like" else "saved_by"
            db.papers.update_one(
                {"arxiv_id": arxiv_id},
                {
                    "$inc" : {count_field: -1},
                    "$pull": {array_field: user_id},
                }
            )
            return "removed"

    update_doc = {
        "weight"    : WEIGHTS.get(interaction_type, 1.0),
        "created_at": datetime.utcnow(),
    }
    if interaction_type == "rate" and value is not None:
        update_doc["rating_value"] = int(value)

    db.interactions.update_one(
        {
            "user_id"         : user_id,
            "arxiv_id"        : arxiv_id,
            "interaction_type": interaction_type,
        },
        {"$set": update_doc},
        upsert=True
    )

    # Increment counts and add to user arrays (only reached on first/fresh insert)
    field_map = {
        "like": "like_count",
        "save": "save_count",
        "view": "view_count",
    }
    if interaction_type in field_map:
        db.papers.update_one(
            {"arxiv_id": arxiv_id},
            {"$inc": {field_map[interaction_type]: 1}}
        )

    user_field_map = {
        "like"     : "liked_by",
        "save"     : "saved_by",
        "read_full": "read_by",
    }
    if interaction_type in user_field_map:
        db.papers.update_one(
            {"arxiv_id": arxiv_id},
            {"$addToSet": {user_field_map[interaction_type]: user_id}}
        )

    return "added"

def get_user_interactions(user_id, limit=500):
    return list(
        get_db().interactions
        .find({"user_id": user_id, "arxiv_id": {"$exists": True}})
        .sort("created_at", -1)
        .limit(limit)
    )

def get_seen_ids(user_id):
    docs = get_db().interactions.find(
        {"user_id": user_id, "arxiv_id": {"$exists": True}},
        {"arxiv_id": 1}
    )
    return {d["arxiv_id"] for d in docs if "arxiv_id" in d}

# ── Document Interactions ──

def log_doc_interaction(user_id, doc_id, interaction_type, value=None):
    db = get_db()

    # Rating logic — keep running aggregates on the document
    if interaction_type == "rate" and value is not None:
        value = int(value)
        existing = db.interactions.find_one({
            "user_id"         : user_id,
            "doc_id"          : doc_id,
            "interaction_type": interaction_type,
        })
        
        if existing:
            old_value = existing.get("rating_value", 0)
            diff = value - old_value
            if diff != 0:
                db.documents.update_one(
                    {"doc_id": doc_id},
                    {"$inc": {"rating_sum": diff}}
                )
        else:
            db.documents.update_one(
                {"doc_id": doc_id},
                {"$inc": {"rating_sum": value, "rating_count": 1}}
            )

    # Toggle logic — both like and save toggle on/off
    elif interaction_type in ("like", "save"):
        existing = db.interactions.find_one({
            "user_id"         : user_id,
            "doc_id"          : doc_id,
            "interaction_type": interaction_type,
        })
        if existing:
            db.interactions.delete_one({"_id": existing["_id"]})
            count_field = "like_count" if interaction_type == "like" else "save_count"
            array_field = "liked_by"   if interaction_type == "like" else "saved_by"
            db.documents.update_one(
                {"doc_id": doc_id},
                {
                    "$inc" : {count_field: -1},
                    "$pull": {array_field: user_id},
                }
            )
            return "removed"

    update_doc = {
        "weight"    : WEIGHTS.get(interaction_type, 1.0),
        "created_at": datetime.utcnow(),
    }
    if interaction_type == "rate" and value is not None:
        update_doc["rating_value"] = int(value)

    db.interactions.update_one(
        {
            "user_id"         : user_id,
            "doc_id"          : doc_id,
            "interaction_type": interaction_type,
        },
        {"$set": update_doc},
        upsert=True
    )

    field_map = {
        "like": "like_count",
        "save": "save_count",
        "view": "view_count",
    }
    if interaction_type in field_map:
        db.documents.update_one(
            {"doc_id": doc_id},
            {"$inc": {field_map[interaction_type]: 1}}
        )

    user_field_map = {
        "like"     : "liked_by",
        "save"     : "saved_by",
        "read_full": "read_by",
    }
    if interaction_type in user_field_map:
        db.documents.update_one(
            {"doc_id": doc_id},
            {"$addToSet": {user_field_map[interaction_type]: user_id}}
        )

    return "added"

def get_user_doc_interactions(user_id, limit=500):
    return list(
        get_db().interactions
        .find({"user_id": user_id, "doc_id": {"$exists": True}})
        .sort("created_at", -1)
        .limit(limit)
    )

def get_seen_doc_ids(user_id):
    docs = get_db().interactions.find(
        {"user_id": user_id, "doc_id": {"$exists": True}},
        {"doc_id": 1}
    )
    return {d["doc_id"] for d in docs if "doc_id" in d}

# ── Search Interactions ──

def log_search_query(user_id, query):
    if not user_id or not query:
        return
    db = get_db()
    db.search_history.update_one(
        {"user_id": user_id, "query": query},
        {"$set": {"timestamp": datetime.utcnow()}},
        upsert=True
    )

def get_recent_searches(user_id, limit=5):
    if not user_id:
        return []
    db = get_db()
    searches = db.search_history.find({"user_id": user_id}).sort("timestamp", -1).limit(limit)
    return [s["query"] for s in searches]

def get_search_suggestions(user_id, prefix, limit=5):
    if not user_id or not prefix:
        return []
    db = get_db()
    import re
    regex = re.compile(f"^{re.escape(prefix)}", re.IGNORECASE)
    searches = db.search_history.find({
        "user_id": user_id,
        "query": {"$regex": regex}
    }).sort("timestamp", -1).limit(limit)
    return [s["query"] for s in searches]