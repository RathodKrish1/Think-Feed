# app/papers/views.py

from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.http import Http404
import re
import pandas as pd
from datetime import datetime, timedelta, date

from thinkfeed.db.papers import (
    get_papers_by_categories, get_paper_by_arxiv_id,
    search_papers, get_trending, increment_view,
    get_all_categories, get_papers_by_ids,
    get_papers_by_interests,
)
from thinkfeed.db.docs import (
    get_docs_by_interests, get_doc_by_id, get_docs_by_ids,
    get_all_doc_domains, get_collaborative_doc_ids,
    increment_doc_view, search_docs,
)
from thinkfeed.db.users import get_profile
from thinkfeed.db.interactions import (
    get_user_interactions, get_seen_ids,
    get_user_doc_interactions, get_seen_doc_ids,
    log_interaction, log_doc_interaction,
)
from thinkfeed.db.connection import get_db
from thinkfeed.db.sessions import get_active_session


import itertools
import threading
import time as _time

# ── Per-user feed cache ───────────────────────────────────────────────────────
# { user_id: { "ts": float, "page": int, "items": [...] } }
_FEED_CACHE: dict = {}
_FEED_TTL = 180  # seconds — invalidated on interact/session change


def _build_category_token_regex(prefixes):
    """
    Build a regex that matches category tokens exactly/prefix-wise within
    pipe-delimited all_categories strings.
    Example token match: cs, cs.LG (but not physics for prefix "cs").
    """
    cleaned = [p.strip() for p in (prefixes or []) if isinstance(p, str) and p.strip()]
    if not cleaned:
        return None
    escaped = [re.escape(p) for p in sorted(set(cleaned))]
    # Token boundary is start or '|' and end or '.' or '|', so "math" does not match "math-ph".
    return rf"(^|\|)(?:{'|'.join(escaped)})(?:$|\.|\|)"


def _paper_matches_selected_categories(paper, category_pattern):
    if not category_pattern:
        return True
    cats = paper.get("all_categories") or ""
    return bool(re.search(category_pattern, cats))


def _invalidate_feed_cache(user_id):
    _FEED_CACHE.pop(int(user_id), None)


def _get_page_range(current_page, total_pages=14):
    if total_pages <= 7:
        return list(range(1, total_pages + 1))
    
    if current_page <= 4:
        return [1, 2, 3, 4, 5, '...', total_pages]
    elif current_page >= total_pages - 3:
        return [1, '...', total_pages - 4, total_pages - 3, total_pages - 2, total_pages - 1, total_pages]
    else:
        return [1, '...', current_page - 1, current_page, current_page + 1, '...', total_pages]

