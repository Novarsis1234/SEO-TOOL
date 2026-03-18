"""
Django management command for checking SEO keyword rankings periodically.
Designed to be run via cron (e.g., every 15 minutes).

Usage:
    python manage.py check_seo_ranks              # Check all active projects
    python manage.py check_seo_ranks --project 5  # Check specific project
    python manage.py check_seo_ranks --test       # Test mode (no DB writes)
    python manage.py check_seo_ranks --verbose    # Verbose console output
"""

import logging
import time
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime
from payments.models import Project, KeywordRanking
from payments.views import fetch_serp_rank, send_in_app_and_fcm

logger = logging.getLogger(__name__)


class SEORankChecker:
    """Helper class for checking SEO keyword rankings."""
    
    def __init__(self, test_mode=False, verbose=False):
        self.test_mode = test_mode
        self.verbose = verbose
        self.total_checked = 0
        self.total_improved = 0
        self.total_declined = 0
        self.total_errors = 0
    
    def log(self, message):
        """Log message to both logger and optionally to console."""
        logger.info(message)
        if self.verbose:
            self.stdout.write(message)
    
    def set_stdout(self, stdout):
        """Set stdout for console output."""
        self.stdout = stdout
    
    def get_projects_to_check(self, project_id=None):
        """
        Get list of projects that need rank checking.
        Filters by: active=True, has keywords, and has associated user.
        """
        projects = Project.objects.filter(active=True)
        
        if project_id:
            projects = projects.filter(id=project_id)
        
        # Only include projects that have keywords
        projects = projects.exclude(keyword__isnull=True).exclude(keyword__exact='')
        
        return projects.select_related('user')
    
    def check_project_rankings(self, project):
        """
        Check rankings for all keywords in a project.
        Returns dict with statistics.
        """
        if not project.keyword:
            self.log(f"⚠️  Project {project.id} ({project.domain_name}) has no keyword")
            return {'errors': 1}
        
        stats = {
            'checked': 0,
            'improved': 0,
            'declined': 0,
            'errors': 0,
            'changes': []
        }
        
        try:
            # Fetch current rank from SERP API
            rank_data = fetch_serp_rank(
                keyword=project.keyword,
                domain=project.domain_name,
                location='US',
                language='en'
            )
            
            if not rank_data:
                self.log(f"❌ Failed to fetch rank for {project.domain_name} - {project.keyword}")
                stats['errors'] += 1
                return stats
            
            current_rank = rank_data.get('rank')
            current_url = rank_data.get('url')
            current_title = rank_data.get('title')
            current_description = rank_data.get('description')
            
            # Get previous ranking
            previous_ranking = KeywordRanking.get_latest_ranking(project.id, project.keyword)
            
            # Determine rank change
            rank_change = None
            if previous_ranking and previous_ranking.rank is not None:
                if current_rank is None:
                    rank_change = 'DOWN'  # Was ranked, now unranked
                elif current_rank < previous_ranking.rank:
                    rank_change = 'UP'  # Improved (lower rank number)
                elif current_rank > previous_ranking.rank:
                    rank_change = 'DOWN'  # Declined (higher rank number)
                else:
                    rank_change = 'UNCHANGED'
            elif current_rank is not None:
                rank_change = 'UP'  # First time ranked
            
            # Save ranking record
            if not self.test_mode:
                ranking = KeywordRanking.objects.create(
                    project=project,
                    keyword=project.keyword,
                    rank=current_rank,
                    rank_change=rank_change,
                    location='US',
                    language='English',
                    url=current_url,
                    title=current_title,
                    description=current_description,
                )
            
            # Log change
            if rank_change in ['UP', 'DOWN']:
                change_text = f"{'📈 UP' if rank_change == 'UP' else '📉 DOWN'}"
                self.log(f"{change_text} {project.domain_name} - {project.keyword}: "
                        f"{current_rank or 'Unranked'}")
                
                # Send notification
                if not self.test_mode:
                    self.send_notifications(project, project.keyword, rank_change, current_rank)
                
                stats[rank_change.lower()] += 1
                stats['changes'].append({
                    'keyword': project.keyword,
                    'change': rank_change,
                    'rank': current_rank
                })
            else:
                self.log(f"✅ {project.domain_name} - {project.keyword}: "
                        f"{current_rank or 'Unranked'} (no change)")
            
            # Update project's last rank
            if not self.test_mode:
                project.last_rank = current_rank
                project.save(update_fields=['last_rank'])
            
            stats['checked'] += 1
            
        except Exception as e:
            self.log(f"❌ Error checking {project.domain_name}: {str(e)}")
            stats['errors'] += 1
        
        # Rate limiting - delay between API calls
        time.sleep(2)
        
        return stats
    
    def send_notifications(self, project, keyword, rank_change, rank):
        """Send in-app and FCM notifications for rank changes."""
        try:
            change_text = "improved" if rank_change == "UP" else "declined"
            rank_text = f"#{rank}" if rank else "unranked"
            
            message = f"Keyword '{keyword}' {change_text} to {rank_text} on {project.domain_name}"
            
            send_in_app_and_fcm(
                user=project.user,
                title="Keyword Ranking Update",
                message=message,
                notification_type="rank_change"
            )
        except Exception as e:
            self.log(f"⚠️  Failed to send notification: {str(e)}")
    
    def run(self, project_id=None):
        """Main execution method."""
        start_time = datetime.now()
        
        self.log(f"🚀 Starting SEO rank check at {start_time}")
        if self.test_mode:
            self.log("⚠️  TEST MODE - No database changes will be made")
        
        # Get projects to check
        projects = self.get_projects_to_check(project_id)
        project_count = projects.count()
        
        if project_count == 0:
            self.log("⚠️  No active projects with keywords found")
            return
        
        self.log(f"📊 Checking {project_count} project(s)...")
        
        # Check each project
        for project in projects:
            stats = self.check_project_rankings(project)
            self.total_checked += stats.get('checked', 0)
            self.total_improved += stats.get('improved', 0)
            self.total_declined += stats.get('declined', 0)
            self.total_errors += stats.get('errors', 0)
        
        # Summary
        duration = (datetime.now() - start_time).total_seconds()
        self.log("=" * 60)
        self.log(f"✅ Rank check completed in {duration:.1f}s")
        self.log(f"   Checked: {self.total_checked}")
        self.log(f"   Improved: 📈 {self.total_improved}")
        self.log(f"   Declined: 📉 {self.total_declined}")
        self.log(f"   Errors: ❌ {self.total_errors}")
        self.log("=" * 60)


class Command(BaseCommand):
    help = "Check SEO keyword rankings for active projects (cron-ready)"
    
    def add_arguments(self, parser):
        parser.add_argument(
            '--project',
            type=int,
            help='Check specific project by ID'
        )
        parser.add_argument(
            '--test',
            action='store_true',
            help='Test mode (no database changes)'
        )
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Verbose console output'
        )
    
    def handle(self, *args, **options):
        try:
            checker = SEORankChecker(
                test_mode=options.get('test', False),
                verbose=options.get('verbose', False)
            )
            checker.set_stdout(self.stdout)
            checker.run(project_id=options.get('project'))
            
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Fatal error: {str(e)}")
            )
            logger.exception("Fatal error in check_seo_ranks command")
