# app/users/views.py

from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, authenticate, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST
import re
from thinkfeed.db.users import create_profile, get_profile, update_profile, complete_onboarding
from .interest_maps import (
    LANGUAGE_MAP, FRAMEWORK_MAP, LIBRARY_MAP, DEVOPS_MAP, PAPER_CATEGORY_MAP,
    TECH_DOMAIN_MAP, NONTECH_DOMAIN_MAP, NONTECH_SECTIONS,
    get_arxiv_categories
)
from thinkfeed.db.sessions import start_session as db_start_session, end_session as db_end_session, get_session_history, get_active_session as db_get_active_session
from thinkfeed.db.analytics import (
    get_reading_patterns, get_state_of_mind, get_top_papers_of_week,
    get_session_reading_patterns, get_session_state_of_mind,
    get_session_top_items, get_session_summary_stats,
    get_past_sessions_with_stats,
)

# ─────────────────────────────────────
# LANDING
# ─────────────────────────────────────
def landing(request):
    if request.user.is_authenticated:
        return redirect("feed")
    return render(request, "users/landing.html")


# ─────────────────────────────────────
# REGISTER
# ─────────────────────────────────────
def register(request):
    if request.method == "POST":
        username  = request.POST.get("username", "").strip()
        email     = request.POST.get("email", "").strip()
        password  = request.POST.get("password", "")
        password2 = request.POST.get("password2", "")
        pattern = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z\d]).{8,}$"
    
        if not username or not email or not password or not password2:
            messages.error(request, "All fields are required.")
            return render(request, "users/register.html")
  
        if not re.fullmatch(pattern, password):
            messages.error(request, "Password must contain at least one lowercase letter, one uppercase letter, one digit, and one special character, and be at least 8 characters long.")
            return render(request, "users/register.html")
        
        if password != password2:
            messages.error(request, "Passwords do not match.")
            return render(request, "users/register.html")

        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already taken.")
            return render(request, "users/register.html")

        if User.objects.filter(email=email).exists():
            messages.error(request, "Email already registered.")
            return render(request, "users/register.html")

        import random
        from django.core.mail import EmailMultiAlternatives
        from django.template.loader import render_to_string
        
        otp_code = str(random.randint(100000, 999999))
        
        request.session['registration_data'] = {
            'username': username,
            'email': email,
            'password': password,
            'otp': otp_code
        }

        context = {
            'username': username,
            'otp_code': otp_code,
        }
        
        html_content = render_to_string('users/email/otp.html', context)
        text_content = render_to_string('users/email/otp.txt', context)

        email_msg = EmailMultiAlternatives(
            subject='ThinkFeed - Verify your email',
            body=text_content,
            from_email='noreply@thinkfeed.com',
            to=[email]
        )
        email_msg.attach_alternative(html_content, "text/html")
        email_msg.send(fail_silently=False)

        return redirect("verify_otp")

    return render(request, "users/register.html")

def verify_otp(request):
    registration_data = request.session.get('registration_data')
    if not registration_data:
        return redirect('register')
    
    if request.method == "POST":
        otp = request.POST.get("otp", "").strip()
        from thinkfeed.db.users import create_profile
        from django.contrib.auth.models import User
        
        if otp == registration_data['otp']:
            # Double check availability just in case
            if User.objects.filter(username=registration_data['username']).exists() or \
               User.objects.filter(email=registration_data['email']).exists():
                messages.error(request, "Username or email was taken while verifying.")
                del request.session['registration_data']
                return redirect('register')

            user = User.objects.create_user(
                username=registration_data['username'],
                email=registration_data['email'],
                password=registration_data['password']
            )
            user.is_active = True
            user.save()
            
            # Create MongoDB profile
            create_profile(user.id, user.username)
            
            # Delete registration data before logging in, as login() flushes the session
            del request.session['registration_data']
            login(request, user)
            
            messages.success(request, "Email verified successfully!")
            return redirect("onboarding_type")
        else:
            messages.error(request, "Invalid OTP. Please try again.")
    
    return render(request, "users/verify_otp.html")


