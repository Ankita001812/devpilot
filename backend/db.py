import os, datetime
from pymongo import MongoClient
from bson import ObjectId

_col = None

def col():
    global _col
    uri = os.getenv("MONGO_URI")
    if not uri:
        return None
    if _col is None:
        _col = MongoClient(uri, serverSelectionTimeoutMS=3000).devpilot.history
    return _col

def save(mode, code, result, meta=None):
    c = col()
    if c is None:
        return None
    try:
        doc = {"mode": mode, "code": code, "result": result,
               "at": datetime.datetime.utcnow(), **(meta or {})}
        return str(c.insert_one(doc).inserted_id)
    except Exception as e:
        print("db error:", e)
        return None

def recent(n=20):
    c = col()
    if c is None:
        return []
    return [{"mode": d["mode"], "result": d["result"], "at": d["at"].isoformat()}
            for d in c.find().sort("at", -1).limit(n)]

def add_feedback(rid, vote):
    c = col()
    if c is None:
        return False
    try:
        c.update_one({"_id": ObjectId(rid)}, {"$set": {"vote": vote}})
        return True
    except Exception:
        return False

def stats():
    c = col()
    if c is None:
        return []
    up = {"$sum": {"$cond": [{"$eq": ["$vote", "up"]}, 1, 0]}}
    down = {"$sum": {"$cond": [{"$eq": ["$vote", "down"]}, 1, 0]}}
    pipe = [{"$group": {"_id": "$prompt_version", "calls": {"$sum": 1},
                        "avg_ms": {"$avg": "$ms"},
                        "tokens_out": {"$sum": "$tokens_out"},
                        "up": up, "down": down}}]
    return list(c.aggregate(pipe))