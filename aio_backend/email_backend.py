"""
✉️ Resend Email Backend
Custom Django email backend for sending emails via Resend API
"""
import os
import requests
from django.core.mail.backends.base import BaseEmailBackend
import logging

logger = logging.getLogger(__name__)


class ResendEmailBackend(BaseEmailBackend):
    """
    Django email backend using Resend API
    Requires: RESEND_API_KEY environment variable
    """
    
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.api_key = os.getenv("RESEND_API_KEY")
        self.api_url = "https://api.resend.com/emails"
        
        if not self.api_key:
            logger.error("❌ RESEND_API_KEY not configured")
            if not fail_silently:
                raise ValueError("RESEND_API_KEY environment variable is not set")
    
    def send_messages(self, email_messages):
        """
        Send one or more EmailMessage objects and return the number of email
        messages sent.
        """
        if not self.api_key:
            return 0
        
        num_sent = 0
        for message in email_messages:
            try:
                if self._send(message):
                    num_sent += 1
            except Exception as e:
                if not self.fail_silently:
                    raise
                logger.error(f"❌ Failed to send email: {e}")
        
        return num_sent
    
    def _send(self, message):
        """
        Send a single EmailMessage object via Resend API
        """
        if not message.recipients():
            return False
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        
        # Prepare email data
        email_data = {
            "from": message.from_email or "Novarsis Support <support@novarsis.ai>",
            "to": message.to,
            "subject": message.subject,
            "html": message.body if message.content_subtype == "html" else None,
            "text": message.body if message.content_subtype == "plain" else None,
        }
        
        # Remove None values
        email_data = {k: v for k, v in email_data.items() if v is not None}
        
        try:
            response = requests.post(
                self.api_url,
                json=email_data,
                headers=headers,
                timeout=30
            )
            
            if response.status_code in [200, 201]:
                logger.info(f"✅ Email sent successfully to {message.to}")
                return True
            else:
                logger.error(f"❌ Resend API error: {response.status_code} - {response.text}")
                return False
                
        except requests.exceptions.Timeout:
            logger.error("❌ Resend API request timeout")
            return False
        except Exception as e:
            logger.error(f"❌ Error sending email via Resend: {str(e)}")
            return False