@login_required
def feed(request):
    profile  = get_profile(request.user.id)
    page     = int(request.GET.get("page", 1))
    per_page = 20
    total_pages = 14

    if not profile or not profile.get("onboarding_complete"):
        return redirect("onboarding_type")

    active_session = get_active_session(request.user.id)
    if active_session:
        effective_profile = profile.copy()
        effective_profile["tech_domains"]     = active_session.get("tech_domains", [])
        effective_profile["nontech_domains"]  = active_session.get("nontech_domains", [])
        effective_profile["languages"]        = active_session.get("languages", [])
        effective_profile["frameworks"]       = active_session.get("frameworks", [])
        effective_profile["libraries"]        = active_session.get("libraries", [])
        effective_profile["devops"]           = active_session.get("devops", [])
        effective_profile["paper_categories"] = active_session.get("paper_categories", [])
        effective_profile["arxiv_categories"] = active_session.get("arxiv_categories", [])
        effective_profile["is_session_active"] = True
    else:
        effective_profile = profile

    search_query = request.GET.get("q", "").strip()
    filter_type = request.GET.get("type", "all").strip().lower()
    cat_filter = request.GET.get("cat", "").strip()
    domain_filter = request.GET.get("domain", "").strip()

    is_searching = bool(search_query or cat_filter or domain_filter)

    # ── Cache hit ────────────────────────────────────────────────────────────
    uid = int(request.user.id)
    cached = _FEED_CACHE.get(uid)

    is_batch_cached = (
        cached
        and not active_session
        and not is_searching
        and (_time.time() - cached["ts"]) < _FEED_TTL
        and page <= 5
        and len(cached.get("items", [])) > 0
    )

    if is_searching:
        import random
        from thinkfeed.db.connection import get_db
        db = get_db()
        papers_result = []
        docs_result = []
        
        if filter_type in ["all", "papers"]:
            p_query = {}
            if search_query and cat_filter:
                p_query["$and"] = [
                    {"$or": [{"title": {"$regex": search_query, "$options": "i"}}, {"abstract": {"$regex": search_query, "$options": "i"}}]},
                    {"all_categories": {"$regex": cat_filter, "$options": "i"}}
                ]
            elif search_query:
                p_query["$or"] = [{"title": {"$regex": search_query, "$options": "i"}}, {"abstract": {"$regex": search_query, "$options": "i"}}]
            elif cat_filter:
                p_query["all_categories"] = {"$regex": cat_filter, "$options": "i"}
                
            papers_result = [{"type": "paper", "data": p} for p in db.papers.find(p_query).limit(100)]
            
        if filter_type in ["all", "docs"]:
            d_query = {}
            if search_query and domain_filter:
                d_query["$and"] = [
                    {"$or": [{"doc_name": {"$regex": search_query, "$options": "i"}}, {"content": {"$regex": search_query, "$options": "i"}}]},
                    {"$or": [{"domain": {"$regex": domain_filter, "$options": "i"}}, {"tech_domain": {"$regex": domain_filter, "$options": "i"}}]}
                ]
            elif search_query:
                d_query["$or"] = [{"doc_name": {"$regex": search_query, "$options": "i"}}, {"content": {"$regex": search_query, "$options": "i"}}]
            elif domain_filter:
                d_query["$or"] = [{"domain": {"$regex": domain_filter, "$options": "i"}}, {"tech_domain": {"$regex": domain_filter, "$options": "i"}}]
                
            docs_result = [{"type": "doc", "data": d} for d in db.documents.find(d_query).limit(100)]
            
        all_items = papers_result + docs_result
        random.seed(uid + hash(search_query + cat_filter + domain_filter))
        random.shuffle(all_items)
        
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        feed_items = all_items[start_idx:end_idx]

    elif is_batch_cached:
        start_idx = (page - 1) * per_page
        end_idx = start_idx + per_page
        feed_items = cached["items"][start_idx:end_idx]
    else:
        # ── Fetch histories once (shared between both recommenders) ──────────
        history     = get_user_interactions(request.user.id)
        doc_history = get_user_doc_interactions(request.user.id)
        combined    = len(history) + len(doc_history)

        # ── Run both recommenders IN PARALLEL ────────────────────────────────
        papers_result = []
        docs_result   = []
        errors        = []

        if page <= 5 and not active_session:
            fetch_page = 1
            fetch_papers_size = 100  # 5 pages * 20
            fetch_docs_size = 95     # 5 pages * 19
        else:
            fetch_page = page
            fetch_papers_size = 20
            fetch_docs_size = 19

        def _run_papers():
            try:
                papers_result.extend(
                    _recommender_feed(uid, effective_profile, fetch_page, fetch_papers_size, history, combined)
                )
            except Exception as exc:
                errors.append(exc)

        def _run_docs():
            try:
                docs_result.extend(
                    _docs_recommender_feed(uid, effective_profile, fetch_page, fetch_docs_size, doc_history, combined)
                )
            except Exception as exc:
                errors.append(exc)

        t_papers = threading.Thread(target=_run_papers)
        t_docs   = threading.Thread(target=_run_docs)
        t_papers.start()
        t_docs.start()
        t_papers.join()
        t_docs.join()

        # ── Interleave papers and docs ───────────────────────────────────────
        all_items = []
        for p, d in itertools.zip_longest(papers_result, docs_result):
            if p:
                all_items.append({"type": "paper", "data": p})
            if d:
                all_items.append({"type": "doc",   "data": d})

        # Cache global feeds if we fetched the batch
        if not active_session and page <= 5:
            _FEED_CACHE[uid] = {"ts": _time.time(), "items": all_items}
            start_idx = (page - 1) * per_page
            end_idx = start_idx + per_page
            feed_items = all_items[start_idx:end_idx]
        else:
            feed_items = all_items[:per_page]

    filter_type = request.GET.get("type", "all").strip().lower()

    filtered_items = []
    for item in feed_items:
        if filter_type == "papers" and item["type"] != "paper": continue
        if filter_type == "docs" and item["type"] != "doc": continue
        filtered_items.append(item)

    # Gamification Logic
    show_gamification_message = False
    if page == 1:
        from thinkfeed.db.connection import get_db
        db = get_db()
        yesterday_start = datetime.combine(date.today() - timedelta(days=1), datetime.min.time())
        yesterday_end = datetime.combine(date.today() - timedelta(days=1), datetime.max.time())
        yesterday_reads = db.interactions.count_documents({
            "user_id": uid,
            "created_at": {"$gte": yesterday_start, "$lte": yesterday_end},
            "interaction_type": "view"
        })
        if yesterday_reads >= 3:
            show_gamification_message = True

    return render(request, "papers/feed.html", {
        "feed_items"    : filtered_items,
        "filter_type"   : filter_type,
        "page"          : page,
        "next_page"     : page + 1,
        "prev_page"     : max(1, page - 1),
        "total_pages"   : total_pages,
        "page_range"    : _get_page_range(page, total_pages),
        "profile"       : profile,
        "active_session": active_session,
        "categories"    : get_all_categories(),
        "domains"       : get_all_doc_domains(),
        "show_gamification_message": show_gamification_message,
    })


