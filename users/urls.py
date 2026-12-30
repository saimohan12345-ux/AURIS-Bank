from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register_view, name='register'),
    path('verify-registration-otp/', views.verify_registration_otp, name='verify_registration_otp'),
    path('user-login/', views.user_login, name='user_login'),
    path('verify-login-otp/', views.verify_login_otp, name='verify_login_otp'),
    path('user-homepage/', views.user_homepage, name='user_homepage'),
    path('user-logout/', views.user_logout, name='user_logout'),

    path('account/profile/', views.profile_settings, name='profile_settings'),
    path('account/password/', views.change_password, name='change_password'),
    path('account/security/', views.security_settings, name='security_settings'),
    path('account/telegram/', views.telegram_settings, name='telegram_settings'),

    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('verify-otp/', views.verify_otp, name='verify_otp'),
    path('reset-password/', views.reset_password, name='reset_password'),

    path('admin-login/', views.admin_login, name='admin_login'),
    path('bank-login/', views.admin_login, name='bank_login'),
    path('admin-home/', views.admin_home, name='admin_home'),
    path('admin-dashboard/', views.admin_dashboard, name='admin_dashboard'),
]
