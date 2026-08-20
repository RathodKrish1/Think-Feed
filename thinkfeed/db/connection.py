# db/connection.py
from pymongo import MongoClient
from django.conf import settings

_client = None
_db     = None

def get_db():
    """
    Returns MongoDB database instance.
    Singleton — connects once, reuses forever.
    """
    global _client, _db
    if _db is None:
        _client = MongoClient(settings.MONGO_URI)
        _db     = _client[settings.MONGO_DB]
        _ensure_indexes()
    return _db

def _ensure_indexes():
    """Create indexes on first connect."""
    db = _client[settings.MONGO_DB]

    # papers collection
    db.papers.create_index("arxiv_id",        unique=True)
    db.papers.create_index("domain")
    db.papers.create_index("year")
    db.papers.create_index("all_categories")
    db.papers.create_index("domain_label")
    db.papers.create_index("liked_by")           # collaborative filtering
    db.papers.create_index("saved_by")           # collaborative filtering
    db.papers.create_index([("title", "text"), ("abstract", "text")])
    # ↑ full-text search index

    # documents collection
    db.documents.create_index("doc_id",          unique=True)
    db.documents.create_index("domain")
    db.documents.create_index("year")
    db.documents.create_index("liked_by")
    db.documents.create_index("saved_by")
    db.documents.create_index([("title", "text"), ("abstract", "text")])

    # users collection
    db.users.create_index("user_id",          unique=True)

    # interactions collection
    db.interactions.create_index("user_id")
    db.interactions.create_index([("user_id", 1), ("arxiv_id", 1)])
    db.interactions.create_index([("paper_id", 1)])
    db.interactions.create_index([("timestamp", -1)])
    # Compound indexes for recommendation pipeline performance
    db.interactions.create_index([("user_id", 1), ("interaction_type", 1), ("created_at", -1)])
    db.interactions.create_index([("user_id", 1), ("arxiv_id", 1), ("interaction_type", 1)])
    db.interactions.create_index([("user_id", 1), ("doc_id", 1), ("interaction_type", 1)])
    print("[OK] MongoDB indexes ensured")