@login_required
def detail(request, arxiv_id ):
    paper = get_paper_by_arxiv_id(arxiv_id)
    if not paper:
        raise Http404("Paper not found")
        
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    user_interaction = db.interactions.find_one({
        "user_id": request.user.id,
        "arxiv_id": arxiv_id,
        "interaction_type": "rate"
    })
    user_rating = user_interaction.get("rating_value", 0) if user_interaction else 0
    
    rating_sum = paper.get("rating_sum", 0)
    rating_count = paper.get("rating_count", 0)
    avg_rating = round(rating_sum / rating_count, 1) if rating_count > 0 else 0
    
    paper["avg_rating"] = avg_rating
    paper["user_rating"] = user_rating

    increment_view(arxiv_id)
    log_interaction(request.user.id, arxiv_id, "view")
    
    # Fetch recommended similar papers
    try:
        cats = paper.get("all_categories", "").split("|") if paper.get("all_categories") else []
        profile = {"arxiv_categories": cats}
        history = [{"arxiv_id": arxiv_id, "interaction_type": "like"}]
        recommended_raw = _recommender_feed(request.user.id, profile, 1, 6, history, 1, fast_mode=True)
        recommended_items = [p for p in recommended_raw if p["arxiv_id"] != arxiv_id][:4]
    except Exception as e:
        print(f"Failed to fetch recommendations: {e}")
        recommended_items = []
        
    has_reported = bool(db.reports.find_one({
        "item_id": arxiv_id,
        "item_type": "paper",
        "user_id": request.user.id
    }))

    has_reviewed = bool(db.reviews.find_one({
        "item_id": arxiv_id,
        "item_type": "paper",
        "user_id": request.user.id
    }))

    profile_doc = db.users.find_one({"user_id": request.user.id}) or {}
    is_premium = profile_doc.get("subscription") == "premium"
    difficulty = paper.get("difficulty", "beginner").lower()
    is_locked = (not is_premium) and (difficulty in ["advanced", "expert"])

    return render(request, "papers/detail.html", {
        "paper": paper,
        "recommended_items": recommended_items,
        "has_reported": has_reported,
        "has_reviewed": has_reviewed,
        "is_locked": is_locked,
        "is_premium": is_premium,
    })


