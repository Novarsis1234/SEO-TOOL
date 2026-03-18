from django.test import TestCase
from rest_framework.test import APITestCase
from rest_framework import status
from .models import PluginConnection, ImplementationHistory


class PluginConnectionAPITests(APITestCase):
    """Test cases for Plugin Connection API"""
    
    def test_create_plugin_connection(self):
        """Test creating a new plugin connection"""
        response = self.client.post(
            '/api/auto-implementation/plugin-connection/',
            {'project_id': 123},
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data['is_first_connection'])
    
    def test_check_plugin_connection(self):
        """Test checking if plugin is connected"""
        # Create a connection first
        PluginConnection.objects.create(project_id=456)
        
        response = self.client.get(
            '/api/auto-implementation/plugin-connection/check/?project_id=456'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['is_connected'])
    
    def test_check_non_existing_connection(self):
        """Test checking for non-existing connection"""
        response = self.client.get(
            '/api/auto-implementation/plugin-connection/check/?project_id=999'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data['is_connected'])


class ImplementationHistoryAPITests(APITestCase):
    """Test cases for Implementation History API"""
    
    def setUp(self):
        """Set up test data"""
        self.history = ImplementationHistory.objects.create(
            project_id=123,
            page_id='page_456',
            endpoint='meta',
            suggestion_index=0,
            suggestion_text='Optimized meta description',
            current_text='Old meta description',
            implementation_status='pending'
        )
    
    def test_create_implementation_history(self):
        """Test creating implementation history"""
        response = self.client.post(
            '/api/auto-implementation/history/',
            {
                'project_id': 123,
                'page_id': 'page_789',
                'endpoint': 'title',
                'suggestion_index': 0,
                'suggestion_text': 'New title',
                'current_text': 'Old title',
                'implementation_status': 'success',
                'implemented_text': 'New title'
            },
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
    
    def test_get_implementation_history(self):
        """Test retrieving implementation history"""
        response = self.client.get(
            '/api/auto-implementation/history/?project_id=123'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
    
    def test_mark_implementation_success(self):
        """Test marking implementation as successful"""
        response = self.client.patch(
            f'/api/auto-implementation/history/{self.history.id}/mark_success/',
            format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['implementation_status'], 'success')
