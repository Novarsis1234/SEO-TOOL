from django.urls import path
from . import views

urlpatterns = [
    # ⭐ MAIN FLUTTER ENDPOINTS
    path('chat/', views.chat_endpoint, name='chat_endpoint'),
    path('feedback/', views.save_feedback, name='save_feedback'),
    path('history/<str:session_id>/', views.chat_history, name='chat_history'),
    
    # ⭐ DELETE ENDPOINTS
    path('delete-history/<str:session_id>/', views.delete_chat_history, name='delete_session'),
    path('delete-history/', views.delete_chat_history, name='delete_all_history'),
    
    # ⭐ UTILITY
    path('health/', views.health, name='health'),
    path('stats/', views.stats, name='stats'),
    path('chat-direct/', views.chat_direct, name='chat_direct'),
]
