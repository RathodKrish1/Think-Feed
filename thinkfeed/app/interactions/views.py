# app/interactions/views.py

from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from thinkfeed.db.papers import get_papers_by_ids, get_paper_by_arxiv_id
from thinkfeed.db.docs import get_doc_by_id, get_docs_by_ids
from thinkfeed.db.interactions import (
    log_interaction, get_user_interactions,
    log_doc_interaction, get_user_doc_interactions,
)
import itertools

@login_required
@require_POST
def interact(request, arxiv_id):
    """
    Log any interaction — like, save, share, view, read_full.
    Always returns JSON so the UI can update instantly without reload.
    """
    interaction_type = request.POST.get("type", "view")
    value = request.POST.get("value")

    valid_types = ["view", "like", "save", "share", "read_full", "rate"]
    if interaction_type not in valid_types:
        return JsonResponse({"error": "Invalid interaction type"}, status=400)

    paper = get_paper_by_arxiv_id(arxiv_id)
    if not paper:
        return JsonResponse({"error": "Paper not found"}, status=404)

    result = log_interaction(request.user.id, arxiv_id, interaction_type, value)

    # Re-fetch so we return the updated counts
    paper = get_paper_by_arxiv_id(arxiv_id)

    if interaction_type in ["like", "save", "rate"]:
        try:
            from thinkfeed.app.papers.views import _invalidate_feed_cache
            _invalidate_feed_cache(request.user.id)
        except Exception:
            pass

    return JsonResponse({
        "status"      : result,           # "added" or "removed"
        "type"        : interaction_type,
        "like_count"  : paper.get("like_count", 0),
        "save_count"  : paper.get("save_count", 0),
        "liked"       : request.user.id in paper.get("liked_by", []),
        "saved"       : request.user.id in paper.get("saved_by", []),
        "rating_sum"  : paper.get("rating_sum", 0),
        "rating_count": paper.get("rating_count", 0),
    })


@login_required
def saved_papers(request):
    interactions = get_user_interactions(request.user.id)
    doc_interaction=get_user_doc_interactions(request.user.id)
    saved_ids    = [
        i["arxiv_id"] for i in interactions
        if i["interaction_type"] == "save"
    ]
    saved_ids_doc    = [
        i["doc_id"] for i in doc_interaction
        if i["interaction_type"] == "save"
    ]
    papers = get_papers_by_ids(saved_ids) if saved_ids else []
    docs = get_docs_by_ids(saved_ids_doc) if saved_ids_doc else []

    feed_items = []
    for p, d in itertools.zip_longest(papers, docs):
        if p:
            feed_items.append({'type': 'paper', 'data': p})
        if d:
            feed_items.append({'type': 'doc', 'data': d})
    return render(request, "papers/feed.html", {
        "feed_items": feed_items,
        "page"      : 1,
        "next_page" : 1,
        "prev_page" : 1,
        "categories": [],
        "profile"   : None,
        "heading"   : "Saved Papers",
    })


@login_required
def liked_papers(request):
    interactions = get_user_interactions(request.user.id)
    doc_interaction=get_user_doc_interactions(request.user.id)
    
    liked_ids    = [
        i["arxiv_id"] for i in interactions
        if i["interaction_type"] == "like"
    ]
    liked_docs=[
        i["doc_id"] for i in doc_interaction
        if i["interaction_type"] == "like"
    ]
    papers = get_papers_by_ids(liked_ids) if liked_ids else []
    docs = get_docs_by_ids(liked_docs) if liked_docs else []
    
    feed_items = []
    for p, d in itertools.zip_longest(papers, docs):
        if p:
            feed_items.append({'type': 'paper', 'data': p})
        if d:
            feed_items.append({'type': 'doc', 'data': d})

    return render(request, "papers/feed.html", {
        "feed_items": feed_items,
        "page"      : 1,
        "next_page" : 1,
        "prev_page" : 1,
        "categories": [],
        "profile"   : None,
        "heading"   : "Liked Papers",
    })


@login_required
@require_POST
def doc_interact(request, doc_id):
    """
    Log any interaction on a documentation page — like, save, view.
    Always returns JSON so the UI can update instantly without reload.
    """
    interaction_type = request.POST.get("type", "view")
    value = request.POST.get("value")

    valid_types = ["view", "like", "save", "read_full", "rate"]
    if interaction_type not in valid_types:
        return JsonResponse({"error": "Invalid interaction type"}, status=400)

    doc = get_doc_by_id(doc_id)
    if not doc:
        return JsonResponse({"error": "Document not found"}, status=404)

    result = log_doc_interaction(request.user.id, doc_id, interaction_type, value)

    # Re-fetch to return updated counts
    doc = get_doc_by_id(doc_id)

    if interaction_type in ["like", "save", "rate"]:
        try:
            from thinkfeed.app.papers.views import _invalidate_feed_cache
            _invalidate_feed_cache(request.user.id)
        except Exception:
            pass

    return JsonResponse({
        "status"      : result,
        "type"        : interaction_type,
        "like_count"  : doc.get("like_count", 0),
        "save_count"  : doc.get("save_count", 0),
        "liked"       : request.user.id in doc.get("liked_by", []),
        "saved"       : request.user.id in doc.get("saved_by", []),
        "rating_sum"  : doc.get("rating_sum", 0),
        "rating_count": doc.get("rating_count", 0),
    })

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from datetime import datetime

