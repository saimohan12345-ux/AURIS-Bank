from django.urls import path

from . import views

urlpatterns = [
    path('', views.loan_portal, name='loan_portal'),
    path('apply/', views.loan_apply, name='loan_apply'),
    path('applications/<str:reference>/', views.loan_application_detail,
         name='loan_application_detail'),
    path('applications/<str:reference>/documents/', views.loan_document_upload,
         name='loan_document_upload'),
    path('documents/<int:document_id>/', views.loan_document_download,
         name='loan_document_download'),
    path('emi/', views.loan_emi_calculator, name='loan_emi_calculator'),

    path('admin/', views.admin_loan_dashboard, name='admin_loan_dashboard'),
    path('admin/policy/', views.admin_loan_policy, name='admin_loan_policy'),
    path('admin/applications/<str:reference>/', views.admin_loan_detail,
         name='admin_loan_detail'),
    path('admin/applications/<str:reference>/decision/', views.admin_loan_decide,
         name='admin_loan_decide'),
    path('admin/applications/<str:reference>/disburse/', views.admin_loan_disburse,
         name='admin_loan_disburse'),
    path('admin/documents/<int:document_id>/', views.admin_loan_document_download,
         name='admin_loan_document_download'),
]
