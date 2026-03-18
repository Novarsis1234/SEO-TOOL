#!/usr/bin/env python
"""
✉️ Test Resend Email Configuration
"""
import os
import sys
import django

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aio_backend.settings')
django.setup()

from django.core.mail import send_mail

def test_resend_email():
    """Test sending email via Resend"""
    
    print("\n" + "="*60)
    print("🧪 Testing Resend Email Configuration")
    print("="*60)
    
    # Check API key
    api_key = os.getenv("RESEND_API_KEY")
    if not api_key:
        print("❌ RESEND_API_KEY not found in environment")
        return False
    
    print(f"✅ API Key configured: {api_key[:10]}...{api_key[-5:]}")
    
    # Check backend
    from django.conf import settings
    print(f"✅ Email Backend: {settings.EMAIL_BACKEND}")
    
    # Send test email
    try:
        print("\n📨 Sending test email...")
        
        subject = "🧪 Test Email from Resend Backend"
        message = """
        <h1>Test Email from Novarsis AI</h1>
        <p>This is a test email sent via Resend email service.</p>
        <p><strong>Status:</strong> ✅ Successfully sent from Django backend</p>
        <p>Timestamp: """ + str(django.utils.timezone.now()) + """</p>
        """
        from_email = "support@novarsis.ai"
        recipient_list = ["support@novarsis.ai"]  # Change this to your email
        
        result = send_mail(
            subject,
            message,
            from_email,
            recipient_list,
            html_message=message,
            fail_silently=False,
        )
        
        print(f"✅ Email sent successfully! Result: {result}")
        print(f"📧 Recipient: {recipient_list}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error sending email: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_resend_email()
    
    print("\n" + "="*60)
    if success:
        print("✅ Resend Email Configuration is Working!")
    else:
        print("❌ Resend Email Configuration Failed")
    print("="*60 + "\n")
    
    sys.exit(0 if success else 1)
