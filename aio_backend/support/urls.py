from django.urls import path
from .views import SupportTicketCreateView, FeedbackCreateView

urlpatterns = [
    path('contact/', SupportTicketCreateView.as_view(), name='contact-support'),
    path('feedback/', FeedbackCreateView.as_view(), name='submit-feedback'),
]