# ─────────────────────────────────────
# LOGIN
# ─────────────────────────────────────
def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        login_mode = request.POST.get("login_mode", "user").strip().lower()
        
        if not username or not password:
            messages.error(request, "Username and password are required.")
            return render(request, "users/login.html")
        user  = authenticate(request, username=username, password=password)
        if user:
            if login_mode == "admin":
                if not user.is_superuser:
                    messages.error(request, "Admin login is only available for admin accounts.")
                    return render(request, "users/login.html")
                login(request, user)
                return redirect("admin_dashboard")

            login(request, user)
            profile = get_profile(user.id)
            if profile and profile.get("onboarding_complete") == True:
                return redirect("feed")
            return redirect("onboarding_type")
        messages.error(request, "Invalid username or password.")
    return render(request, "users/login.html")


# ─────────────────────────────────────
# LOGOUT
# ─────────────────────────────────────
def logout_view(request):
    logout(request)
    return redirect("landing")


# ─────────────────────────────────────
# ONBOARDING STEP 1 — redirect to interests
# ─────────────────────────────────────
@login_required
def onboarding_type(request):
    # Skip the old type selection, go straight to combined interests page
    return redirect("onboarding_interests")


# ─────────────────────────────────────
# ONBOARDING — Single Combined Interests Page
# ─────────────────────────────────────
@login_required
def onboarding_interests(request):
    if request.method == "POST":
        paper_categories = request.POST.getlist("paper_categories")
        languages        = request.POST.getlist("languages")
        libraries        = request.POST.getlist("libraries")
        frameworks       = request.POST.getlist("frameworks")
        devops           = request.POST.getlist("devops")
        expertise        = request.POST.get("expertise", "beginner")

        if not any([paper_categories, languages, libraries, frameworks, devops]):
            messages.error(request, "Please select at least one interest.")
            return render(request, "users/onboarding_interests.html", _interests_context())

        cats = get_arxiv_categories(
            paper_categories=paper_categories,
            languages=languages,
            libraries=libraries,
            frameworks=frameworks,
            devops=devops,
        )

        update_profile(request.user.id, {
            "user_type"        : "tech" if any([languages, libraries, frameworks, devops]) else "papers",
            "paper_categories" : paper_categories,
            "languages"        : languages,
            "libraries"        : libraries,
            "frameworks"       : frameworks,
            "devops"           : devops,
            "expertise"        : expertise,
            "arxiv_categories" : cats,
        })
        try:
            from thinkfeed.app.papers.views import _invalidate_feed_cache
            _invalidate_feed_cache(request.user.id)
        except Exception:
            pass
        return redirect("onboarding_confirm")

    return render(request, "users/onboarding_interests.html", _interests_context())


def _interests_context():
    return {
        "paper_categories": list(PAPER_CATEGORY_MAP.keys()),
        "languages"        : list(LANGUAGE_MAP.keys()),
        "libraries"        : list(LIBRARY_MAP.keys()),
        "frameworks"       : list(FRAMEWORK_MAP.keys()),
        "devops"           : list(DEVOPS_MAP.keys()),
    }


# Kept for backward compat but now redirect to combined page
@login_required
def onboarding_tech(request):
    return redirect("onboarding_interests")

@login_required
def onboarding_nontech(request):
    return redirect("onboarding_interests")


# ─────────────────────────────────────
# ONBOARDING STEP 2 — Confirm
# ─────────────────────────────────────
@login_required
def onboarding_confirm(request):
    if request.method == "POST":
        complete_onboarding(request.user.id)
        return redirect("feed")

    profile = get_profile(request.user.id)
    return render(request, "users/onboarding_confirm.html", {
        "profile": profile,
    })

# ─────────────────────────────────────
# READING SESSIONS
# ─────────────────────────────────────
@login_required
def start_session_view(request):
    if request.method == "POST":
        paper_categories = request.POST.getlist("paper_categories")
        languages        = request.POST.getlist("languages")
        libraries        = request.POST.getlist("libraries")
        frameworks       = request.POST.getlist("frameworks")
        devops           = request.POST.getlist("devops")

        if not any([paper_categories, languages, libraries, frameworks, devops]):
            messages.error(request, "Please select at least one interest for the session.")
            return render(request, "users/start_session.html", _interests_context())

        cats = get_arxiv_categories(
            paper_categories=paper_categories,
            languages=languages,
            libraries=libraries,
            frameworks=frameworks,
            devops=devops,
        )

        interests_data = {
            "paper_categories": paper_categories,
            "languages"        : languages,
            "libraries"        : libraries,
            "frameworks"       : frameworks,
            "devops"           : devops,
            "arxiv_categories" : cats,
        }
        db_start_session(request.user.id, interests_data)
        messages.success(request, "Reading session started!")
        return redirect("feed")

    return render(request, "users/start_session.html", _interests_context())

@login_required
def end_session_view(request):
    db_end_session(request.user.id)
    messages.success(request, "Reading session ended. Reverted to global feed.")
    return redirect("feed")


# ─────────────────────────────────────
# ANALYTICS DASHBOARD
# ─────────────────────────────────────
@login_required
def analytics_dashboard(request):
    import json
    user_id        = request.user.id
    active_session = db_get_active_session(user_id)
    profile        = get_profile(user_id)

    shared_ctx = {
        "auth_user": request.user,
        "profile":   profile,
    }

    if active_session:
        # ── SESSION MODE ────────────────────────────────────────
        start = active_session["start_time"]

        patterns      = get_session_reading_patterns(user_id, start)
        mind          = get_session_state_of_mind(user_id, start)
        top_items     = get_session_top_items(user_id, start)
        summary_stats = get_session_summary_stats(user_id, start)

        return render(request, "users/analytics.html", {
            **shared_ctx,
            "mode":              "session",
            "active_session":    active_session,
            "reading_patterns_json": json.dumps(patterns),
            "state_of_mind_json":    json.dumps(mind),
            "top_papers":        top_items["papers"],
            "top_docs":          top_items["docs"],
            "summary_stats":     summary_stats,
        })

    else:
        # ── GLOBAL MODE ─────────────────────────────────────────
        show_past = request.GET.get("past_sessions") == "1"

        patterns     = get_reading_patterns(user_id, days=7)
        mind         = get_state_of_mind(user_id)
        top_papers   = get_top_papers_of_week(user_id)
        past_sessions = get_past_sessions_with_stats(user_id) if show_past else []

        return render(request, "users/analytics.html", {
            **shared_ctx,
            "mode":              "global",
            "reading_patterns_json": json.dumps(patterns),
            "state_of_mind_json":    json.dumps(mind),
            "top_papers":        top_papers,
            "past_sessions":     past_sessions,
            "show_past":         show_past,
        })


# ─────────────────────────────────────
# AJAX: READING PATTERNS DATA
# ─────────────────────────────────────
@login_required
def api_reading_patterns(request):
    import json
    from django.http import JsonResponse
    user_id = request.user.id
    active_session = db_get_active_session(user_id)

    if active_session:
        start = active_session["start_time"]
        patterns = get_session_reading_patterns(user_id, start)
    else:
        patterns = get_reading_patterns(user_id, days=7)

    return JsonResponse({"patterns": patterns})


# ─────────────────────────────────────
# UPDATE USERNAME (AJAX)
# ─────────────────────────────────────
@login_required
@require_POST
def update_username(request):
    new_username = request.POST.get("new_username", "").strip()
    password     = request.POST.get("password", "")

    if not new_username or not password:
        return JsonResponse({"ok": False, "error": "All fields are required."}, status=400)

    if not re.fullmatch(r"^[a-zA-Z0-9_]{3,30}$", new_username):
        return JsonResponse({"ok": False, "error": "Username must be 3–30 characters (letters, numbers, underscores)."}, status=400)

    user = authenticate(request, username=request.user.username, password=password)
    if not user:
        return JsonResponse({"ok": False, "error": "Incorrect current password."}, status=403)

    if User.objects.filter(username=new_username).exclude(pk=request.user.pk).exists():
        return JsonResponse({"ok": False, "error": "That username is already taken."}, status=400)

    request.user.username = new_username
    request.user.save()
    # Keep MongoDB in sync
    update_profile(request.user.id, {"username": new_username})
    return JsonResponse({"ok": True, "new_username": new_username})


# ─────────────────────────────────────
# UPDATE PASSWORD (AJAX)
# ─────────────────────────────────────
@login_required
@require_POST
def update_password(request):
    current_password  = request.POST.get("current_password", "")
    new_password      = request.POST.get("new_password", "")
    confirm_password  = request.POST.get("confirm_password", "")
    pattern = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z\d]).{8,}$"

    if not current_password or not new_password or not confirm_password:
        return JsonResponse({"ok": False, "error": "All fields are required."}, status=400)

    user = authenticate(request, username=request.user.username, password=current_password)
    if not user:
        return JsonResponse({"ok": False, "error": "Current password is incorrect."}, status=403)

    if new_password != confirm_password:
        return JsonResponse({"ok": False, "error": "New passwords do not match."}, status=400)

    if not re.fullmatch(pattern, new_password):
        return JsonResponse({"ok": False, "error": "Password must be ≥8 chars with uppercase, lowercase, digit & special character."}, status=400)

    request.user.set_password(new_password)
    request.user.save()
    # Keep session alive after password change
    update_session_auth_hash(request, request.user)
    return JsonResponse({"ok": True})


# ─────────────────────────────────────
# SYSTEM ADMIN DASHBOARD
# ─────────────────────────────────────
from django.contrib.auth.decorators import user_passes_test
from django.utils import timezone
from datetime import timedelta

def is_superuser(u):
    return u.is_superuser

