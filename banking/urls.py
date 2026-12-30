from django.urls import path

from . import views

urlpatterns = [
    path('transfer/', views.manual_transfer, name='manual_transfer'),
    path('transfers/<str:reference>/otp/', views.transfer_otp, name='transfer_otp'),
    path('transfers/<str:reference>/', views.transaction_detail, name='transaction_detail'),
    path('transfers/<str:reference>/cancel/', views.cancel_transfer, name='cancel_transfer'),
    path('transactions/', views.transaction_history, name='transaction_history'),
    path('statement/', views.account_statement, name='account_statement'),
    path('statement/telegram/', views.account_statement_telegram, name='account_statement_telegram'),
    path('beneficiaries/add/', views.add_beneficiary, name='add_beneficiary'),
    path('disputes/', views.dispute_list, name='dispute_list'),
    path('disputes/<str:reference>/', views.dispute_detail, name='dispute_detail'),

    path('admin/disputes/', views.admin_dispute_queue, name='admin_dispute_queue'),
    path('admin/disputes/<str:reference>/decision/', views.admin_dispute_decide,
         name='admin_dispute_decide'),

    path('api/balance/', views.api_balance, name='api_balance'),
    path('api/transactions/', views.api_transactions, name='api_transactions'),
    path('api/transfers/prepare/', views.api_prepare_transfer, name='api_prepare_transfer'),
    path('api/transfers/confirm/', views.api_confirm_transfer, name='api_confirm_transfer'),
    path('api/transfers/<str:reference>/status/', views.api_transaction_status,
         name='api_transaction_status'),
    path('api/transfers/<str:reference>/cancel/', views.api_cancel_transfer,
         name='api_cancel_transfer'),
]
