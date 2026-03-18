from mongoengine import Document, StringField, DateTimeField, IntField, BooleanField, ReferenceField
from datetime import datetime


class ChatSession(Document):
    session_id = StringField(max_length=255, unique=True, required=True)
    user_email = StringField(max_length=255)
    platform = StringField(max_length=50, default='mobile')
    created_at = DateTimeField(default=datetime.utcnow)
    updated_at = DateTimeField(default=datetime.utcnow)
    status = StringField(max_length=20, default='active')
    message_count = IntField(default=0)
    resolved = BooleanField(default=False)

    meta = {
        'db_alias': 'default',        # ⭐ FIXED
        'collection': 'sessions',
        'indexes': ['session_id', 'user_email']
    }


class ChatMessage(Document):
    message_id = StringField(max_length=255, unique=True, required=True)
    session = ReferenceField(ChatSession, required=True)
    role = StringField(max_length=20, required=True, choices=['user', 'assistant'])
    content = StringField(required=True)
    image_data = StringField()
    user_prompt = StringField()
    timestamp = DateTimeField(default=datetime.utcnow)
    feedback = StringField(max_length=20, choices=['helpful', 'not_helpful'])

    meta = {
        'db_alias': 'default',        # ⭐ FIXED
        'collection': 'messages',
        'indexes': [
            'session',
            'timestamp',
            {'fields': ['session', 'timestamp'], 'name': 'session_time_idx'}
        ]
    }