@login_required
@user_passes_test(is_superuser)
def admin_dashboard(request):
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    
    total_users = User.objects.count()
    active_threshold = timezone.now() - timedelta(days=7)
    active_users = User.objects.filter(last_login__gte=active_threshold).count()
    
    top_papers = list(db.papers.find({"like_count": {"$exists": True}}).sort("like_count", -1).limit(10))
    saved_papers = list(db.papers.find({"save_count": {"$exists": True}}).sort("save_count", -1).limit(10))
    
    pipeline = [
        {"$group": {"_id": "$query", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 10}
    ]
    top_searches = list(db.search_history.aggregate(pipeline))
    
    logs = list(db.interactions.find().sort("created_at", -1).limit(20))
    # Pre-fetch user objects to avoid N queries, or just do it safely
    user_ids = {log["user_id"] for log in logs if "user_id" in log}
    user_map = {u.id: u.username for u in User.objects.filter(id__in=user_ids)}
    
    for log in logs:
        log["username"] = user_map.get(log.get("user_id"), "Unknown")
            
    # Users from MongoDB
    all_users = list(db.users.find().sort("created_at", -1))
    # We might want to know if they are blocked/active from MongoDB
    for u in all_users:
        u["id"] = u.get("user_id")
        u["is_active"] = not u.get("is_blocked", False)
    
    # We will serialize these for Chart.js
    import json
    chart_papers = json.dumps([{"title": p.get("title", "")[:30]+"...", "likes": p.get("like_count",0)} for p in top_papers])
    chart_searches = json.dumps([{"query": s["_id"], "count": s["count"]} for s in top_searches])

    # Fetch Reports
    reports = list(db.reports.find().sort("created_at", -1))
    report_user_ids = {r["user_id"] for r in reports if "user_id" in r}
    # update user_map with missing report user ids
    for uid in report_user_ids:
        if uid not in user_map:
            try:
                user_map[uid] = User.objects.get(id=uid).username
            except User.DoesNotExist:
                user_map[uid] = "Unknown"
    
    for r in reports:
        r["username"] = user_map.get(r.get("user_id"), "Unknown")
        # Fetch item title for better display
        if r.get("item_type") == "paper":
            paper = db.papers.find_one({"arxiv_id": r.get("item_id")}, {"title": 1})
            r["item_title"] = paper.get("title", r.get("item_id")) if paper else r.get("item_id")
        elif r.get("item_type") == "doc":
            doc = db.documents.find_one({"doc_id": r.get("item_id")}, {"doc_name": 1})
            r["item_title"] = doc.get("doc_name", r.get("item_id")) if doc else r.get("item_id")

    # Fetch Reviews
    reviews = list(db.reviews.find().sort("created_at", -1))
    review_user_ids = {r["user_id"] for r in reviews if "user_id" in r}
    for uid in review_user_ids:
        if uid not in user_map:
            try:
                user_map[uid] = User.objects.get(id=uid).username
            except User.DoesNotExist:
                user_map[uid] = "Unknown"
    
    for r in reviews:
        r["username"] = user_map.get(r.get("user_id"), "Unknown")
        if r.get("item_type") == "paper":
            paper = db.papers.find_one({"arxiv_id": r.get("item_id")}, {"title": 1})
            r["item_title"] = paper.get("title", r.get("item_id")) if paper else r.get("item_id")
        elif r.get("item_type") == "doc":
            doc = db.documents.find_one({"doc_id": r.get("item_id")}, {"doc_name": 1})
            r["item_title"] = doc.get("doc_name", r.get("item_id")) if doc else r.get("item_id")

    # Top Rated Papers (avg rating)
    top_rated_query = list(db.papers.aggregate([
        {"$match": {"rating_count": {"$gt": 0}}},
        {"$addFields": {"avg_rating": {"$divide": ["$rating_sum", "$rating_count"]}}},
        {"$sort": {"avg_rating": -1, "rating_count": -1}},
        {"$limit": 10},
        {"$project": {"title": 1, "avg_rating": 1}}
    ]))
    chart_top_rated = json.dumps([{"title": p.get("title", "")[:30]+"...", "rating": round(p.get("avg_rating", 0), 1)} for p in top_rated_query])

    # ── Activity History ──
    activity_pipeline = [
        {"$match": {"interaction_type": "view", "user_id": {"$exists": True}}},
        {"$group": {
            "_id": {
                "user_id": "$user_id",
                "date": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at"}}
            },
            "papers": {"$addToSet": "$arxiv_id"},
            "docs": {"$addToSet": "$doc_id"}
        }},
        {"$sort": {"_id.date": -1}},
        {"$limit": 50}
    ]
    activity_history_raw = list(db.interactions.aggregate(activity_pipeline))
    activity_history = []
    
    for act in activity_history_raw:
        uid = act["_id"].get("user_id")
        date_str = act["_id"].get("date")
        
        if uid not in user_map:
            try:
                user_map[uid] = User.objects.get(id=uid).username
            except User.DoesNotExist:
                user_map[uid] = "Unknown"
                
        paper_titles = []
        valid_papers = [p for p in act.get("papers", []) if p is not None]
        if valid_papers:
            papers = list(db.papers.find({"arxiv_id": {"$in": valid_papers}}, {"title": 1}))
            paper_titles = [p.get("title", "")[:50]+"..." for p in papers]
            
        doc_titles = []
        valid_docs = [d for d in act.get("docs", []) if d is not None]
        if valid_docs:
            docs = list(db.documents.find({"doc_id": {"$in": valid_docs}}, {"doc_name": 1}))
            doc_titles = [d.get("doc_name", "")[:50]+"..." for d in docs]
            
        try:
            email = User.objects.get(id=uid).email
        except:
            email = ""
            
        activity_history.append({
            "date": date_str,
            "username": user_map.get(uid, "Unknown"),
            "email": email,
            "papers": paper_titles,
            "docs": doc_titles
        })

    # ── User Interests Graph ──
    top_users_pipeline = [
        {"$match": {"interaction_type": "view", "user_id": {"$exists": True}}},
        {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 5}
    ]
    top_users_ids = [u["_id"] for u in db.interactions.aggregate(top_users_pipeline) if u["_id"]]
    
    interests_pipeline = [
        {"$match": {"user_id": {"$in": top_users_ids}, "interaction_type": "view", "arxiv_id": {"$exists": True}}},
        {"$lookup": {
            "from": "papers",
            "localField": "arxiv_id",
            "foreignField": "arxiv_id",
            "as": "paper_info"
        }},
        {"$unwind": "$paper_info"},
        {"$unwind": "$paper_info.categories"},
        {"$group": {
            "_id": {
                "user_id": "$user_id",
                "category": "$paper_info.categories"
            },
            "count": {"$sum": 1}
        }}
    ]
    interests_raw = list(db.interactions.aggregate(interests_pipeline))
    
    category_counts = {}
    for i in interests_raw:
        cat = i["_id"]["category"]
        category_counts[cat] = category_counts.get(cat, 0) + i["count"]
        
    top_categories = sorted(category_counts.keys(), key=lambda x: category_counts[x], reverse=True)[:10]
    
    datasets = []
    colors = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6']
    for idx, uid in enumerate(top_users_ids):
        username = user_map.get(uid, "Unknown")
        if username == "Unknown":
            try:
                username = User.objects.get(id=uid).username
                user_map[uid] = username
            except:
                pass
        
        data = []
        for cat in top_categories:
            count = next((i["count"] for i in interests_raw if i["_id"]["user_id"] == uid and i["_id"]["category"] == cat), 0)
            data.append(count)
            
        datasets.append({
            "label": username,
            "data": data,
            "backgroundColor": colors[idx % len(colors)],
            "borderRadius": 4,
        })
        
    chart_user_interests = json.dumps({
        "labels": top_categories,
        "datasets": datasets
    })

    # ── Top Readers Leaderboard ──
    leaderboard_pipeline = [
        {"$match": {"interaction_type": {"$in": ["view", "read_full"]}, "user_id": {"$exists": True}}},
        {"$group": {
            "_id": "$user_id",
            "score": {"$sum": 1},
            "papers_read": {"$addToSet": "$arxiv_id"},
            "docs_read": {"$addToSet": "$doc_id"}
        }},
        {"$sort": {"score": -1}},
        {"$limit": 10}
    ]
    leaderboard_raw = list(db.interactions.aggregate(leaderboard_pipeline))
    top_readers = []
    for idx, r in enumerate(leaderboard_raw):
        uid = r["_id"]
        papers_count = len([p for p in r.get("papers_read", []) if p])
        docs_count = len([d for d in r.get("docs_read", []) if d])
        
        username = user_map.get(uid, "Unknown")
        email = ""
        if username == "Unknown":
            try:
                u_obj = User.objects.get(id=uid)
                username = u_obj.username
                email = u_obj.email
                user_map[uid] = username
            except:
                pass
        else:
            try:
                email = User.objects.get(id=uid).email
            except:
                pass
                
        top_readers.append({
            "rank": idx + 1,
            "username": username,
            "email": email,
            "score": r.get("score", 0),
            "papers_count": papers_count,
            "docs_count": docs_count
        })

    return render(request, "users/admin_dashboard.html", {
        "total_users": total_users,
        "active_users": active_users,
        "top_papers": top_papers,
        "saved_papers": saved_papers,
        "top_searches": top_searches,
        "logs": logs,
        "all_users": all_users,
        "reports": reports,
        "reviews": reviews,
        "activity_history": activity_history,
        "top_readers": top_readers,
        "chart_papers": chart_papers,
        "chart_searches": chart_searches,
        "chart_top_rated": chart_top_rated,
        "chart_user_interests": chart_user_interests,
    })

@login_required
@user_passes_test(is_superuser)
@require_POST
def toggle_user_status(request):
    user_id = request.POST.get("user_id")
    try:
        u = User.objects.get(id=user_id)
        if u.is_superuser:
            return JsonResponse({"ok": False, "error": "Cannot deactivate a superuser."})
        
        # Toggle django is_active
        u.is_active = not u.is_active
        u.save()
        
        # Sync to Mongo
        db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
        db.users.update_one({"user_id": int(user_id)}, {"$set": {"is_blocked": not u.is_active}})
        
        return JsonResponse({"ok": True, "is_active": u.is_active})
    except User.DoesNotExist:
        return JsonResponse({"ok": False, "error": "User not found."})

@login_required
@user_passes_test(is_superuser)
@require_POST
def delete_user(request):
    user_id = request.POST.get("user_id")
    try:
        u = User.objects.get(id=user_id)
        if u.is_superuser:
            return JsonResponse({"ok": False, "error": "Cannot delete a superuser."})
        
        # Delete from Django
        u.delete()
        
        # Delete from Mongo
        db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
        db.users.delete_one({"user_id": int(user_id)})
        
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@user_passes_test(is_superuser)
def api_admin_chart_data(request):
    import json
    from datetime import timedelta
    from django.utils import timezone
    from django.http import JsonResponse
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    
    chart_id = request.GET.get('chart')
    days_str = request.GET.get('days', '7')
    
    try:
        days = int(days_str)
        cutoff = timezone.now() - timedelta(days=days)
    except ValueError:
        cutoff = None # 'all'
        
    if chart_id == 'papersChart':
        match = {"interaction_type": "like"}
        if cutoff:
            match["created_at"] = {"$gte": cutoff}
            
        pipeline = [
            {"$match": match},
            {"$group": {"_id": "$arxiv_id", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
            {"$limit": 10}
        ]
        top_interactions = list(db.interactions.aggregate(pipeline))
        
        arxiv_ids = [doc["_id"] for doc in top_interactions]
        papers = list(db.papers.find({"arxiv_id": {"$in": arxiv_ids}}, {"arxiv_id": 1, "title": 1}))
        title_map = {p["arxiv_id"]: p.get("title", "")[:30]+"..." for p in papers}
        
        labels = [title_map.get(doc["_id"], "Unknown") for doc in top_interactions]
        data = [doc["count"] for doc in top_interactions]
        return JsonResponse({"labels": labels, "data": data})

    elif chart_id == 'searchesChart':
        match = {}
        if cutoff:
            match["timestamp"] = {"$gte": cutoff}
            
        pipeline = [
            {"$match": match},
            {"$group": {"_id": "$query", "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
            {"$limit": 10}
        ]
        top_searches = list(db.search_history.aggregate(pipeline))
        
        labels = [s["_id"] for s in top_searches]
        data = [s["count"] for s in top_searches]
        return JsonResponse({"labels": labels, "data": data})

    return JsonResponse({"error": "Invalid chart"}, status=400)

@login_required
def checkout_page(request):
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    profile_doc = db.users.find_one({"user_id": request.user.id}) or {}
    is_premium = profile_doc.get("subscription") == "premium"
    if is_premium:
        return redirect("dashboard") # No need to checkout if already premium

    next_url = request.GET.get('next', '')
    return render(request, "users/checkout.html", {"next_url": next_url})

@login_required
@require_POST
def upgrade_subscription(request):
    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    db.users.update_one(
        {"user_id": int(request.user.id)},
        {"$set": {"subscription": "premium"}}
    )
    return JsonResponse({"ok": True, "message": "Payment Successful. You have been upgraded to premium."})

@login_required
@user_passes_test(is_superuser)
@require_POST
def delete_reported_item(request):
    import json
    try:
        data = json.loads(request.body)
        item_type = data.get('item_type')
        item_id = data.get('item_id')
        
        db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
        
        # Delete the item
        if item_type == 'paper':
            db.papers.delete_one({"arxiv_id": item_id})
        elif item_type == 'doc':
            db.documents.delete_one({"doc_id": item_id})
            
        # Delete or update the report status
        db.reports.delete_many({"item_id": item_id})
        
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=400)

@login_required
@user_passes_test(is_superuser)
@require_POST
def edit_reported_item(request):
    import json
    try:
        data = json.loads(request.body)
        item_type = data.get('item_type')
        item_id = data.get('item_id')
        new_title = data.get('title')
        
        db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
        
        if item_type == 'paper':
            db.papers.update_one({"arxiv_id": item_id}, {"$set": {"title": new_title}})
        elif item_type == 'doc':
            db.documents.update_one({"doc_id": item_id}, {"$set": {"doc_name": new_title}})
            
        # Mark report as resolved
        db.reports.update_many({"item_id": item_id}, {"$set": {"status": "resolved"}})
        
        return JsonResponse({"ok": True})
    except Exception as e:
        return JsonResponse({"ok": False, "error": str(e)}, status=400)
