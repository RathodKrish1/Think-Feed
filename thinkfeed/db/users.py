# db/users.py
from .connection import get_db
from datetime import datetime

def create_profile(user_id, username):
    db = get_db()
    existing = db.users.find_one({"user_id": user_id})
    if existing:
        return
    db.users.insert_one({
        "user_id"            : int(user_id),   # ← force int
        "username"           : username,
        "user_type"          : "",
        "expertise"          : "beginner",
        "languages"          : [],
        "frameworks"         : [],
        "tech_domains"       : [],
        "nontech_domains"    : [],
        "arxiv_categories"   : [],
        "onboarding_complete": False,
        "created_at"         : datetime.utcnow(),
    })

def get_profile(user_id):
    return get_db().users.find_one({"user_id": int(user_id)})  # ← force int

def update_profile(user_id, data):
    default_fields = {
        "username": f"user_{user_id}",
        "user_type": "",
        "expertise": "beginner",
        "languages": [],
        "frameworks": [],
        "tech_domains": [],
        "nontech_domains": [],
        "arxiv_categories": [],
        "onboarding_complete": False,
        "created_at": datetime.utcnow(),
    }
    
    # Remove any defaults that are already being set to avoid MongoDB write conflict
    set_on_insert = {k: v for k, v in default_fields.items() if k not in data}
    
    update_doc = {"$set": data}
    if set_on_insert:
        update_doc["$setOnInsert"] = set_on_insert
        
    get_db().users.update_one(
        {"user_id": int(user_id)},   # ← force int
        update_doc,
        upsert=True
    )

def complete_onboarding(user_id):
    get_db().users.update_one(
        {"user_id": int(user_id)},   # ← force int
        {"$set": {"onboarding_complete": True}}
    )