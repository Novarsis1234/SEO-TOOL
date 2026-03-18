# payments/fcm_notifications.py
"""
Firebase Cloud Messaging (FCM) Notification Service
Handles all push notifications for user events
"""

import logging
from firebase_admin import messaging
from django.utils import timezone
from .models import DeviceToken, InAppNotification
from datetime import datetime

logger = logging.getLogger(__name__)


class FCMNotificationService:
    """Service for sending FCM push notifications"""
    
    # Notification Types
    PROJECT_CREATED = "PROJECT_CREATED"
    PLAN_PURCHASED = "PLAN_PURCHASED"
    SEO_ANALYSIS_COMPLETE = "SEO_ANALYSIS_COMPLETE"
    RANK_CHANGED = "RANK_CHANGED"
    
    @staticmethod
    def send_project_created_notification(user, project_name, project_url):
        """
        Send notification when user creates a new project
        
        Args:
            user: User instance
            project_name: Name of the created project
            project_url: URL of the project (domain)
        """
        try:
            now = timezone.now()
            timestamp = now.strftime("%d %b %Y, %H:%M")
            
            title = "✅ Project Created"
            body = f"Your project '{project_name}' has been created successfully on {timestamp}"
            
            # Send FCM notification
            FCMNotificationService._send_fcm(
                user=user,
                title=title,
                body=body,
                notification_type=FCMNotificationService.PROJECT_CREATED,
                data={
                    "project_name": project_name,
                    "project_url": project_url,
                    "timestamp": timestamp,
                }
            )
            
            # Save in-app notification
            FCMNotificationService._save_in_app_notification(
                user=user,
                title=title,
                body=body,
            )
            
            logger.info(f"✅ Project creation notification sent to {user.email}")
            
        except Exception as e:
            logger.error(f"❌ Error sending project created notification: {str(e)}")
    
    @staticmethod
    def send_plan_purchased_notification(user, plan_name, billing_cycle, credits, purchase_date):
        """
        Send notification when user purchases a plan
        
        Args:
            user: User instance
            plan_name: Name of the purchased plan (e.g., "LITE", "STANDARD", "ADVANCED")
            billing_cycle: "monthly" or "yearly"
            credits: Number of credits in the plan
            purchase_date: DateTime of purchase
        """
        try:
            formatted_date = purchase_date.strftime("%d %b %Y")
            cycle_text = "Monthly" if billing_cycle == "monthly" else "Yearly"
            
            title = "🎉 Plan Purchased Successfully"
            body = f"You've purchased the {plan_name} plan ({cycle_text}) with {credits:,} credits on {formatted_date}!"
            
            # Send FCM notification
            FCMNotificationService._send_fcm(
                user=user,
                title=title,
                body=body,
                notification_type=FCMNotificationService.PLAN_PURCHASED,
                data={
                    "plan_name": plan_name,
                    "billing_cycle": billing_cycle,
                    "credits": str(credits),
                    "purchase_date": formatted_date,
                }
            )
            
            # Save in-app notification
            FCMNotificationService._save_in_app_notification(
                user=user,
                title=title,
                body=body,
            )
            
            logger.info(f"🎉 Plan purchase notification sent to {user.email}")
            
        except Exception as e:
            logger.error(f"❌ Error sending plan purchase notification: {str(e)}")
    
    @staticmethod
    def send_seo_analysis_complete_notification(user, project_name, endpoint_count):
        """
        Send notification when SEO analysis is completed for a project
        
        Args:
            user: User instance
            project_name: Name of the project analyzed
            endpoint_count: Number of endpoints analyzed
        """
        try:
            now = timezone.now()
            timestamp = now.strftime("%d %b %Y, %H:%M")
            
            title = "📊 SEO Analysis Complete"
            body = f"SEO analysis for '{project_name}' is complete! {endpoint_count} endpoints analyzed."
            
            # Send FCM notification
            FCMNotificationService._send_fcm(
                user=user,
                title=title,
                body=body,
                notification_type=FCMNotificationService.SEO_ANALYSIS_COMPLETE,
                data={
                    "project_name": project_name,
                    "endpoint_count": str(endpoint_count),
                    "timestamp": timestamp,
                }
            )
            
            # Save in-app notification
            FCMNotificationService._save_in_app_notification(
                user=user,
                title=title,
                body=body,
            )
            
            logger.info(f"📊 SEO analysis completion notification sent to {user.email}")
            
        except Exception as e:
            logger.error(f"❌ Error sending SEO analysis notification: {str(e)}")
    
    @staticmethod
    def send_rank_changed_notification(user, keyword, project_name, old_rank, new_rank):
        """
        Send notification when keyword ranking changes
        
        Args:
            user: User instance
            keyword: The keyword that changed rank
            project_name: Name of the project
            old_rank: Previous rank (e.g., 15)
            new_rank: New rank (e.g., 8)
        """
        try:
            now = timezone.now()
            timestamp = now.strftime("%d %b %Y, %H:%M")
            
            # Determine if rank improved or declined
            if new_rank < old_rank:
                emoji = "📈"
                change_text = f"improved from #{old_rank} to #{new_rank}"
            else:
                emoji = "📉"
                change_text = f"declined from #{old_rank} to #{new_rank}"
            
            title = f"{emoji} Ranking Change Detected"
            body = f"Your keyword '{keyword}' {change_text} for '{project_name}' on {timestamp}"
            
            # Send FCM notification
            FCMNotificationService._send_fcm(
                user=user,
                title=title,
                body=body,
                notification_type=FCMNotificationService.RANK_CHANGED,
                data={
                    "keyword": keyword,
                    "project_name": project_name,
                    "old_rank": str(old_rank),
                    "new_rank": str(new_rank),
                    "timestamp": timestamp,
                }
            )
            
            # Save in-app notification
            FCMNotificationService._save_in_app_notification(
                user=user,
                title=title,
                body=body,
            )
            
            logger.info(f"📈 Rank change notification sent to {user.email}")
            
        except Exception as e:
            logger.error(f"❌ Error sending rank change notification: {str(e)}")
    
    @staticmethod
    def _send_fcm(user, title, body, notification_type, data=None):
        """
        Internal method to send FCM notification to all user's devices
        
        Args:
            user: User instance
            title: Notification title
            body: Notification body
            notification_type: Type of notification
            data: Additional data to send with notification
        """
        try:
            # Get all device tokens for this user
            tokens = DeviceToken.objects.filter(user=user).values_list('token', flat=True)
            
            if not tokens:
                logger.warning(f"⚠️ No device tokens found for user {user.email}")
                return
            
            # Prepare notification data
            notification_data = data or {}
            notification_data["type"] = notification_type
            
            # Send to each device
            for token in tokens:
                try:
                    message = messaging.MulticastMessage(
                        notification=messaging.Notification(
                            title=title,
                            body=body,
                        ),
                        data=notification_data,
                        tokens=[token],
                    )
                    
                    response = messaging.send_multicast(message)
                    
                    if response.failure_count > 0:
                        logger.warning(f"⚠️ Failed to send FCM to token {token[:20]}...")
                        # Optionally delete invalid token
                        DeviceToken.objects.filter(token=token).delete()
                    else:
                        logger.debug(f"✅ FCM sent successfully to {token[:20]}...")
                        
                except Exception as e:
                    logger.error(f"❌ Error sending FCM to token: {str(e)}")
        
        except Exception as e:
            logger.error(f"❌ Error in _send_fcm: {str(e)}")
    
    @staticmethod
    def _save_in_app_notification(user, title, body):
        """
        Save notification to database for display in notification_page
        
        Args:
            user: User instance
            title: Notification title
            body: Notification body
        """
        try:
            InAppNotification.objects.create(
                user=user,
                title=title,
                body=body,
                is_read=False,
            )
            logger.debug(f"✅ In-app notification saved for {user.email}")
        except Exception as e:
            logger.error(f"❌ Error saving in-app notification: {str(e)}")
