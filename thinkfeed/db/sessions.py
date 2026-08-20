# db/sessions.py
from .connection import get_db
from datetime import datetime

def start_session(user_id, interests_data):
    """
    Starts a new reading session for the user with temporary interests.
    Any existing active session is ended.
    """
    db = get_db()
    
    # End any currently active session
    end_session(user_id)
    
    # Create new session
    session_doc = {
        "user_id": int(user_id),
        "languages": interests_data.get("languages", []),
        "frameworks": interests_data.get("frameworks", []),
        "tech_domains": interests_data.get("tech_domains", []),
        "nontech_domains": interests_data.get("nontech_domains", []),
        "arxiv_categories": interests_data.get("arxiv_categories", []),
        "is_active": True,
        "start_time": datetime.utcnow(),
        "end_time": None
    }
    db.reading_sessions.insert_one(session_doc)

def get_active_session(user_id):
    """
    Retrieves the currently active session for the user, if any.
    """
    db = get_db()
    return db.reading_sessions.find_one({"user_id": int(user_id), "is_active": True})

def end_session(user_id):
    """
    Ends the currently active session for the user.
    """
    db = get_db()
    db.reading_sessions.update_many(
        {"user_id": int(user_id), "is_active": True},
        {"$set": {"is_active": False, "end_time": datetime.utcnow()}}
    )

def get_session_history(user_id):
    """
    Retrieves the reading session history for the user, sorted by start_time descending.
    """
    db = get_db()
    return list(
        db.reading_sessions.find({"user_id": int(user_id)})
        .sort("start_time", -1)
    )
