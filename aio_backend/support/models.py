from django.db import models

class SupportTicket(models.Model):
    name = models.CharField(max_length=255)
    email = models.EmailField()
    subject = models.CharField(max_length=255)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.subject} - {self.email}"

    class Meta:
        ordering = ['-created_at']

class Feedback(models.Model):
    email = models.EmailField(blank=True, null=True)
    rating = models.IntegerField() # 1 to 5 based on emojis
    message = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Rating: {self.rating} - {self.created_at}"
