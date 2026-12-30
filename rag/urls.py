from django.urls import path

from . import views

urlpatterns = [
    path('doubt-center/', views.doubt_center, name='doubt_center'),
    path('ask/', views.assistant_ask, name='assistant_ask'),
    path('sources/', views.assistant_sources, name='assistant_sources'),
    path('history/', views.assistant_history, name='assistant_history'),
]
