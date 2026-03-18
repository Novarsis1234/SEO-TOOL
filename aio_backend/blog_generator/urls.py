from django.urls import path
from . import views

urlpatterns = [
    # Blog generation (for React frontend)
    path('generate/', views.generate_blog, name='generate_blog'),
    path('search-images/', views.search_images, name='search_images'),
    path('create-action/', views.create_blog_action, name='create_blog_action'),
    path('status/<int:action_id>/', views.get_action_status, name='get_action_status'),
    
    # WordPress plugin endpoints (polled by plugin)
    path('wp/pending-actions/', views.get_pending_actions, name='wp_pending_actions'),
    path('wp/mark-complete/', views.mark_action_complete, name='wp_mark_complete'),
]