@login_required
@require_POST
def report_item(request):
    """
    Endpoint for reporting a paper or document.
    """
    item_id = request.POST.get("item_id")
    item_type = request.POST.get("item_type")
    reason = request.POST.get("reason", "").strip()

    if not item_id or not item_type or not reason:
        return JsonResponse({"error": "Missing fields"}, status=400)

    if item_type not in ["paper", "doc"]:
        return JsonResponse({"error": "Invalid item type"}, status=400)

    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    
    # Check if user already reported this item
    existing = db.reports.find_one({
        "item_id": item_id,
        "item_type": item_type,
        "user_id": request.user.id
    })
    if existing:
        return JsonResponse({"error": "You have already reported this item."}, status=400)
        
    # Store report in MongoDB
    report_data = {
        "item_id": item_id,
        "item_type": item_type,
        "user_id": request.user.id,
        "reason": reason,
        "status": "pending",
        "created_at": datetime.now()
    }
    db.reports.insert_one(report_data)

    # Send confirmation email
    email = request.user.email
    if email:
        context = {
            'username': request.user.username,
            'item_id': item_id,
            'reason': reason
        }
        try:
            html_content = render_to_string('users/email/report.html', context)
            text_content = render_to_string('users/email/report.txt', context)

            email_msg = EmailMultiAlternatives(
                subject='ThinkFeed - Report Received',
                body=text_content,
                from_email='noreply@thinkfeed.com',
                to=[email]
            )
            email_msg.attach_alternative(html_content, "text/html")
            email_msg.send(fail_silently=True)
        except Exception as e:
            print(f"Error sending report email: {e}")

    return JsonResponse({"status": "success"})

@csrf_exempt
@login_required
@require_POST
def review_item(request):
    """
    Endpoint for submitting a review and rating for a paper or document.
    """
    item_id = request.POST.get("item_id")
    item_type = request.POST.get("item_type")
    rating = request.POST.get("rating")
    review_text = request.POST.get("review", "").strip()

    if not item_id or not item_type or not rating:
        return JsonResponse({"error": "Missing fields"}, status=400)

    try:
        rating = int(rating)
        if rating < 1 or rating > 5:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Invalid rating"}, status=400)

    if item_type not in ["paper", "doc"]:
        return JsonResponse({"error": "Invalid item type"}, status=400)

    db = __import__('thinkfeed.db.connection', fromlist=['get_db']).get_db()
    
    # Check if user already reviewed this item
    existing = db.reviews.find_one({
        "item_id": item_id,
        "item_type": item_type,
        "user_id": request.user.id
    })
    if existing:
        return JsonResponse({"error": "You have already reviewed this item."}, status=400)
        
    # Store review in MongoDB
    review_data = {
        "item_id": item_id,
        "item_type": item_type,
        "user_id": request.user.id,
        "rating": rating,
        "review": review_text,
        "created_at": datetime.now()
    }
    db.reviews.insert_one(review_data)

    # Log interaction to update rating aggregates
    if item_type == "paper":
        from thinkfeed.db.interactions import log_interaction
        log_interaction(request.user.id, item_id, "rate", value=rating)
    elif item_type == "doc":
        from thinkfeed.db.interactions import log_doc_interaction
        log_doc_interaction(request.user.id, item_id, "rate", value=rating)

    # Send a thank-you email to the reviewer
    email = request.user.email
    if email:
        try:
            # Fetch item title for the email
            if item_type == "paper":
                from thinkfeed.db.papers import get_paper_by_arxiv_id
                item = get_paper_by_arxiv_id(item_id)
            else:
                from thinkfeed.db.docs import get_doc_by_id
                item = get_doc_by_id(item_id)
            item_title = item.get("title", item_id) if item else item_id

            stars = "★" * rating + "☆" * (5 - rating)
            subject = "Thanks for your review on PaperLoop!"
            message = (
                f"Hi {request.user.username},\n\n"
                f"Thank you for leaving a review on PaperLoop!\n\n"
                f"Your review details:\n"
                f"  Item: {item_title}\n"
                f"  Rating: {stars} ({rating}/5)\n"
                f"  Review: {review_text or 'No text provided.'}\n\n"
                f"Your feedback helps the PaperLoop community find great content.\n\n"
                f"Best regards,\n"
                f"The PaperLoop Team"
            )
            from django.core.mail import send_mail
            send_mail(
                subject=subject,
                message=message,
                from_email="noreply@paperloop.com",
                recipient_list=[email],
                fail_silently=True,
            )
        except Exception as e:
            print(f"[PaperLoop] Error sending review email: {e}")

    return JsonResponse({"status": "success"})
