from django.urls import path
from . import views

urlpatterns = [
    path("",                     views.landing,           name="landing"),
    path("register/",            views.register,          name="register"),
    path("verify-otp/",          views.verify_otp,        name="verify_otp"),
    path("login/",               views.login_view,        name="login"),
    path("logout/",              views.logout_view,       name="logout"),
    path("onboarding/",               views.onboarding_type,       name="onboarding_type"),
    path("onboarding/interests/",     views.onboarding_interests,  name="onboarding_interests"),
    path("onboarding/tech/",          views.onboarding_tech,       name="onboarding_tech"),
    path("onboarding/nontech/",       views.onboarding_nontech,    name="onboarding_nontech"),
    path("onboarding/confirm/",       views.onboarding_confirm,    name="onboarding_confirm"),
    path("session/start/",            views.start_session_view,    name="start_session"),
    path("session/end/",              views.end_session_view,      name="end_session"),
    path("analytics/",                views.analytics_dashboard,   name="analytics"),
    path("profile/update-username/",  views.update_username,       name="update_username"),
    path("profile/update-password/",  views.update_password,       name="update_password"),
    path("analytics/api/reading-patterns/", views.api_reading_patterns, name="api_reading_patterns"),
    path("system/dashboard/",         views.admin_dashboard,       name="admin_dashboard"),
    path("system/dashboard/toggle-user/", views.toggle_user_status,name="toggle_user_status"),
    path("system/dashboard/delete-user/", views.delete_user,       name="delete_user"),
    path("system/dashboard/api/chart-data/", views.api_admin_chart_data, name="api_admin_chart_data"),
    path("system/dashboard/delete-reported-item/", views.delete_reported_item, name="delete_reported_item"),
    path("system/dashboard/edit-reported-item/", views.edit_reported_item, name="edit_reported_item"),
    path("checkout/", views.checkout_page, name="checkout"),
    path("upgrade/", views.upgrade_subscription, name="upgrade_subscription"),
]