@login_required
def search(request):
    query  = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    domain = request.GET.get("domain", "").strip()
    
    if not query and not category and not domain:
        return feed(request)
        
    page   = int(request.GET.get("page", 1))
    
    from thinkfeed.db.interactions import log_search_query
    if query:
        log_search_query(request.user.id, query)
        
    papers = search_papers(query, category=category, page=page) if (query or category) else []
    docs = search_docs(query, domain=domain, page=page) if (query or domain) else []
    
    import itertools
    feed_items = []
    for p, d in itertools.zip_longest(papers, docs):
        if p:
            feed_items.append({'type': 'paper', 'data': p})
        if d:
            feed_items.append({'type': 'doc', 'data': d})

    from thinkfeed.db.docs import get_all_doc_domains
    
    filter_type = request.GET.get("type", "all").strip().lower()
    filtered_items = []
    for item in feed_items:
        if filter_type == "papers" and item["type"] != "paper": continue
        if filter_type == "docs" and item["type"] != "doc": continue
        filtered_items.append(item)

    total_pages = 14
    return render(request, "papers/feed.html", {
        "feed_items" : filtered_items,
        "filter_type": filter_type,
        "query"      : query,
        "selected_category": category,
        "page"       : page,
        "next_page"  : page + 1,
        "prev_page"  : max(1, page - 1),
        "total_pages": total_pages,
        "page_range" : _get_page_range(page, total_pages),
        "categories" : get_all_categories(),
        "domains"    : get_all_doc_domains(),
        "profile"    : get_profile(request.user.id),
    })


