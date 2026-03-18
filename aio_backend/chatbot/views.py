from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone

import uuid

from chatbot.services import ChatService
from chatbot.models import ChatMessage, ChatSession


# ======================================================================
# ⭐ SEND MESSAGE (FLUTTER COMPATIBLE)
# ======================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def chat_endpoint(request):
    """
    POST /api/chatbot/chat/

    Request Body:
    {
        "message": string,
        "image_data": string (optional),
        "session_id": string (required)
    }
    """
    try:
        message = request.data.get('message', '').strip()
        image_data = request.data.get('image_data')
        session_id = request.data.get('session_id')

        if not message:
            return Response(
                {'error': 'Message is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # ⭐ Reject request if no session_id received from Flutter
        if not session_id:
            return Response(
                {'error': 'session_id is required from Flutter'},
                status=status.HTTP_400_BAD_REQUEST
            )

        print("🔥 BACKEND RECEIVED session_id =", session_id)

        user_email = getattr(request.user, 'email', f"firebase_{request.user.id}")

        # ⭐ Create OR return existing session (using same session_id)
        session_id = ChatService.create_or_get_session(
            user_email,
            'mobile',
            session_id
        )

        # ⭐ Save user message
        ChatService.save_message(
            session_id,
            'user',
            message,
            image_data=image_data
        )

        # ⭐ Get AI response
        ai_response, suggestions = ChatService.get_ai_response(
            message=message,
            session_id=session_id,
            image_data=image_data
        )

        # ⭐ Save assistant response
        assistant_msg_id = ChatService.save_message(
            session_id,
            'assistant',
            ai_response,
            user_prompt=message
        )

        # ⭐ Get timestamp from saved message
        saved_msg = ChatMessage.objects(message_id=assistant_msg_id).first()
        timestamp_str = (
            saved_msg.timestamp.isoformat()
            if saved_msg and hasattr(saved_msg.timestamp, 'isoformat')
            else ''
        )

        return Response({
            'response': ai_response,
            'session_id': session_id,
            'message_id': assistant_msg_id,
            'timestamp': timestamp_str,
            'show_feedback': True,
            'suggestions': suggestions
        })

    except Exception as e:
        print("🔥 chat_endpoint error:", e)
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ======================================================================
# ⭐ HISTORY (FLUTTER COMPATIBLE)
# ======================================================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def chat_history(request, session_id):
    try:
        print("🔥 HISTORY REQUEST for session_id =", session_id)

        session = ChatSession.objects(session_id=session_id).first()

        if not session:
            return Response({
                'session_id': session_id,
                'chat_history': []
            }, status=status.HTTP_200_OK)

        user_email = getattr(request.user, 'email', f"firebase_{request.user.id}")

        if session.user_email != user_email:
            return Response({
                'session_id': session_id,
                'chat_history': []
            }, status=status.HTTP_200_OK)

        history = ChatService.get_chat_history(session_id)

        formatted_history = []
        for msg in history:
            formatted_history.append({
                "message_id": msg.get('message_id'),
                "role": msg.get('role'),
                "content": msg.get('content'),
                "timestamp": (
                    msg.get('timestamp').isoformat()
                    if hasattr(msg.get('timestamp'), 'isoformat')
                    else str(msg.get('timestamp'))
                ),
                "feedback": msg.get('feedback'),
                "image_data": msg.get('image_data')
            })

        formatted_history.sort(key=lambda x: x["timestamp"])

        return Response({
            'session_id': session_id,
            'chat_history': formatted_history
        })

    except Exception as e:
        print("🔥 chat_history error:", e)
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ======================================================================
# ⭐ SAVE FEEDBACK
# ======================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def save_feedback(request):
    try:
        session_id = request.data.get('session_id')
        message_id = request.data.get('message_id')
        feedback = request.data.get('feedback')

        if not all([session_id, message_id, feedback]):
            return Response(
                {'error': 'Missing fields'},
                status=status.HTTP_400_BAD_REQUEST
            )

        msg = ChatMessage.objects(message_id=message_id).first()
        if not msg:
            return Response(
                {'error': 'Message not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        msg.feedback = feedback
        msg.save()

        return Response({
            'success': True,
            'message': 'Feedback saved',
            'feedback': feedback
        })

    except Exception as e:
        print("🔥 save_feedback error:", e)
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ======================================================================
# ⭐ HEALTH
# ======================================================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def health(request):
    return Response({
        'status': 'healthy',
        'timestamp': timezone.now().isoformat()
    })


# ======================================================================
# ⭐ STATS
# ======================================================================
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def stats(request):
    try:
        return Response({
            'total_sessions': ChatSession.objects.count(),
            'total_messages': ChatMessage.objects.count(),
            'active_sessions': ChatSession.objects(status='active').count(),
        })
    except Exception as e:
        print("🔥 stats error:", e)
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ======================================================================
# ⭐ DELETE CHAT HISTORY
# ======================================================================
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_chat_history(request, session_id=None):
    """
    DELETE /api/chatbot/delete-history/<session_id>/
    DELETE /api/chatbot/delete-history/
    """
    try:
        user_email = getattr(request.user, 'email', f"firebase_{request.user.id}")

        if session_id:
            session = ChatSession.objects(session_id=session_id).first()
            if not session:
                return Response(
                    {'error': 'Session not found'},
                    status=status.HTTP_404_NOT_FOUND
                )

            if session.user_email != user_email:
                return Response(
                    {'error': 'Unauthorized'},
                    status=status.HTTP_403_FORBIDDEN
                )

            ChatMessage.objects(session=session).delete()
            session.delete()

            return Response({
                'success': True,
                'message': f'Session {session_id} deleted successfully'
            })

        sessions = ChatSession.objects(user_email=user_email)
        session_count = sessions.count()

        for session in sessions:
            ChatMessage.objects(session=session).delete()
            session.delete()

        return Response({
            'success': True,
            'message': f'All {session_count} chat sessions deleted successfully'
        })

    except Exception as e:
        print("🔥 delete_chat_history error:", e)
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


# ======================================================================
# ⭐ DIRECT CHAT (DEBUG)
# ======================================================================
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def chat_direct(request):
    try:
        data = request.data
        service = ChatService()
        response, suggestions = service.get_ai_response(
            message=data.get('message'),
            session_id=data.get('session_id'),
            image_data=data.get('image_data')
        )
        return Response({
            'response': response,
            'suggestions': suggestions
        })
    except Exception as e:
        return Response(
            {'error': str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
