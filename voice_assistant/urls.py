from django.urls import path

from . import views

urlpatterns = [
    path('', views.voice_banking, name='voice_banking'),
    path('language/', views.voice_language, name='voice_language'),
    path('command/', views.voice_command, name='voice_command'),
    path('confirm/', views.voice_confirm, name='voice_confirm'),
    path('clarify/', views.voice_clarify, name='voice_clarify'),
    path('dispute/confirm/', views.voice_dispute_confirm, name='voice_dispute_confirm'),
    path('transcribe/', views.voice_transcribe, name='voice_transcribe'),
    path('speak/', views.voice_speak, name='voice_speak'),
    path('status/', views.voice_status, name='voice_status'),
]