def _recommender_feed(user_id, profile, page, per_page, history, combined_count, fast_mode=False):
    """
    Build a personalised feed using the hybrid recommender.
    - Uses a singleton recommender (no 2.5 GB reload per request).
    - Reuses the `history` list already fetched by the caller.
    - Queries real collaborative data (liked_by/saved_by on papers)
      and passes it as a boost signal to the recommender.
    """
    from .recommender_singleton import get_recommender
    from thinkfeed.db.papers import get_collaborative_paper_ids

    rec  = get_recommender()
    seen = get_seen_ids(user_id)

    is_session = profile.get("is_session_active", False)

    # When a session is active, wipe interaction history so the recommender
    # cold-starts from the session's category pool instead of the user's
    # historical preferences (which would produce the same global feed).
    if is_session:
        interaction_history = []
    else:
        interaction_history = [
            {"arxiv_id": h["arxiv_id"],
             "interaction_type": h["interaction_type"]}
            for h in history
            if "arxiv_id" in h
        ]

    # ── Get collaborative boost IDs ──
    # Papers liked/saved by users with similar taste
    collab_boost_ids = set() if fast_mode else get_collaborative_paper_ids(user_id, seen_ids=seen)

    # Only fetch papers matching the user's selected categories
    # NOTE: removed "$options": "i" — arXiv categories are case-sensitive,
    # and the "i" flag forces a full collection scan even with an index.
    
    # get doc 


    cats = profile.get("arxiv_categories", [])
    
    # Only augment with history if NOT in an active session
    if not profile.get("is_session_active"):
        interacted_ids = [h["arxiv_id"] for h in history if "arxiv_id" in h]
        if interacted_ids:
            interacted_papers = list(get_db().papers.find({"arxiv_id": {"$in": interacted_ids}}, {"all_categories": 1, "_id": 0}))
            for p in interacted_papers:
                if p.get("all_categories"):
                    cats.extend(p["all_categories"].split("|"))
    cats = list(set(cats))

    CANDIDATE_LIMIT = 2000
    
    limit = 400 if fast_mode else CANDIDATE_LIMIT
    
    category_pattern = _build_category_token_regex(cats)

    if category_pattern:
        raw = list(get_db().papers.find(
            {"all_categories": {"$regex": category_pattern}},
            {"arxiv_id": 1, "title": 1, "year": 1, "abstract": 1, "all_categories": 1, "_id": 0}
        ).sort("year", -1).limit(limit))
    else:
        return []
    
    # ── Text search candidates based on explicit profile and doc interactions ──
    interests = []
    interests.extend(profile.get("tech_domains", []))
    interests.extend(profile.get("languages", []))
    interests.extend(profile.get("frameworks", []))
    interests.extend(profile.get("libraries", []))
    interests.extend(profile.get("devops", []))
    # paper_categories are already baked into arxiv_categories but add as text hints too
    interests.extend(profile.get("paper_categories", []))
    
    # Only augment interests from doc history when NOT in an active session
    if not is_session:
        from thinkfeed.db.interactions import get_user_doc_interactions
        doc_history = get_user_doc_interactions(user_id)
        interacted_doc_ids = [h["doc_id"] for h in doc_history if "doc_id" in h]
        if interacted_doc_ids:
            interacted_docs = list(get_db().documents.find({"doc_id": {"$in": interacted_doc_ids}}, {"domain": 1, "_id": 0}))
            for d in interacted_docs:
                if d.get("domain"):
                    interests.append(d["domain"])
    interests = list(set(interests))
    
    text_candidates = []
    if interests:
        query_text = " ".join(f'"{i}"' for i in interests if i.strip())
        if query_text:
            text_candidates = list(get_db().papers.find(
                {"$text": {"$search": query_text}},
                {"arxiv_id": 1, "title": 1, "year": 1, "abstract": 1, "all_categories": 1, "_id": 0}
            ).limit(500))

    # Enforce strict category scope when user/session has explicit arXiv categories.
    if category_pattern:
        text_candidates = [p for p in text_candidates if _paper_matches_selected_categories(p, category_pattern)]
            
    df_raw = pd.DataFrame(raw)
    df_text = pd.DataFrame(text_candidates)
    
    if not df_raw.empty and not df_text.empty:
        df = pd.concat([df_text, df_raw]).drop_duplicates(subset=["arxiv_id"], keep="first")
    elif not df_text.empty:
        df = df_text
    elif not df_raw.empty:
        df = df_raw
    else:
        df = pd.DataFrame()

    if df.empty:
        return []

    # Safety net: if any candidate slipped in without category-filtered query, drop it.
    if category_pattern and "all_categories" in df.columns:
        df = df[df["all_categories"].fillna("").str.contains(category_pattern, regex=True)]
        if df.empty:
            return []

    # When session is active: treat as cold-start (total_interactions=0) and
    # do NOT filter out seen papers, because the session pool may be narrow.
    effective_seen = set() if is_session else seen
    effective_total = 0 if is_session else combined_count

    feed_df   = rec.get_feed(interaction_history, df,
                              seen_ids=effective_seen,
                              boost_ids=collab_boost_ids,
                              page=page,
                              page_size=per_page,
                              total_interactions=effective_total,
                              user_interests=interests)
    arxiv_ids = feed_df["arxiv_id"].tolist()    

    papers    = get_papers_by_ids(arxiv_ids)
    order_map = {aid: i for i, aid in enumerate(arxiv_ids)}
    return sorted(papers, key=lambda p: order_map.get(p["arxiv_id"], 999))


# ─────────────────────────────────────────────
# DOCS VIEWS
# ─────────────────────────────────────────────


@login_required
def doc_detail(request, doc_id):
    doc = get_doc_by_id(doc_id)
    if not doc:
        raise Http404("Document not found")
        
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    user_interaction = db.interactions.find_one({
        "user_id": request.user.id,
        "doc_id": doc_id,
        "interaction_type": "rate"
    })
    user_rating = user_interaction.get("rating_value", 0) if user_interaction else 0
    
    rating_sum = doc.get("rating_sum", 0)
    rating_count = doc.get("rating_count", 0)
    avg_rating = round(rating_sum / rating_count, 1) if rating_count > 0 else 0
    
    doc["avg_rating"] = avg_rating
    doc["user_rating"] = user_rating

    from thinkfeed.db.docs import increment_doc_view
    increment_doc_view(doc_id)
    log_doc_interaction(request.user.id, doc_id, "view")
    
    # Fetch recommended similar docs
    try:
        domain = doc.get("domain", "")
        profile = {"tech_domains": [domain]} if domain else {}
        history = [{"doc_id": doc_id, "interaction_type": "like"}]
        recommended_raw = _docs_recommender_feed(request.user.id, profile, 1, 6, history, 1, fast_mode=True)
        recommended_items = [d for d in recommended_raw if d.get("doc_id") != doc_id][:4]
    except Exception as e:
        print(f"Failed to fetch doc recommendations: {e}")
        recommended_items = []
        
    has_reported = bool(db.reports.find_one({
        "item_id": doc_id,
        "item_type": "doc",
        "user_id": request.user.id
    }))

    has_reviewed = bool(db.reviews.find_one({
        "item_id": doc_id,
        "item_type": "doc",
        "user_id": request.user.id
    }))

    profile_doc = db.users.find_one({"user_id": request.user.id}) or {}
    is_premium = profile_doc.get("subscription") == "premium"
    difficulty = doc.get("difficulty", "beginner").lower()
    is_locked = (not is_premium) and (difficulty in ["advanced", "expert"])

    return render(request, "papers/doc_detail.html", {
        "doc": doc,
        "recommended_items": recommended_items,
        "has_reported": has_reported,
        "has_reviewed": has_reviewed,
        "is_locked": is_locked,
        "is_premium": is_premium,
    })

from django.http import JsonResponse
from thinkfeed.db.interactions import get_recent_searches, get_search_suggestions

@login_required
def api_search_recent(request):
    recent = get_recent_searches(request.user.id, limit=5)
    return JsonResponse({"results": recent})

@login_required
def api_search_suggest(request):
    q = request.GET.get("q", "").strip()
    if not q:
        return JsonResponse({"results": []})
    suggestions = get_search_suggestions(request.user.id, q, limit=5)
    return JsonResponse({"results": suggestions})



def _docs_recommender_feed(user_id, profile, page, per_page, history, combined_count, fast_mode=False):
    from .docs_recommender_singleton import get_doc_recommender

    try:
        rec  = get_doc_recommender()
    except Exception as e:
        print(f"DocRecommender load failed: {e}")
        return get_docs_by_interests(profile, page, per_page)

    seen = get_seen_doc_ids(user_id)

    is_session = profile.get("is_session_active", False)

    interaction_history = [] if is_session else [
        {"doc_id": h["doc_id"],
         "interaction_type": h["interaction_type"]}
        for h in history if "doc_id" in h
    ]

    collab_boost_ids = set() if fast_mode else get_collaborative_doc_ids(user_id, seen_ids=seen)

    # Fetch candidates based on user interests / domains
    interests = []
    interests.extend(profile.get("tech_domains", []))
    interests.extend(profile.get("languages", []))
    interests.extend(profile.get("frameworks", []))
    interests.extend(profile.get("libraries", []))
    interests.extend(profile.get("devops", []))

    interests = list(set(interests))

    domain_query = {}
    if interests:
        escaped = [re.escape(i) for i in interests]
        domain_query = {
            "$or": [
                {"domain": {"$regex": "|".join(escaped), "$options": "i"}},
                {"all_categories": {"$regex": "|".join(escaped), "$options": "i"}},
            ]
        }
    else:
        return []

    # Cap candidates for speed
    CANDIDATE_LIMIT = 2000
    raw = list(get_db().documents.find(
        domain_query,
        {"doc_id": 1, "title": 1, "year": 1, "description": 1, "abstract": 1, "_id": 0}
    ).sort("year", -1).limit(CANDIDATE_LIMIT))
    df = pd.DataFrame(raw)

    if df.empty:
        return get_docs_by_interests(profile, page, per_page)

    try:
        effective_seen = set() if is_session else seen
        effective_total = 0 if is_session else combined_count
        feed_df = rec.get_feed(
            interaction_history, df,
            seen_ids=effective_seen,
            page=page,
            page_size=per_page,
            total_interactions=effective_total,
            user_interests=interests
        )
        doc_ids = feed_df["doc_id"].tolist()
        docs    = get_docs_by_ids(doc_ids)
        order_map = {did: i for i, did in enumerate(doc_ids)}
        return sorted(docs, key=lambda d: order_map.get(d.get("doc_id", ""), 999))
    except Exception as e:
        print(f"DocRecommender get_feed failed: {e}")
        return get_docs_by_interests(profile, page, per_page)
