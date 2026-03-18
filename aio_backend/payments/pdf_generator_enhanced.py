# payments/pdf_generator_enhanced.py
"""
Enhanced PDF Report Generator using PDFScoreFetcher

Generates professional PDF reports with:
- All domain-level scores (6 endpoints)
- All page-level scores (8 endpoints)
- Scores directly from MongoDB (matching Flutter UI)
- Proper error handling and fallback mechanisms
"""

import os
import logging
from datetime import datetime
from django.conf import settings
from django.utils import timezone
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor

from payments.models import Project, UserPlan, ReportSettings
from payments.pdf_score_fetcher import PDFScoreFetcher
from seo_results.services import SeoScoreCalculator

logger = logging.getLogger(__name__)


class EnhancedPDFGenerator:
    """Generates enhanced PDF reports with scores from PDFScoreFetcher"""
    
    DOMAIN_ENDPOINTS = [
        ("Technical Audit", "technical_audit"),
        ("Domain Authority", "domain_authority"),
        ("Backlink Overview", "backlink_overview"),
        ("Website Traffic", "website_traffic"),
        ("SERP Data", "serp_data"),
        ("Robots.txt", "robots_txt"),
    ]
    
    PAGE_ENDPOINTS = [
        ("SEO Content Analysis", "seo_content_analysis"),
        ("Readability Score", "readability_score"),
        ("Canonical", "canonical"),
        ("Headings", "headings"),
        ("Helpful Content", "helpful_content"),
        ("Keyword Suggestions", "keyword_suggestions"),
        ("Keyword Density", "keyword_density"),
        ("PWA Audit", "pwa_audit"),
        ("Image Analysis", "image_analysis"),
        ("Meta Description", "meta_description"),
        ("Word Count", "word_count"),
        ("Internal Links", "internal_links"),
        ("Title Tag", "title_tag"),
    ]
    
    @staticmethod
    def generate(user, frequency=None):
        """
        Generate an enhanced PDF report with all scores
        
        Args:
            user: Django user object
            frequency: Report frequency (Daily, Weekly, Monthly)
        
        Returns:
            Path to generated PDF file
        """
        # Get frequency from user settings if not provided
        if not frequency:
            try:
                rs = ReportSettings.objects.get(user=user)
                frequency = rs.report_frequency
            except:
                frequency = "Weekly"
        
        # Create output directory
        os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
        
        # Generate filename with timestamp
        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(settings.MEDIA_ROOT, f"{user.username}_seo_report_{timestamp}.pdf")
        
        # Create PDF document
        doc = SimpleDocTemplate(
            out_path,
            pagesize=A4,
            leftMargin=0.5*inch,
            rightMargin=0.5*inch,
            topMargin=0.75*inch,
            bottomMargin=0.75*inch,
            title="SEO Performance Report"
        )
        
        # Create styles
        styles = getSampleStyleSheet()
        
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=HexColor("#008300"),
            spaceAfter=6,
            alignment=1,
            fontName='Helvetica-Bold'
        )
        
        section_style = ParagraphStyle(
            'SectionHeader',
            parent=styles['Heading2'],
            fontSize=13,
            textColor=HexColor("#008300"),
            spaceAfter=10,
            spaceBefore=15,
            fontName='Helvetica-Bold'
        )
        
        normal_style = ParagraphStyle(
            'CustomNormal',
            parent=styles['Normal'],
            fontSize=9,
            leading=12,
            textColor=HexColor("#333333")
        )
        
        small_style = ParagraphStyle(
            'Small',
            parent=styles['Normal'],
            fontSize=8,
            leading=10,
            textColor=HexColor("#555555")
        )
        
        # Build content
        story = []
        
        # =====================================================================
        # PAGE 1: HEADER
        # =====================================================================
        story.append(Spacer(1, 0.2*inch))
        story.append(Paragraph("SEO UP RANK", title_style))
        story.append(Paragraph("COMPREHENSIVE SEO PERFORMANCE REPORT", 
            ParagraphStyle('Subtitle', parent=styles['Heading2'], fontSize=14, textColor=HexColor("#333333"), spaceAfter=20, alignment=1, fontName='Helvetica-Bold')))
        story.append(Spacer(1, 0.1*inch))
        
        # Horizontal line
        line_table = Table([['']],  colWidths=[7.5*inch])
        line_table.setStyle(TableStyle([
            ('LINEABOVE', (0, 0), (-1, 0), 2, HexColor("#008300")),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(line_table)
        story.append(Spacer(1, 0.15*inch))
        
        # Report metadata
        metadata_data = [
            ["Generated For:", user.email],
            ["Report Frequency:", f"{frequency}"],
            ["Report Generated:", f"{timezone.now().strftime('%d %B %Y | %I:%M %p')} IST"],
        ]
        
        metadata_table = Table(metadata_data, colWidths=[1.5*inch, 5.5*inch])
        metadata_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('TEXTCOLOR', (0, 0), (0, -1), HexColor("#008300")),
            ('TEXTCOLOR', (1, 0), (-1, -1), HexColor("#333333")),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(metadata_table)
        story.append(Spacer(1, 0.2*inch))
        
        # =====================================================================
        # YOUR PLAN DETAILS
        # =====================================================================
        story.append(Paragraph("📋 Your Plan Details", 
            ParagraphStyle('SectionHeader', parent=styles['Heading2'], fontSize=13, textColor=HexColor("#008300"), 
                          spaceAfter=10, spaceBefore=0, fontName='Helvetica-Bold')))
        
        # Get user's active plan
        try:
            active_plan = UserPlan.objects.filter(user=user, active=True).latest("purchase_date")
            plan_data = [
                ["Plan Name", active_plan.plan_name],
                ["Billing Cycle", f"{active_plan.billing_cycle} days"],
                ["Purchase Date", active_plan.purchase_date.strftime('%d %B %Y')],
                ["Expiry Date", active_plan.expiry_date.strftime('%d %B %Y')],
                ["Credits Allowed", f"{active_plan.credits_allowed:,}"],
                ["Credits Used", f"{active_plan.credits_used:,}"],
                ["Credits Remaining", f"{active_plan.credits_allowed - active_plan.credits_used:,}"],
                ["Status", "Active ✅"],
            ]
            
            plan_table = Table(plan_data, colWidths=[2.5*inch, 4.5*inch])
            plan_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (0, -1), HexColor("#D4EDDA")),
                ('BACKGROUND', (1, 0), (-1, -1), HexColor("#FFFFFF")),
                ('TEXTCOLOR', (0, 0), (-1, -1), HexColor("#333333")),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#CCCCCC")),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ]))
            story.append(plan_table)
        except UserPlan.DoesNotExist:
            story.append(Paragraph("<font color='#FF6B6B'><b>No active plan found.</b> Please purchase a plan to continue.</font>", normal_style))
        
        story.append(Spacer(1, 0.3*inch))
        
        # =====================================================================
        # PAGE 2+: PROJECT SCORES
        # =====================================================================
        
        # Get all projects for user
        projects = Project.objects.filter(user=user).order_by('-created_at')
        
        if not projects.exists():
            story.append(Paragraph("No projects found", section_style))
            doc.build(story)
            logger.warning(f"No projects found for user {user.email}")
            return out_path
        
        logger.info(f"📊 Generating PDF with {projects.count()} projects")
        
        for project in projects:
            story.append(PageBreak())
            
            # Project header
            story.append(Paragraph(f"🌐 Project Dashboard: {project.domain_name}", section_style))
            story.append(Paragraph(f"<b>Domain URL:</b> {project.domain_url}", normal_style))
            story.append(Spacer(1, 0.15*inch))
            
            # =====================================================================
            # DOMAIN ANALYSIS DETAILS (FIXED: 6 Endpoints)
            # =====================================================================
            story.append(Paragraph("🌐 Domain Analysis Details", 
                ParagraphStyle('Subsection', parent=styles['Heading3'], fontSize=11, textColor=HexColor("#008300"), spaceAfter=8, fontName='Helvetica-Bold')))
            
            domain_scores = PDFScoreFetcher.get_domain_scores(project.id)
            domain_details_data = [["SEO Check", "Score & Rating"]]
            
            for label, key in self.DOMAIN_ENDPOINTS:
                score_str = domain_scores.get(key, "N/A")
                domain_details_data.append([label, score_str])
            
            domain_details_table = Table(domain_details_data, colWidths=[3.5*inch, 3.5*inch])
            domain_details_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), HexColor("#008300")),
                ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 9),
                ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
                ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
                ('TOPPADDING', (0, 0), (-1, -1), 10),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
                ('LEFTPADDING', (0, 0), (-1, -1), 10),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
            ]))
            story.append(domain_details_table)
            story.append(Spacer(1, 0.3*inch))
            
            # =====================================================================
            # ANALYZED PAGES OVERVIEW
            # =====================================================================
            story.append(Paragraph("📄 Pages Performance Summary", 
                ParagraphStyle('Subsection', parent=styles['Heading3'], fontSize=11, textColor=HexColor("#008300"), spaceAfter=8, fontName='Helvetica-Bold')))
            
            pages_with_scores = PDFScoreFetcher.get_analyzed_pages_with_scores(project.id)
            
            if not pages_with_scores:
                story.append(Paragraph("<font color='#FF6B6B'><b>Note:</b> No analyzed pages found.</font>", normal_style))
            else:
                pages_table_data = [["Page Name / URL", "Overall SEO Score"]]
                for p in pages_with_scores:
                    display_name = p['title'] if p['title'] and p['title'] != 'Untitled' else p['url']
                    if len(display_name) > 85: display_name = display_name[:82] + "..."
                    scores_label = SeoScoreCalculator.get_score_label(p['score'])
                    pages_table_data.append([display_name, f"{p['score']}/100 ({scores_label})"])
                
                pages_table = Table(pages_table_data, colWidths=[5.0*inch, 2.0*inch])
                pages_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor("#008300")),
                    ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                    ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
                    ('TOPPADDING', (0, 0), (-1, -1), 10),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
                ]))
                story.append(pages_table)
                
                # =====================================================================
                # DETAILED PAGE AUDIT (NEW: 13 Endpoints per Page)
                # =====================================================================
                for page_info in pages_with_scores[:5]:  # Limit to top 5 pages for report length
                    story.append(PageBreak())
                    story.append(Paragraph(f"🔍 Detailed Audit: {page_info['title']}", section_style))
                    story.append(Paragraph(f"<b>Page URL:</b> {page_info['url']}", small_style))
                    story.append(Paragraph(f"<b>Overall Score:</b> {page_info['score']}/100", ParagraphStyle('Score', parent=normal_style, textColor=HexColor("#008300"), fontName='Helvetica-Bold')))
                    story.append(Spacer(1, 0.15*inch))
                    
                    # Fetch detailed scores for this specific page
                    # Note: Using URL to match but would be better to have page_id record if possible
                    from payments.mongodb_models import PageLevelSEOResult
                    page_result = PageLevelSEOResult.objects(project_id=project.id, url=page_info['url']).order_by('-created_at').first()
                    
                    if page_result:
                        page_audit_data = [["SEO Metric", "Result Score"]]
                        for label, key in self.PAGE_ENDPOINTS:
                            val = getattr(page_result, key, None)
                            if val:
                                if hasattr(val, 'to_mongo'): val = val.to_mongo()
                                score = SeoScoreCalculator.calculate_score(key, val)
                                label_status = SeoScoreCalculator.get_score_label(score)
                                score_str = f"{score}/100 ({label_status})"
                            else:
                                score_str = "Not analyzed"
                            page_audit_data.append([label, score_str])
                        
                        audit_table = Table(page_audit_data, colWidths=[3.5*inch, 3.5*inch])
                        audit_table.setStyle(TableStyle([
                            ('BACKGROUND', (0, 0), (-1, 0), HexColor("#008300")),
                            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
                            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                            ('FONTSIZE', (0, 0), (-1, 0), 9),
                            ('BACKGROUND', (0, 1), (-1, -1), HexColor("#FFFFFF")),
                            ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#EEEEEE")),
                            ('TOPPADDING', (0, 0), (-1, -1), 8),
                            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                            ('LEFTPADDING', (0, 0), (-1, -1), 10),
                            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F9F9F9"), HexColor("#FFFFFF")]),
                        ]))
                        story.append(audit_table)
                    else:
                        story.append(Paragraph("Detailed data not available for this page.", small_style))
        
        # =====================================================================
        # FINAL PAGE: FOOTER
        # =====================================================================
        story.append(PageBreak())
        story.append(Paragraph("📜 Report Info", section_style))
        
        footer_text = """
        <b>Generated by:</b><br/>
        SEO UP RANK - Comprehensive SEO Analysis Platform<br/>
        <br/>
        <b>Frequency:</b> {}<br/>
        <b>Generated:</b> {}<br/>
        """.format(frequency, timezone.now().strftime('%d %B %Y at %I:%M %p IST'))
        
        story.append(Paragraph(footer_text, small_style))
        
        # Build PDF
        doc.build(story)
        
        logger.info(f"✅ PDF report generated: {out_path}")
        return out_path
