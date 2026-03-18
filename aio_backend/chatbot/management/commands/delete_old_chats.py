from django.core.management.base import BaseCommand
from datetime import datetime, timedelta
from chatbot.models import ChatMessage, ChatSession


class Command(BaseCommand):
    help = 'Delete chat history older than 30 days automatically'

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=30,
            help='Number of days to keep (default: 30)',
        )

    def handle(self, *args, **options):
        days = options['days']
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        
        self.stdout.write(f"🔥 Deleting chat messages older than {days} days (before {cutoff_date})")
        
        try:
            # ⭐ Find all messages older than cutoff
            old_messages = ChatMessage.objects(timestamp__lt=cutoff_date)
            message_count = old_messages.count()
            
            # ⭐ Delete old messages
            old_messages.delete()
            
            # ⭐ Find sessions with no messages left
            all_sessions = ChatSession.objects.all()
            deleted_sessions = 0
            
            for session in all_sessions:
                remaining_messages = ChatMessage.objects(session=session).count()
                if remaining_messages == 0:
                    session.delete()
                    deleted_sessions += 1
            
            self.stdout.write(
                self.style.SUCCESS(
                    f'✅ Successfully deleted {message_count} messages and {deleted_sessions} empty sessions'
                )
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error deleting old chats: {str(e)}')
            )
