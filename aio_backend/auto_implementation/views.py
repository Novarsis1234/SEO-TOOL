from rest_framework import viewsets, status
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.db.models import F
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from payments.models import Project
from aio_backend.middleware.firebase_auth import FirebaseAuthentication
from .models import PluginConnection, ImplementationHistory, ImplementationTemplate
from .serializers import (
    PluginConnectionSerializer,
    ImplementationHistorySerializer,
    ImplementationTemplateSerializer,
)
from .wordpress_service import WordPressService, WordPressAPIError

import logging
import requests
logger = logging.getLogger(__name__)




@method_decorator(csrf_exempt, name='dispatch')
class PluginConnectionViewSet(viewsets.ModelViewSet):
    """
    Handles WordPress plugin connection for a project.
    Used by Flutter mobile app.
    """

    queryset = PluginConnection.objects.all()
    serializer_class = PluginConnectionSerializer

    # ✅ VERY IMPORTANT FOR MOBILE APPS
    permission_classes = [AllowAny]
    authentication_classes = []  # 🚫 No Firebase / Session auth

    # --------------------------------------------------
    # CREATE / REGISTER PLUGIN CONNECTION
    # --------------------------------------------------
    def create(self, request, *args, **kwargs):
        project_id = request.data.get('project_id')

        if not project_id:
            return Response(
                {'error': 'project_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        project = get_object_or_404(Project, id=project_id)

        connection, created = PluginConnection.objects.get_or_create(
            project=project,
            defaults={'is_active': True}
        )

        serializer = self.get_serializer(connection)

        return Response(
            {
                'data': serializer.data,
                'is_first_connection': created,
                'message': (
                    'Plugin connected successfully'
                    if created else
                    'Plugin already connected'
                )
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )

    # --------------------------------------------------
    # CHECK CONNECTION STATUS
    # --------------------------------------------------
    @action(detail=False, methods=['get'])
    def check(self, request):
        project_id = request.query_params.get('project_id')

        if not project_id:
            return Response(
                {'error': 'project_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        project = get_object_or_404(Project, id=project_id)
        connection = PluginConnection.objects.filter(
            project=project,
            is_active=True
        ).first()

        if not connection:
            return Response({
                'is_connected': False,
                'project_id': project.id,
                'message': 'No plugin connection found',
            })

        # ✅ IMPORTANT: credentials must exist
        if not connection.site_url or not connection.api_key:
            return Response({
                'is_connected': False,
                'project_id': project.id,
                'message': 'Plugin connection found but credentials are missing',
                'has_incomplete_connection': True,
            })

        connection.last_accessed_at = timezone.now()
        connection.save(update_fields=['last_accessed_at'])

        return Response({
            'is_connected': True,
            'project_id': project.id,
            'site_url': connection.site_url,
            'first_connected_at': connection.first_connected_at,
            'last_accessed_at': connection.last_accessed_at,
            'is_active': connection.is_active,
        })

    # --------------------------------------------------
    # VERIFY WORDPRESS SITE + API KEY
    # --------------------------------------------------
    @action(detail=False, methods=['post'])
    def verify_wordpress(self, request):
        site_url = request.data.get('site_url', '').strip()
        api_key = request.data.get('api_key', '').strip()

        if not site_url or not api_key:
            return Response(
                {
                    'is_valid': False,
                    'error': 'site_url and api_key are required'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            wp = WordPressService(site_url, api_key)
            plugin_status = wp.get_status()

            logger.info(f'✅ WordPress connection verified for {site_url}')

            return Response({
                'is_valid': True,
                'message': 'WordPress connection verified successfully',
                'site_url': site_url,
                'plugin_status': plugin_status,
            })

        except WordPressAPIError as e:
            logger.warning(f'❌ WordPress verification failed: {e.message}')
            return Response(
                {
                    'is_valid': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            logger.error(f'❌ Unexpected error verifying WordPress: {e}')
            return Response(
                {
                    'is_valid': False,
                    'error': f'Connection failed: {str(e)}'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # SAVE WORDPRESS CREDENTIALS (USED BY FLUTTER)
    # --------------------------------------------------
    @action(detail=False, methods=['post'])
    def save_wordpress_credentials(self, request):
        try:
            project_id = request.data.get('project_id')
            site_url = request.data.get('site_url', '').strip()
            api_key = request.data.get('api_key', '').strip()
            site_id = request.data.get('site_id')  # New: Optional site_id

            if not all([project_id, site_url, api_key]):
                return Response(
                    {
                        'success': False,
                        'error': 'project_id, site_url and api_key are required'
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            project = get_object_or_404(Project, id=project_id)

            # Prepare update data
            update_data = {
                'site_url': site_url,
                'api_key': api_key,
                'is_active': True
            }
            
            # Add site_id if provided
            if site_id:
                update_data['site_id'] = int(site_id)

            PluginConnection.objects.update_or_create(
                project=project,
                defaults=update_data
            )

            logger.info(f"✅ WordPress credentials saved for project {project_id}")

            return Response({
                'success': True,
                'message': 'WordPress credentials saved successfully',
                'project_id': project_id,
                'site_url': site_url,
                'site_id': site_id if site_id else 'Not provided',
            })

        except Exception as e:
            logger.error(f"❌ Error saving WordPress credentials: {e}")
            return Response(
                {'success': False, 'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # GET PENDING ACTIONS (CALLED BY WORDPRESS PLUGIN)
    # --------------------------------------------------
    @action(detail=False, methods=['get'], url_path='wp/pending-actions')
    def get_pending_actions(self, request):
        """
        WordPress plugin calls this endpoint to pull pending actions.
        
        Query params:
        - site_id: WordPress blog ID
        
        Headers:
        - X-API-Key: Plugin API key for authentication
        
        Returns:
        - Array of pending ActionQueue entries
        """
        try:
            # Get site_id from query params
            site_id = request.query_params.get('site_id')
            if not site_id:
                logger.warning("❌ Missing site_id in pending-actions request")
                return Response(
                    {'error': 'site_id is required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Convert site_id to int
            try:
                site_id = int(site_id)
            except (ValueError, TypeError):
                logger.warning(f"❌ Invalid site_id format: {site_id}")
                return Response(
                    {'error': 'site_id must be an integer'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Get API key from X-API-Key header
            api_key = request.META.get('HTTP_X_API_KEY')
            if not api_key:
                logger.warning("❌ Missing X-API-Key header in pending-actions request")
                return Response(
                    {'error': 'Invalid API key'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Find PluginConnection by site_id and api_key
            connection = PluginConnection.objects.filter(
                site_id=site_id,
                api_key=api_key,
                is_active=True
            ).first()
            
            if not connection:
                logger.warning(f"❌ Invalid API key or site_id mismatch: site_id={site_id}, api_key={api_key[:10]}...")
                return Response(
                    {'error': 'Invalid API key'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Mark last access time
            connection.save(update_fields=['last_accessed_at'])
            
            logger.info(f"✅ WordPress plugin requested pending actions: site_id={site_id}")
            
            # Get pending actions for this project
            from .models import ActionQueue
            pending_actions = ActionQueue.objects.filter(
                project=connection.project,
                status='pending'
            ).order_by('created_at')[:50]  # Limit to 50 actions
            
            # Mark them as 'processing' to avoid duplicate execution
            pending_actions.update(status='processing')
            
            # Serialize the actions
            actions_data = []
            for action in pending_actions:
                actions_data.append({
                    'id': action.id,
                    'page_id': action.page_id,
                    'action_type': action.action_type,
                    'payload': action.payload,
                })
            
            logger.info(f"✅ Returning {len(actions_data)} pending actions to WordPress plugin")
            
            return Response({
                'success': True,
                'actions': actions_data,
                'count': len(actions_data)
            })
        
        except Exception as e:
            logger.error(f"❌ Error in get_pending_actions: {e}", exc_info=True)
            return Response(
                {'error': 'Internal server error'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # MARK ACTION COMPLETE (CALLED BY WORDPRESS PLUGIN)
    # --------------------------------------------------
    @action(detail=False, methods=['post'], url_path='wp/mark-complete')
    def mark_action_complete(self, request):
        """
        WordPress plugin calls this endpoint to report action completion.
        
        Body:
        {
            "action_id": 123,
            "status": "completed" or "failed",
            "result": {...}  # Optional execution result
        }
        
        Headers:
        - X-API-Key: Plugin API key for authentication
        """
        try:
            # Get API key from X-API-Key header
            api_key = request.META.get('HTTP_X_API_KEY')
            if not api_key:
                logger.warning("❌ Missing X-API-Key header in mark-complete request")
                return Response(
                    {'error': 'Invalid API key'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Verify API key (find any connection with this key)
            connection = PluginConnection.objects.filter(
                api_key=api_key,
                is_active=True
            ).first()
            
            if not connection:
                logger.warning(f"❌ Invalid API key in mark-complete: {api_key[:10]}...")
                return Response(
                    {'error': 'Invalid API key'},
                    status=status.HTTP_401_UNAUTHORIZED
                )
            
            # Get action details from request body
            action_id = request.data.get('action_id')
            status_update = request.data.get('status')  # 'completed' or 'failed'
            result = request.data.get('result', {})
            
            if not action_id or not status_update:
                return Response(
                    {'error': 'action_id and status are required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Update ActionQueue
            from .models import ActionQueue
            from django.utils import timezone
            
            action = ActionQueue.objects.filter(
                id=action_id,
                project=connection.project
            ).first()
            
            if not action:
                logger.warning(f"❌ ActionQueue not found: action_id={action_id}")
                return Response(
                    {'error': 'Action not found'},
                    status=status.HTTP_404_NOT_FOUND
                )
            
            # Update action status
            action.status = status_update
            action.execution_result = result
            action.completed_at = timezone.now()
            action.save()
            
            logger.info(f"✅ Action {action_id} marked as {status_update}")
            
            return Response({
                'success': True,
                'message': f'Action {action_id} marked as {status_update}',
                'action_id': action_id
            })
        
        except Exception as e:
            logger.error(f"❌ Error in mark_action_complete: {e}", exc_info=True)
            return Response(
                {'error': 'Internal server error'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # DEBUG: CHECK PLUGIN CONNECTIONS
    # --------------------------------------------------
    @action(detail=False, methods=['get'], url_path='debug/check-connections')
    def debug_check_connections(self, request):
        """
        Debug endpoint to list all plugin connections
        Useful for troubleshooting API key authentication
        """
        try:
            connections = PluginConnection.objects.all().values(
                'id', 'project_id', 'site_url', 'site_id', 'api_key', 'is_active'
            )
            
            connections_list = []
            for conn in connections:
                connections_list.append({
                    'id': conn['id'],
                    'project_id': conn['project_id'],
                    'site_url': conn['site_url'],
                    'site_id': conn['site_id'],
                    'api_key': f"{conn['api_key'][:20]}..." if conn['api_key'] else None,
                    'is_active': conn['is_active']
                })
            
            logger.info(f"✅ Retrieved {len(connections_list)} plugin connections")
            
            return Response({
                'success': True,
                'connections': connections_list,
                'count': len(connections_list)
            })
        
        except Exception as e:
            logger.error(f"❌ Error fetching connections: {e}", exc_info=True)
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class ImplementationHistoryViewSet(viewsets.ModelViewSet):
    queryset = ImplementationHistory.objects.all()
    serializer_class = ImplementationHistorySerializer

    def get_queryset(self):
        qs = super().get_queryset()
        project_id = self.request.query_params.get('project_id')
        page_id = self.request.query_params.get('page_id')
        endpoint = self.request.query_params.get('endpoint')

        if project_id:
            qs = qs.filter(project_id=project_id)
        if page_id:
            qs = qs.filter(page_id=page_id)
        if endpoint:
            qs = qs.filter(endpoint=endpoint)

        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        history = serializer.save()

        implemented_text = request.data.get('implemented_text')
        if implemented_text:
            project = get_object_or_404(Project, id=request.data['project_id'])

            ImplementationTemplate.objects.update_or_create(
                project=project,
                endpoint=request.data['endpoint'],
                source_text=request.data.get('current_text', ''),
                defaults={
                    'result_text': implemented_text,
                    'success_count': F('success_count') + 1,
                }
            )

        return Response(serializer.data, status=status.HTTP_201_CREATED)




class ImplementationTemplateViewSet(viewsets.ModelViewSet):
    """
    ViewSet to manage implementation templates.
    """
    queryset = ImplementationTemplate.objects.all()
    serializer_class = ImplementationTemplateSerializer

    def get_queryset(self):
        """
        Filter by project_id and/or endpoint
        """
        queryset = super().get_queryset()
        project_id = self.request.query_params.get('project_id')
        endpoint = self.request.query_params.get('endpoint')

        if project_id:
            queryset = queryset.filter(project_id=project_id)
        if endpoint:
            queryset = queryset.filter(endpoint=endpoint)

        return queryset

    @action(detail=False, methods=['get'])
    def by_endpoint(self, request):
        """
        Get templates grouped by endpoint for a project
        """
        project_id = request.query_params.get('project_id')

        if not project_id:
            return Response(
                {'error': 'project_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        templates = ImplementationTemplate.objects.filter(
            project_id=project_id
        ).order_by('endpoint', '-success_count')

        grouped = {}
        for template in templates:
            grouped.setdefault(template.endpoint, []).append(
                self.get_serializer(template).data
            )

        return Response({
            'success': True,
            'project_id': project_id,
            'data': grouped
        })


class SuggestionImplementationViewSet(viewsets.ViewSet):
    """
    ViewSet for implementing SEO suggestions directly on WordPress
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    # ------------------------------------------------------------
    # INTERNAL
    # ------------------------------------------------------------
    def _get_wordpress_service(self, project_id: int):
        project = get_object_or_404(Project, id=project_id)

        try:
            connection = PluginConnection.objects.get(
                project=project,
                is_active=True
            )
        except PluginConnection.DoesNotExist:
            raise WordPressAPIError(
                message="WordPress plugin not connected for this project.",
                error_code="plugin_not_connected"
            )

        if not connection.site_url or not connection.api_key:
            raise WordPressAPIError(
                message="WordPress credentials incomplete.",
                error_code="credentials_incomplete"
            )

        return WordPressService(connection.site_url, connection.api_key), project


    # ------------------------------------------------------------
    # HEALTH CHECK - Test WordPress plugin connectivity
    # ------------------------------------------------------------
    @action(detail=False, methods=['get'], url_path='plugin-health')
    def plugin_health(self, request):
        project_id = request.query_params.get('project_id')

        if not project_id:
            return Response(
                {'error': 'project_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            wp, project = self._get_wordpress_service(project_id)

            status_response = wp.get_status()

            return Response({
                'success': True,
                'plugin_installed': True,
                'plugin_active': True,
                'plugin_status': status_response,
                'rest_api_url': f"{wp.site_url}/wp-json/ai-seo-tool/v1/status"
            })

        except WordPressAPIError as e:
            logger.warning(
                f"❌ Plugin health check failed for project {project_id}: {e.message}"
            )
            return Response({
                'success': False,
                'plugin_installed': False,
                'plugin_active': False,
                'error': e.message,
                'error_code': e.error_code,
                'troubleshooting': [
                    'Check if AI SEO Tool plugin is installed',
                    'Verify plugin is activated',
                    'Verify API key is correct',
                    'Check WordPress REST API access'
                ]
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.error(f"❌ Unexpected error in plugin health check: {str(e)}", exc_info=True)
            return Response({
                'success': False,
                'error': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # ------------------------------------------------------------
    # CHECK EDITABILITY - Check if sections are editable on WordPress
    # ------------------------------------------------------------
    @action(detail=False, methods=['post'], url_path='check-editability')
    def check_editability(self, request):
        """
        Check which sections are editable for a post.
        Args:
            project_id: int
            page_id: int/str
            url: str (optional)
            search_text: str (optional)
        """
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        url = request.data.get('url')
        search_text = request.data.get('search_text')

        if project_id is None or page_id is None:
            return Response(
                {'error': 'project_id and page_id are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            wp, project = self._get_wordpress_service(project_id)
            
            # Resolve page_id to WordPress post_id
            wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            
            logger.info(f"🔍 Checking editability for post_id: {wordpress_post_id}")
            result = wp.check_sections(int(wordpress_post_id), search_text)
            
            return Response(result)

        except WordPressAPIError as e:
            logger.warning(f"❌ Editability check failed for project {project_id}: {e.message}")
            return Response({
                'success': False,
                'error': e.message,
                'error_code': e.error_code
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.error(f"❌ Unexpected error in editability check: {str(e)}", exc_info=True)
            return Response({
                'success': False,
                'error': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    # ============================================================
    # HELPER: Resolve page_id to WordPress post_id
    # ============================================================
    def _resolve_page_id(self, page_id, url, wp, project):
        """
        Resolve any page_id format to a valid WordPress post_id.

        Returns: wordpress_post_id (int > 0) or raises WordPressAPIError

        Logic:
        1. Try to parse page_id as integer - if > 0, use it
        2. If page_id is a string > 10 chars (MongoDB _id), look it up in WebsitePage
        3. If still no valid post_id, try URL resolution
        4. Raise error if resolution fails
        """
        wordpress_post_id = None

        # Step 0: Explicit URL override (frontend may send page_id='url')
        if isinstance(page_id, str) and page_id.lower() == 'url':
            page_id = None

        # Step 1: Try to parse as WordPress post ID (must be positive integer)
        try:
            page_id_int = int(page_id)
            if page_id_int > 0:
                # Validate that this post_id exists in WordPress
                try:
                    wp.check_sections(int(page_id_int))
                    wordpress_post_id = page_id_int
                    logger.info(f":white_check_mark: Using WordPress post_id: {wordpress_post_id}")
                    return wordpress_post_id
                except WordPressAPIError as e:
                    if e.error_code == 'not_found' or e.status_code == 404:
                        logger.warning(f":warning: WordPress post_id {page_id_int} not found, attempting URL resolution...")
                    else:
                        raise
        except (ValueError, TypeError):
            pass

        # Step 2: If looks like MongoDB _id, try to look it up
        if isinstance(page_id, str) and len(str(page_id)) > 10:
            logger.info(f":mag: Detected MongoDB _id: {page_id}")
            try:
                from seo_results.models import WebsitePage
                website_page = WebsitePage.objects.get(id=page_id, project=project)

                # Check if cached
                if website_page.wordpress_post_id and website_page.wordpress_post_id > 0:
                    wordpress_post_id = website_page.wordpress_post_id
                    logger.info(f":white_check_mark: Using cached wordpress_post_id: {wordpress_post_id}")
                    return wordpress_post_id
                # Otherwise resolve from URL
                elif website_page.url:
                    try:
                        resolved = wp.resolve_url(website_page.url)
                        if resolved is None:
                            logger.warning(f":x: Plugin could not resolve MongoDB page URL: {website_page.url}")
                            raise WordPressAPIError(
                                f"Could not resolve page for URL: {website_page.url}",
                                'resolution_failed'
                            )
                        wordpress_post_id = resolved.post_id
                        # Cache it for future use
                        website_page.wordpress_post_id = wordpress_post_id
                        website_page.save()
                        logger.info(f":white_check_mark: Resolved URL to wordpress_post_id: {wordpress_post_id}")
                        return wordpress_post_id
                    except WordPressAPIError as e:
                        logger.warning(f":x: Could not resolve MongoDB page URL: {e.message}")
                        raise
            except WebsitePage.DoesNotExist:
                logger.warning(f":x: WebsitePage not found: {page_id}")
                raise WordPressAPIError(
                    f"WebsitePage not found: {page_id}",
                    'page_not_found'
                )
            except Exception as e:
                if isinstance(e, WordPressAPIError):
                    raise
                logger.warning(f":x: Error looking up WebsitePage: {e}")

        # Step 3: Try URL resolution as fallback
        if url:
            logger.info(f":link: Attempting URL resolution: {url}")
            resolved = wp.resolve_url(url)
            if resolved is not None:
                wordpress_post_id = resolved.post_id
                logger.info(f":white_check_mark: Resolved URL to wordpress_post_id: {wordpress_post_id}")
                return wordpress_post_id
            else:
                logger.warning(f":x: Could not resolve URL: {url}")

        # Step 4: No valid post_id found
        logger.error(f":x: No valid WordPress post_id found for page_id={page_id}, url={url}")
        raise WordPressAPIError(
            'Could not resolve page_id to WordPress post. Please provide a valid WordPress post_id or URL.',
            'no_valid_postid'
        )

    # ============================================================
    # TITLE
    # ============================================================
    @action(detail=False, methods=['post'], url_path='implement-title')
    def implement_title(self, request):
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        suggestion = request.data.get('suggestion')
        url = request.data.get('url')
    
        if project_id is None or page_id is None or not suggestion:
            return Response(
                {'error': 'project_id, page_id and suggestion are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(project_id)
    
            # --------------------------------------------------
            # CRITICAL: Validate & resolve page_id to WordPress post_id
            # --------------------------------------------------
            try:
                wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            except WordPressAPIError as e:
                logger.warning(f"Could not resolve page_id: {e.message}")
                return Response(
                    {'success': False, 'error': e.message},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # ✅ NEW: Check editability before implementation
            editability = wp.check_sections(int(wordpress_post_id))
            if not editability.get('title', True):
                return Response({
                    'success': False,
                    'error': 'SEO Title is not editable on this page.',
                    'reason': editability.get('reason', 'Theme or Page Builder restriction'),
                    'editability': editability
                }, status=status.HTTP_400_BAD_REQUEST)
    
            # --------------------------------------------------
            # Fetch current title (for rollback only)
            # --------------------------------------------------
            original_title = ''
            try:
                current = wp.get_title(int(wordpress_post_id))
                if current:
                    original_title = current
            except Exception as e:
                logger.warning(f"Could not fetch current title: {e}")
    
            logger.info(
                f"🚀 Updating title via plugin | post_id={wordpress_post_id} | title='{suggestion[:60]}'"
            )
    
            # --------------------------------------------------
            # UPDATE TITLE — ONLY VIA PLUGIN
            # --------------------------------------------------
            result = wp.update_title(int(wordpress_post_id), suggestion)
    
            if not result or result.get('success') is not True:
                logger.error(f"Plugin title update failed: {result}")
                return Response(
                    {
                        'success': False,
                        'error': result.get('error', 'Plugin failed to update title')
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
    
            # --------------------------------------------------
            # SAVE HISTORY (source of truth)
            # --------------------------------------------------
            history = ImplementationHistory.objects.create(
                project=project,
                page_id=int(wordpress_post_id),
                endpoint='title',
                suggestion_index=0,
                suggestion_text=suggestion,
                current_text=original_title,
                implemented_text=suggestion,
                implementation_status='success',
                implemented_at=timezone.now(),
                backup_id=result.get('backup_id')
            )
    
            backup_id = history.id
    
            logger.info(f"✅ Title updated successfully | backup_id={backup_id}")
    
            # Clear cache
            try:
                logger.info(f"🧹 Clearing cache for post_id={wordpress_post_id}")
                cache_result = wp.clear_cache(int(wordpress_post_id))
                logger.info(f"✅ Cache cleared: {cache_result}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to clear cache (non-critical): {e}")
    
            return Response({
                'success': True,
                'backup_id': backup_id,
                'history_id': history.id,
                'project_id': project.id
            })
    
        except WordPressAPIError as e:
            logger.error(f"Title implementation failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error(f"Unexpected error in implement_title: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while updating title'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )



    # ============================================================
    # META DESCRIPTION
    # ============================================================
    @action(detail=False, methods=['post'], url_path='implement-meta')
    def implement_meta(self, request):
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        suggestion = request.data.get('suggestion')
        url = request.data.get('url')
    
        if project_id is None or page_id is None or not suggestion:
            return Response(
                {'error': 'project_id, page_id and suggestion are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(project_id)
    
            # --------------------------------------------------
            # CRITICAL: Validate & resolve page_id to WordPress post_id
            # --------------------------------------------------
            try:
                wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            except WordPressAPIError as e:
                logger.warning(f"Could not resolve page_id: {e.message}")
                return Response(
                    {'success': False, 'error': e.message},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # ✅ NEW: Check editability before implementation
            editability = wp.check_sections(int(wordpress_post_id))
            if not editability.get('meta_description', True):
                return Response({
                    'success': False,
                    'error': 'Meta Description is not editable on this page.',
                    'reason': editability.get('reason', 'Theme or Page Builder restriction'),
                    'editability': editability
                }, status=status.HTTP_400_BAD_REQUEST)
    
            # --------------------------------------------------
            # UPDATE META — PLUGIN ONLY
            # --------------------------------------------------
            logger.info(f"🚀 Updating meta via plugin | post_id={wordpress_post_id}")
            result = wp.update_meta(int(wordpress_post_id), suggestion)
    
            if not result or result.get('success') is not True:
                logger.error(f"Plugin meta update failed: {result}")
                return Response(
                    {
                        'success': False,
                        'error': result.get('error', 'Plugin failed to update meta')
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
    
            # --------------------------------------------------
            # SAVE HISTORY
            # --------------------------------------------------
            history = ImplementationHistory.objects.create(
                project=project,
                page_id=int(wordpress_post_id),
                endpoint='meta',
                suggestion_index=0,
                suggestion_text=suggestion,
                current_text='',
                implemented_text=suggestion,
                implementation_status='success',
                implemented_at=timezone.now(),
                backup_id=result.get('backup_id')
            )
    
            backup_id = history.id
    
            logger.info(f"✅ Meta updated successfully | backup_id={backup_id}")
    
            # Clear cache
            try:
                logger.info(f"🧹 Clearing cache for post_id={wordpress_post_id}")
                cache_result = wp.clear_cache(int(wordpress_post_id))
                logger.info(f"✅ Cache cleared: {cache_result}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to clear cache (non-critical): {e}")
    
            return Response({
                'success': True,
                'backup_id': backup_id,
                'history_id': history.id,
                'project_id': project.id
            })
    
        except WordPressAPIError as e:
            logger.error(f"Meta implementation failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error(f"Unexpected error in implement_meta: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while updating meta'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


    # ============================================================
    # H1
    # ============================================================
    @action(detail=False, methods=['post'], url_path='implement-h1')
    def implement_h1(self, request):
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        suggestion = request.data.get('suggestion')
        url = request.data.get('url')
    
        if project_id is None or page_id is None or not suggestion:
            return Response(
                {'error': 'project_id, page_id and suggestion are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(project_id)
    
            # --------------------------------------------------
            # CRITICAL: Validate & resolve page_id to WordPress post_id
            # --------------------------------------------------
            try:
                wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            except WordPressAPIError as e:
                logger.warning(f"Could not resolve page_id: {e.message}")
                return Response(
                    {'success': False, 'error': e.message},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # ✅ NEW: Check editability before implementation
            editability = wp.check_sections(int(wordpress_post_id), suggestion)
            if not editability.get('h1', True) or not editability.get('editable', True):
                return Response({
                    'success': False,
                    'error': 'H1 Heading is not editable on this page.',
                    'reason': editability.get('reason', 'Theme or Page Builder restriction'),
                    'editability': editability
                }, status=status.HTTP_400_BAD_REQUEST)
    
            # --------------------------------------------------
            # UPDATE H1 — PLUGIN ONLY
            # --------------------------------------------------
            logger.info(f"🚀 Updating H1 via plugin | post_id={wordpress_post_id}")
            result = wp.update_h1(int(wordpress_post_id), suggestion)
    
            if not result or result.get('success') is not True:
                logger.error(f"Plugin H1 update failed: {result}")
                return Response(
                    {
                        'success': False,
                        'error': result.get('error', 'Plugin failed to update H1')
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
    
            # --------------------------------------------------
            # SAVE HISTORY
            # --------------------------------------------------
            history = ImplementationHistory.objects.create(
                project=project,
                page_id=int(wordpress_post_id),
                endpoint='h1',
                suggestion_index=0,
                suggestion_text=suggestion,
                current_text='',
                implemented_text=suggestion,
                implementation_status='success',
                implemented_at=timezone.now(),
                backup_id=result.get('backup_id')
            )
    
            backup_id = history.id
    
            logger.info(f"✅ H1 updated successfully | backup_id={backup_id}")
    
            # Clear cache
            try:
                logger.info(f"🧹 Clearing cache for post_id={wordpress_post_id}")
                cache_result = wp.clear_cache(int(wordpress_post_id))
                logger.info(f"✅ Cache cleared: {cache_result}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to clear cache (non-critical): {e}")
    
            return Response({
                'success': True,
                'backup_id': backup_id,
                'history_id': history.id,
                'project_id': project.id
            })
    
        except WordPressAPIError as e:
            logger.error(f"H1 implementation failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error(f"Unexpected error in implement_h1: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while updating H1'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # ============================================================
    # HEADING (H2–H6)
    # ============================================================
    @action(detail=False, methods=['post'], url_path='implement-heading')
    def implement_heading(self, request):
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        tag = request.data.get('tag', 'h2')
        find = request.data.get('find')
        replace = request.data.get('replace')
        url = request.data.get('url')
    
        if project_id is None or page_id is None or not find or not replace:
            return Response(
                {'error': 'project_id, page_id, find and replace are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(project_id)
    
            # --------------------------------------------------
            # CRITICAL: Validate & resolve page_id to WordPress post_id
            # --------------------------------------------------
            try:
                wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            except WordPressAPIError as e:
                logger.warning(f"Could not resolve page_id: {e.message}")
                return Response(
                    {'success': False, 'error': e.message},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # ✅ NEW: Check editability before implementation
            editability = wp.check_sections(int(wordpress_post_id), find)
            if not editability.get('headings', True) or not editability.get('editable', True):
                # Just warn but PROCEED anyway - user might want to force it
                logger.warning(f"⚠️ Editability check warning: {editability.get('reason')} (Proceeding anyway)")
                # We do NOT block here anymore to resolve "not editable" errors being too strict
    
            # --------------------------------------------------
            # PRIMARY STRATEGY — PLUGIN FIND/REPLACE
            # --------------------------------------------------
            logger.info(
                f"🚀 Replacing {tag.upper()} via plugin | post_id={wordpress_post_id} | "
                f"'{find[:40]}' → '{replace[:40]}'"
            )
    
            result = wp.replace_heading(int(wordpress_post_id), tag, find, replace)
    
            # --------------------------------------------------
            # FALLBACK STRATEGIES (PLUGIN ONLY)
            # --------------------------------------------------
            if result.get('replaced_count', 0) == 0:
                logger.info("⚠️ Exact match failed, trying trimmed text")
                trimmed = find.strip()
                if trimmed and trimmed != find:
                    result = wp.replace_heading(int(wordpress_post_id), tag, trimmed, replace)
    
            if result.get('replaced_count', 0) == 0:
                logger.info("⚠️ Trimmed match failed, trying partial text")
                words = find.strip().split()
                if len(words) > 1:
                    partial = ' '.join(words[:min(3, len(words))])
                    result = wp.replace_heading(int(wordpress_post_id), tag, partial, replace)
    
            # --------------------------------------------------
            # FINAL VALIDATION
            # --------------------------------------------------
            replaced_count = result.get('replaced_count', 0)
    
            if replaced_count == 0:
                logger.error(
                    f"❌ Heading replacement failed | tag={tag} | "
                    f"find='{find[:50]}'"
                )
                
                # ✅ NEW: Check editability if replacement failed
                try:
                    editability = wp.check_sections(int(wordpress_post_id), find)
                    reason = editability.get('reason', 'Text mismatch or page builder restriction')
                    logger.info(f"🔍 Editability check reason: {reason}")
                except Exception as e:
                    logger.warning(f"⚠️ Could not check editability: {e}")
                    reason = 'Text mismatch or page builder restriction'

                return Response(
                    {
                        'success': False,
                        'error': 'Heading not found or could not be replaced',
                        'reason': reason
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
    
            # --------------------------------------------------
            # SAVE HISTORY
            # --------------------------------------------------
            history = ImplementationHistory.objects.create(
                project=project,
                page_id=int(wordpress_post_id),
                endpoint='heading',
                suggestion_index=0,
                suggestion_text=f'{tag}: {find[:50]} → {replace[:50]}',
                current_text=find,
                implemented_text=replace,
                implementation_status='success',
                implemented_at=timezone.now(),
                backup_id=result.get('backup_id')
            )
    
            backup_id = history.id
    
            logger.info(
                f"✅ Heading updated successfully | replaced={replaced_count} | "
                f"backup_id={backup_id}"
            )
    
            # Clear cache
            try:
                logger.info(f"🧹 Clearing cache for post_id={wordpress_post_id}")
                cache_result = wp.clear_cache(int(wordpress_post_id))
                logger.info(f"✅ Cache cleared: {cache_result}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to clear cache (non-critical): {e}")
    
            return Response({
                'success': True,
                'backup_id': backup_id,
                'replaced_count': replaced_count,
                'history_id': history.id,
                'project_id': project.id
            })
    
        except WordPressAPIError as e:
            logger.error(f"Heading implementation failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error(f"Unexpected error in implement_heading: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while updating heading'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


    # ============================================================
    # PARAGRAPH
    # ============================================================
    @action(detail=False, methods=['post'], url_path='implement-paragraph')
    def implement_paragraph(self, request):
        project_id = request.data.get('project_id')
        page_id = request.data.get('page_id')
        find = request.data.get('find')  # Should be plain text (current_text)
        replace = request.data.get('replace')  # Should be plain text (new_text)
        url = request.data.get('url')
    
        if project_id is None or page_id is None or not find or not replace:
            return Response(
                {'error': 'project_id, page_id, find and replace are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(project_id)
    
            # --------------------------------------------------
            # CRITICAL: Validate & resolve page_id to WordPress post_id
            # --------------------------------------------------
            try:
                wordpress_post_id = self._resolve_page_id(page_id, url, wp, project)
            except WordPressAPIError as e:
                logger.warning(f"Could not resolve page_id: {e.message}")
                return Response(
                    {'success': False, 'error': e.message},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # --------------------------------------------------
            # NORMALIZE TEXT (Strip HTML from find if present)
            # --------------------------------------------------
            # The find parameter should be plain text, but if HTML is sent,
            # we need to strip it to get the actual text content
            import re
            
            find_text = find.strip()
            
            # If find contains HTML tags, extract the plain text
            if '<' in find_text and '>' in find_text:
                logger.info(f"📝 HTML detected in 'find' parameter, extracting plain text")
                
                # Replace <br> with newlines to preserve text structure during normalization
                text_with_newlines = re.sub(r'<(br|BR)\s*/?>', '\n', find_text)
                # Strip all other HTML tags
                stripped_text = re.sub(r'<[^>]+>', '', text_with_newlines).strip()
                
                # Decode HTML entities
                import html
                find_text = html.unescape(stripped_text)
                
                # Final cleanup: condense multiple spaces/newlines for better matching
                find_text = re.sub(r'\s+', ' ', find_text).strip()
                
                logger.info(f"📝 Extracted normalized plain text: '{find_text[:60]}...'")
            
            # The replace parameter should also be plain text
            replace_text = replace.strip()
            
            # ✅ Check editability before implementation
            editability = wp.check_sections(int(wordpress_post_id), find_text)
            if not editability.get('paragraphs', True) or not editability.get('editable', True):
                logger.warning(f"⚠️ Editability check warning: {editability.get('reason')} (Proceeding anyway)")
                # Proceeding despite warning to avoid false positives blocking updates

            # --------------------------------------------------
            # STRATEGY: PREFER EXACT HTML MATCHING
            # --------------------------------------------------
            # If we have original_html, searching for the exact HTML string 
            # is the safest way to avoid tag nesting/corruption.
            original_html = request.data.get('original_html')
            
            replaced_count = 0
            backup_id_from_result = None

            if original_html:
                logger.info(f"🎨 Attempting exact HTML replacement to preserve structure")
                # We replace the entire original HTML block with the same block but new text
                # We need to extract the tags to build the replacement HTML
                opening_tag_match = re.match(r'^(<[^>]+>)', original_html, re.IGNORECASE | re.DOTALL)
                closing_tag_match = re.search(r'(<\/[^>]+>)\s*$', original_html, re.IGNORECASE | re.DOTALL)
                
                if opening_tag_match and closing_tag_match:
                    opening_tag = opening_tag_match.group(1)
                    closing_tag = closing_tag_match.group(1)
                    replace_html = f"{opening_tag}{replace_text}{closing_tag}"
                    
                    # Try exact HTML search and replace
                    logger.info(f"🔍 Searching for exact HTML: {original_html[:50]}...")
                    result = wp.find_replace(int(wordpress_post_id), [{
                        "find": original_html,
                        "replace": replace_html
                    }])
                    
                    if result.get('replaced_count', 0) > 0:
                        logger.info(f"✅ Exact HTML replacement successful!")
                        replaced_count = result.get('replaced_count')
                        backup_id_from_result = result.get('backup_id')
                    else:
                        logger.info(f"⚠️ Exact HTML match failed, falling back to text matching")
                else:
                    logger.info(f"⚠️ Could not extract tags from original_html, falling back to text matching")

            # --------------------------------------------------
            # FALLBACK: PLAIN TEXT MATCHING (If HTML match failed or unavailable)
            # --------------------------------------------------
            if replaced_count == 0:
                logger.info(f"🚀 Using plain text matching fallback")
                # Use the plugin's paragraph handler which targets tag='p'
                replace_html = replace_text
                result = wp.replace_paragraph(int(wordpress_post_id), find_text, replace_html)
                replaced_count = result.get('replaced_count', 0)
                backup_id_from_result = result.get('backup_id')

                # Even deeper fallback for multi-line paragraphs
                if replaced_count == 0 and len(find_text) > 40:
                    logger.info("⚠️ Trying partial text match (first 50 chars)")
                    partial = find_text[:50]
                    result = wp.replace_paragraph(int(wordpress_post_id), partial, replace_html)
                    replaced_count = result.get('replaced_count', 0)
                    backup_id_from_result = result.get('backup_id')
    
                # --------------------------------------------------
                # FALLBACK 1 — UNTRIMMED TEXT (from original find)
                # --------------------------------------------------
                if replaced_count == 0 and find_text != find.strip():
                    logger.info("⚠️ Exact match failed, trying untrimmed original text")
                    # Try with original find parameter (in case it had extra whitespace)
                    original_find = find.strip()
                    if '<' in original_find and '>' in original_find:
                        original_find = re.sub(r'<[^>]+>', '', original_find).strip()
                    result = wp.replace_paragraph(int(wordpress_post_id), original_find, replace_html)
                    replaced_count = result.get('replaced_count', 0)
                    backup_id_from_result = result.get('backup_id')
        
                # --------------------------------------------------
                # FALLBACK 2 — PARTIAL TEXT (First 50 chars) - This is now covered by the above deeper fallback
                # --------------------------------------------------
                # if replaced_count == 0 and len(find_text) > 30:
                #     partial = find_text[:50]
                #     logger.info(f"⚠️ Trying partial paragraph match: '{partial}'")
                #     result = wp.replace_paragraph(int(wordpress_post_id), partial, replace_html)
                #     replaced_count = result.get('replaced_count', 0)
                #     backup_id_from_result = result.get('backup_id')
        
                # --------------------------------------------------
                # FALLBACK 3 — FIRST SENTENCE
                # --------------------------------------------------
                if replaced_count == 0:
                    sentences = find_text.split('.')
                    if len(sentences) > 1:
                        first_sentence = sentences[0].strip() + '.'
                        if len(first_sentence) > 10:
                            logger.info(f"⚠️ Trying first sentence match: '{first_sentence}'")
                            result = wp.replace_paragraph(
                                int(wordpress_post_id),
                                first_sentence,
                                replace_html
                            )
                            replaced_count = result.get('replaced_count', 0)
                            backup_id_from_result = result.get('backup_id')
    
            # --------------------------------------------------
            # FINAL VALIDATION
            # --------------------------------------------------
            if replaced_count == 0:
                logger.error(f"❌ All replacement strategies failed for post_id={wordpress_post_id}")
                
                # ✅ Check editability if replacement failed
                try:
                    editability = wp.check_sections(int(wordpress_post_id), find_text)
                    reason = editability.get('reason', 'Text mismatch or page builder restriction')
                    logger.info(f"🔍 Editability check reason: {reason}")
                except Exception as e:
                    logger.warning(f"⚠️ Could not check editability: {e}")
                    reason = 'Text mismatch or page builder restriction'

                return Response(
                    {
                        'success': False,
                        'error': 'Paragraph not found or could not be replaced',
                        'reason': reason
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
    
            # --------------------------------------------------
            # SAVE HISTORY (Store plain text values)
            # --------------------------------------------------
            history = ImplementationHistory.objects.create(
                project=project,
                page_id=int(wordpress_post_id),
                endpoint='content',
                suggestion_index=0,
                suggestion_text='Paragraph update',
                current_text=find_text,  # Store plain text
                implemented_text=replace_text,  # Store plain text
                implementation_status='success',
                implemented_at=timezone.now(),
                backup_id=result.get('backup_id')
            )
    
            backup_id = history.id
    
            logger.info(
                f"✅ Paragraph updated successfully | replaced={replaced_count} | "
                f"backup_id={backup_id}"
            )
    
            # --------------------------------------------------
            # CLEAR CACHE
            # --------------------------------------------------
            try:
                logger.info(f"🧹 Clearing cache for post_id={wordpress_post_id}")
                cache_result = wp.clear_cache(int(wordpress_post_id))
                logger.info(f"✅ Cache cleared: {cache_result}")
            except Exception as e:
                logger.warning(f"⚠️ Failed to clear cache (non-critical): {e}")
    
            return Response({
                'success': True,
                'backup_id': backup_id,
                'replaced_count': replaced_count,
                'history_id': history.id,
                'project_id': project.id
            })
    
        except WordPressAPIError as e:
            logger.error(f"Paragraph implementation failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error(f"Unexpected error in implement_paragraph: {e}", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while updating paragraph'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


    # ------------------------------------------------------------
    # ROLLBACK
    # ------------------------------------------------------------
    # ⚠️ CRITICAL: @action decorator is REQUIRED to expose this as REST endpoint
    # Flutter calls: POST /api/auto-implementation/suggestion-implementation/rollback/
    # Without this decorator → 404 Not Found
    @action(detail=False, methods=['post'], url_path='rollback')
    def rollback_implementation(self, request):
        project_id = request.data.get('project_id')
        backup_id = request.data.get('backup_id')

        if not project_id or not backup_id:
            return Response(
                {'error': 'project_id and backup_id are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            wp, project = self._get_wordpress_service(project_id)

            logger.info(f":arrows_counterclockwise: Rollback requested | backup_id={backup_id}")

            history = ImplementationHistory.objects.filter(
                id=int(backup_id),
                project=project
            ).first()

            if not history:
                logger.error(f":x: History not found for backup_id={backup_id}")
                return Response(
                    {'success': False, 'error': 'Backup record not found'},
                    status=status.HTTP_404_NOT_FOUND
                )

            page_id = history.page_id
            endpoint = history.endpoint
            original_text = history.current_text
            implemented_text = history.implemented_text

            rollback_success = False

            logger.info(
                f":clipboard: Rollback details | endpoint={endpoint} | page_id={page_id}"
            )

            # --------------------------------------------------
            # PLUGIN-SUPPORTED ROLLBACK
            # --------------------------------------------------
            if endpoint in ['title', 'meta', 'h1']:
                # Use WordPress backup_id stored in history, not Django history ID
                wordpress_backup_id = history.backup_id

                if not wordpress_backup_id:
                    logger.warning(f":warning: No WordPress backup_id found in history record")
                    rollback_success = False
                else:
                    try:
                        logger.info(f":repeat: Attempting plugin rollback with WordPress backup_id={wordpress_backup_id}")
                        wp.rollback(int(wordpress_backup_id))
                        rollback_success = True
                        logger.info(f":white_check_mark: Plugin rollback succeeded")
                    except Exception as e:
                        logger.warning(f":warning: Plugin rollback failed: {str(e)}")

            # --------------------------------------------------
            # MANUAL ROLLBACK — HEADING
            # --------------------------------------------------
            elif endpoint == 'heading':
                logger.info(":repeat: Manual heading rollback")

                for tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                    result = wp.replace_heading(
                        int(page_id),
                        tag,
                        implemented_text,
                        original_text
                    )
                    if result.get('replaced_count', 0) > 0:
                        rollback_success = True
                        logger.info(f":white_check_mark: Heading rollback success using {tag}")
                        break

            # --------------------------------------------------
            # MANUAL ROLLBACK — PARAGRAPH
            # --------------------------------------------------
            elif endpoint == 'content':
                logger.info(":repeat: Manual paragraph rollback")

                find_text = implemented_text.strip()
                replace_text = original_text.strip()

                result = wp.replace_paragraph(
                    int(page_id),
                    find_text,
                    replace_text
                )

                if result.get('replaced_count', 0) > 0:
                    rollback_success = True
                    logger.info(":white_check_mark: Paragraph rollback success")

            # --------------------------------------------------
            # FINAL VALIDATION
            # --------------------------------------------------
            if not rollback_success:
                logger.error(
                    f":x: Rollback failed | endpoint={endpoint} | page_id={page_id}"
                )
                return Response(
                    {
                        'success': False,
                        'error': 'Rollback failed',
                        'reason': 'Content not found or plugin restriction'
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # --------------------------------------------------
            # UPDATE HISTORY
            # --------------------------------------------------
            history.implementation_status = 'rolled_back'
            history.save(update_fields=['implementation_status'])

            logger.info(f":white_check_mark: Rollback successful | backup_id={backup_id}")

            return Response({
                'success': True,
                'backup_id': backup_id,
                'endpoint': endpoint,
                'page_id': page_id,
                'project_id': project.id
            })

        except WordPressAPIError as e:
            logger.error(f"Rollback failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except Exception as e:
            logger.error("Unexpected rollback error", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error during rollback'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # ------------------------------------------------------------
    # RESOLVE URL (Convert URL to post_id for plugin)
    # ------------------------------------------------------------
    @action(detail=False, methods=['get'], url_path='resolve-url')
    def resolve_url(self, request):
        project_id = request.query_params.get('project_id')
        url = request.query_params.get('url')
    
        if not project_id or not url:
            return Response(
                {'error': 'project_id and url are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(int(project_id))
            logger.info(f"🔎 Resolving URL: {url}")
    
            resolved = wp.resolve_url(url)
    
            # --------------------------------------------------
            # ✅ CRITICAL SAFETY CHECK (NO MORE NoneType CRASH)
            # --------------------------------------------------
            if resolved is None:
                logger.info(f"🏠 URL resolved as homepage or unsupported: {url}")
                return Response(
                    {
                        "success": False,
                        "error": "URL cannot be auto-implemented",
                        "reason": "URL does not map to a WordPress post/page",
                        "is_homepage": True
                    },
                    status=status.HTTP_200_OK   # IMPORTANT: not 500
                )
    
            # --------------------------------------------------
            # ✅ SUCCESS
            # --------------------------------------------------
            logger.info(
                f"✅ URL resolved successfully | post_id={resolved.post_id} | type={resolved.post_type}"
            )
    
            return Response({
                'success': True,
                'post_id': resolved.post_id,
                'post_title': resolved.post_title,
                'post_type': resolved.post_type,
                'permalink': resolved.permalink,
                'project_id': project.id
            })
    
        # --------------------------------------------------
        # EXPECTED WORDPRESS ERRORS
        # --------------------------------------------------
        except WordPressAPIError as e:
            logger.warning(f"❌ URL resolution failed: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        # --------------------------------------------------
        # UNEXPECTED ERRORS (NEVER crash Flutter)
        # --------------------------------------------------
        except Exception as e:
            logger.error(
                f"❌ Unexpected error resolving URL: {str(e)}",
                exc_info=True
            )
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while resolving URL'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )



    # ------------------------------------------------------------
    # GET PAGE PARAGRAPHS (DEBUG / SUPPORT)
    # ------------------------------------------------------------
    @action(detail=False, methods=['get'], url_path='get-page-paragraphs')
    def get_page_paragraphs(self, request):
        project_id = request.query_params.get('project_id')
        post_id = request.query_params.get('post_id')
    
        if not project_id or not post_id:
            return Response(
                {'error': 'project_id and post_id are required'},
                status=status.HTTP_400_BAD_REQUEST
            )
    
        try:
            wp, project = self._get_wordpress_service(int(project_id))
    
            logger.info(f"🧪 Fetching paragraphs via plugin | post_id={post_id}")
    
            paragraphs = wp.get_paragraphs(int(post_id))
    
            if not paragraphs:
                logger.warning(f"⚠️ No paragraphs found for post_id={post_id}")
    
            return Response({
                'success': True,
                'post_id': int(post_id),
                'paragraphs': paragraphs,
                'count': len(paragraphs)
            })
    
        except WordPressAPIError as e:
            logger.warning(f"❌ Failed to fetch paragraphs: {e.message}")
            return Response(
                {
                    'success': False,
                    'error': e.message,
                    'error_code': e.error_code
                },
                status=status.HTTP_400_BAD_REQUEST
            )
    
        except Exception as e:
            logger.error("Unexpected error in get_page_paragraphs", exc_info=True)
            return Response(
                {
                    'success': False,
                    'error': 'Unexpected error while fetching paragraphs'
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # DEBUG: LIST ALL WORDPRESS PAGES (For diagnostics)
    # --------------------------------------------------
    @action(detail=False, methods=['get'], url_path='list-pages')
    def list_pages(self, request):
        """
        List all published pages/posts from WordPress.
        Useful for debugging URL resolution issues.
        """
        project_id = request.query_params.get('project_id')
        
        if not project_id:
            return Response(
                {'error': 'project_id is required'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            wp, project = self._get_wordpress_service(int(project_id))
            
            logger.info(f"📋 Fetching all pages from WordPress for project {project_id}")
            
            # Get all published pages
            pages_response = requests.get(
                f"{wp.site_url}/wp-json/wp/v2/pages",
                params={"per_page": 100, "status": "publish"},
                headers=wp.headers,
                timeout=wp.timeout
            )
            
            pages_data = []
            if pages_response.status_code == 200:
                for page in pages_response.json():
                    pages_data.append({
                        'id': page.get('id'),
                        'title': page.get('title', {}).get('rendered', ''),
                        'slug': page.get('slug', ''),
                        'url': page.get('link', ''),
                        'status': page.get('status', ''),
                    })
                logger.info(f"✅ Found {len(pages_data)} published pages")
            else:
                logger.warning(f"⚠️ Failed to fetch pages: {pages_response.status_code}")
            
            return Response({
                'success': True,
                'pages': pages_data,
                'count': len(pages_data),
                'site_url': wp.site_url
            })
        
        except Exception as e:
            logger.error(f"Error fetching pages: {e}", exc_info=True)
            return Response(
                {'success': False, 'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    # --------------------------------------------------
    # DEBUG: CHECK PLUGIN CONNECTIONS
    # --------------------------------------------------
    @action(detail=False, methods=['get'], url_path='debug/check-connections')
    def debug_check_connections(self, request):
        """
        Debug endpoint to list all plugin connections
        """
        try:
            connections = PluginConnection.objects.all().values(
                'id', 'project_id', 'site_url', 'site_id', 'api_key', 'is_active'
            )
            
            connections_list = []
            for conn in connections:
                connections_list.append({
                    'id': conn['id'],
                    'project_id': conn['project_id'],
                    'site_url': conn['site_url'],
                    'site_id': conn['site_id'],
                    'api_key': f"{conn['api_key'][:20]}..." if conn['api_key'] else None,
                    'is_active': conn['is_active']
                })
            
            return Response({
                'success': True,
                'connections': connections_list,
                'count': len(connections_list)
            })
        
        except Exception as e:
            logger.error(f"Error fetching connections: {e}", exc_info=True)
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )