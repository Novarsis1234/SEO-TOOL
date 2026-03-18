from google.oauth2 import service_account
from googleapiclient.discovery import build
import os
import logging
from django.conf import settings

logger = logging.getLogger(__name__)

class GooglePlayService:
    @staticmethod
    def get_publisher_service():
        """
        Creates and returns an Android Publisher service object.
        Assumes credentials are set in environment or settings.
        """
        # 1. Try loading from raw JSON content (Best for Render/Production)
        import json
        google_json = os.getenv("GOOGLE_PLAY_SERVICE_ACCOUNT_JSON")
        
        if google_json:
            try:
                credentials = service_account.Credentials.from_service_account_info(json.loads(google_json))
            except json.JSONDecodeError as e:
                logger.error(f"Failed to decode GOOGLE_PLAY_SERVICE_ACCOUNT_JSON: {e}")
                return None
        else:
            # 2. Try loading from file path (Best for Local Development)
            google_json_path = os.getenv("GOOGLE_PLAY_SERVICE_ACCOUNT_PATH")
            if google_json_path and os.path.exists(google_json_path):
                credentials = service_account.Credentials.from_service_account_file(google_json_path)
            else:
                logger.error("No Google Play credentials found. Set GOOGLE_PLAY_SERVICE_ACCOUNT_JSON (content) or GOOGLE_PLAY_SERVICE_ACCOUNT_PATH (path).")
                return None

        scoped_credentials = credentials.with_scopes(['https://www.googleapis.com/auth/androidpublisher'])
        return build('androidpublisher', 'v3', credentials=scoped_credentials)

    @classmethod
    def verify_subscription(cls, package_name, subscription_id, purchase_token):
        """
        Verifies a subscription purchase with Google Play Developer API.
        """
        service = cls.get_publisher_service()
        if not service:
            return None, "Google service not initialized"

        try:
            subscription = service.purchases().subscriptions().get(
                packageName=package_name,
                subscriptionId=subscription_id,
                token=purchase_token
            ).execute()
            return subscription, None
        except Exception as e:
            logger.error(f"Error verifying Google Play subscription: {str(e)}")
            return None, str(e)
    @classmethod
    def acknowledge_subscription(cls, package_name, subscription_id, purchase_token):
        """
        Acknowledges a subscription purchase. 
        Google Play will refund the purchase if it's not acknowledged within 3 days.
        """
        service = cls.get_publisher_service()
        if not service:
            return None, "Google service not initialized"

        try:
            service.purchases().subscriptions().acknowledge(
                packageName=package_name,
                subscriptionId=subscription_id,
                token=purchase_token
            ).execute()
            return True, None
        except Exception as e:
            logger.error(f"Error acknowledging Google Play subscription: {str(e)}")
            return None, str(e)
