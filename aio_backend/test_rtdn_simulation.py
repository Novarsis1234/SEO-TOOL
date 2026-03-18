import requests
import json
import base64

# Configuration
LOCAL_URL = "http://127.0.0.1:8000/api/google-play/rtdn/"
PURCHASE_TOKEN = "TEST_TOKEN_123" 
SUBSCRIPTION_ID = "premium_monthly"
PACKAGE_NAME = "com.novarsis.aio"

def simulate_rtdn(notification_type):
    """
    Simulates a Google Pub/Sub Push message to the local webhook.
    notificationTypes: 
    2 = RENEWED
    3 = CANCELED
    13 = EXPIRED
    """
    
    # Payload as Google would send it
    rtdn_data = {
        "version": "1.0",
        "packageName": PACKAGE_NAME,
        "eventTimeMillis": "1675850000000",
        "subscriptionNotification": {
            "version": "1.0",
            "notificationType": notification_type,
            "purchaseToken": PURCHASE_TOKEN,
            "subscriptionId": SUBSCRIPTION_ID
        }
    }

    # Google wraps the payload in a base64 'data' field inside a 'message' object
    payload_json = json.dumps(rtdn_data)
    data_base64 = base64.b64encode(payload_json.encode('utf-8')).decode('utf-8')
    
    pubsub_envelope = {
        "message": {
            "data": data_base64,
            "messageId": "123456",
            "publishTime": "2023-01-01T00:00:00Z"
        }
    }

    print(f"--- Simulating Notification Type: {notification_type} ---")
    try:
        response = requests.post(LOCAL_URL, json=pubsub_envelope)
        print(f"Status Code: {response.statusCode if hasattr(response, 'statusCode') else response.status_code}")
        print(f"Response Body: {response.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    # Test a Renewal (Type 2)
    simulate_rtdn(2)
