# payments/utils.py

import os
import html
import json
import requests
import logging
from datetime import datetime
from typing import Any, List, Dict

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

# ---------- ReportLab (PDF) ----------
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, 
    KeepTogether, Image, PageTemplate, Frame, BaseDocTemplate
)
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas as canvas_module

# ---------- Excel ----------
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

from .data_collector import collect_full_seo_data
from .models import UserPlan
from .scoring_service import ScoringService
from .pdf_score_fetcher import PDFScoreFetcher
from seo_results.services import SeoScoreCalculator, DomainScoreCalculator

# ============================================================
# API CONSTANTS
# ============================================================
SEO_REVIEW_API_KEY = os.getenv("SEO_REVIEW_API_KEY")
BASE_V1 = "https://api.seoreviewtools.com"
BASE_V2 = "https://api.seoreviewtools.com/v2"

# ============================================================
# ALLOWED SEO KEYS
# ============================================================
ALLOWED_KEYS = {
    "seo_content_analysis", "technical_audit", "authority_score",
    "backlink_overview", "internal_links", "canonical",
    "meta_description", "headings", "title_tag", "word_count",
    "pwa_audit", "backlinks", "lost_backlinks",
    "keyword_suggestions", "keyword_ideas", "related_keyword",
    "content_writer", "news_discover",
}

# ============================================================
# LOCATION MAPPING - Convert country codes to full names for SERP API
# ============================================================
LOCATION_MAPPING = {
    "US": "United States",
    "GB": "United Kingdom",
    "CA": "Canada",
    "AU": "Australia",
    "DE": "Germany",
    "FR": "France",
    "IT": "Italy",
    "ES": "Spain",
    "NL": "Netherlands",
    "SE": "Sweden",
    "CH": "Switzerland",
    "AT": "Austria",
    "BE": "Belgium",
    "DK": "Denmark",
    "FI": "Finland",
    "IE": "Ireland",
    "NO": "Norway",
    "PL": "Poland",
    "JP": "Japan",
    "CN": "China",
    "IN": "India",
    "BR": "Brazil",
    "MX": "Mexico",
    "AR": "Argentina",
    "ZA": "South Africa",
    "SG": "Singapore",
    "NZ": "New Zealand",
    "KR": "South Korea",
    "TW": "Taiwan",
    "MY": "Malaysia",
    "TH": "Thailand",
    "ID": "Indonesia",
    "PH": "Philippines",
    "VN": "Vietnam",
    "RU": "Russia",
    "UA": "Ukraine",
    "TR": "Turkey",
    "AE": "United Arab Emirates",
    "SA": "Saudi Arabia",
    "EG": "Egypt",
    "NG": "Nigeria",
    "PK": "Pakistan",
}

def get_location_name(location_code: str) -> str:
    """
    Convert location code (e.g., 'US') to full location name (e.g., 'United States').
    Falls back to the input if code is not found.
    
    Args:
        location_code: Country code like 'US', 'GB', etc. or already a full name
        
    Returns:
        Full location name suitable for SERP API
    """
    if not location_code:
        return "United States"  # Default fallback
    
    # Check if it's already a full name (contains space or is longer than 2 chars)
    if len(location_code) > 2 or ' ' in location_code:
        return location_code
    
    # Convert code to full name
    return LOCATION_MAPPING.get(location_code.upper(), location_code)


# ============================================================
# Helpers
# ============================================================
def _fmt_dt(v: datetime) -> str:
    return v.astimezone().strftime("%Y-%m-%d %H:%M") if getattr(v, "tzinfo", None) else v.strftime("%Y-%m-%d %H:%M")


def _to_compact_str(value: Any, max_len: int = 2000) -> str:
    if isinstance(value, datetime):
        s = _fmt_dt(value)
    elif isinstance(value, dict):
        s = " • ".join([f"{k}: {v}" for k, v in value.items()])
    elif isinstance(value, list):
        s = " • ".join(str(x) for x in value)
    else:
        s = str(value)

    s = s.replace("\n", " ").strip()
    return s[:max_len] + " …(trimmed)" if len(s) > max_len else s


def _to_compact_plain(value: Any, max_len: int = 4000) -> str:
    if isinstance(value, datetime):
        s = _fmt_dt(value)
    elif isinstance(value, dict):
        s = " • ".join([f"{k}: {v}" for k, v in value.items()])
    elif isinstance(value, list):
        s = " • ".join(str(x) for x in value)
    else:
        s = str(value)

    s = s.replace("\n", " ").strip()
    return s[:max_len] + " …(trimmed)" if len(s) > max_len else s


# ============================================================
# PDF REPORT
# ============================================================
def generate_pdf_report(user, frequency=None):
    """
    Generate a professional, multi-page SEO performance report in PDF format.
    
    Features:
    - Automatic pagination
    - Professional styling
    - Clean table layouts
    - Proper spacing
    - Page headers and footers
    - Handles 3-4+ pages gracefully
    - Frequency-aware data collection (Daily, Weekly, Monthly)
    """
    from django.utils.timezone import localtime
    from reportlab.lib.colors import HexColor
    from .models import ReportSettings
    
    # Get frequency from user settings if not provided
    if not frequency:
        try:
            rs = ReportSettings.objects.get(user=user)
            frequency = rs.report_frequency
        except:
            frequency = "Weekly"
    
    # Collect data with frequency filtering
    data = collect_full_seo_data(user, frequency=frequency)
    
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    out_path = os.path.join(settings.MEDIA_ROOT, f"{user.username}_seo_report.pdf")
    
    # Create document with custom page template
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
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=HexColor("#008300"),
        spaceAfter=6,
        alignment=1,  # Center
        fontName='Helvetica-Bold'
    )
    
    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Heading2'],
        fontSize=16,
        textColor=HexColor("#000000"),
        spaceAfter=20,
        alignment=1,  # Center
        fontName='Helvetica-Bold'
    )
    
    section_style = ParagraphStyle(
        'SectionHeader',
        parent=styles['Heading2'],
        fontSize=13,
        textColor=HexColor("#008300"),
        spaceAfter=10,
        spaceBefore=15,
        fontName='Helvetica-Bold',
        borderColor=HexColor("#008300"),
        borderWidth=0,
        borderPadding=5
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
    
    # Build the story (content)
    story = []
    
    # =====================================================================
    # PAGE 1: HEADER & WELCOME
    # =====================================================================
    
    # Company header
    story.append(Spacer(1, 0.2*inch))
    story.append(Paragraph("SEO UP RANK", title_style))
    story.append(Paragraph("SEO PERFORMANCE REPORT", subtitle_style))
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
    primary_project = data["projects"][0] if data["projects"] else None
    website_url = primary_project.get("domain_url", "https://example.com") if primary_project else "https://example.com"
    
    # Get frequency info
    metadata_info = data.get("metadata", {})
    date_range = metadata_info.get("date_range", {})
    start_date = date_range.get("start", "N/A")
    end_date = date_range.get("end", "N/A")
    
    metadata_data = [
        ["Website:", website_url],
        ["Prepared For:", user.email],
        ["Report Frequency:", f"{frequency} Report"],
        ["Period:", f"{start_date} to {end_date}"],
        ["Report Generated:", f"{localtime(timezone.now()).strftime('%d %B %Y | %I:%M %p')} IST"],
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
    
    # Welcome section
    story.append(Paragraph("👋 Welcome to SEO UP RANK", section_style))
    welcome_text = """
    Thank you for choosing SEO UP RANK to analyze and improve your website SEO performance.<br/>
    This report summarizes your SEO health using our internal scoring engine and provides<br/>
    actionable insights to enhance your online presence.
    """
    story.append(Paragraph(welcome_text, normal_style))
    story.append(Spacer(1, 0.15*inch))
    
    # =====================================================================
    # PAGE 1: PLAN DETAILS
    # =====================================================================
    
    story.append(Paragraph("📋 Your Plan Details", section_style))
    
    plan = data["plan"]
    plan_data = [
        ["Plan Name", plan.get("plan_name", "N/A")],
        ["Billing Type", plan.get("billing_cycle", "N/A")],
        ["Purchased On", str(plan.get("purchase_date", "N/A"))[:10]],
        ["Valid Till", str(plan.get("expiry_date", "N/A"))[:10]],
        ["Credits Available", f"{plan.get('remaining_credits', 0):,}"],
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
    story.append(Spacer(1, 0.2*inch))
    
    # =====================================================================
    # PAGE 2: OVERALL SCORE & DOMAIN ANALYSIS
    # =====================================================================
    
    # Overall SEO Score
    story.append(Paragraph("📊 Overall SEO Performance", section_style))
    
    # Calculate overall score from domain-level endpoints
    overall_score = 50
    if primary_project and primary_project.get("seo_results"):
        seo_data = primary_project.get("seo_results", {})
        
        # ✅ Try domain_authority first (primary domain score indicator)
        domain_endpoints = ['domain_authority', 'technical_audit', 'backlink_overview', 'website_traffic', 'serp_data', 'robots_txt']
        scores = []
        
        for endpoint_key in domain_endpoints:
            if endpoint_key in seo_data:
                try:
                    endpoint_data = seo_data[endpoint_key]
                    if isinstance(endpoint_data, dict):
                        # Try to extract score from endpoint
                        if 'score' in endpoint_data:
                            score_val = int(float(endpoint_data['score']))
                            scores.append(score_val)
                        elif 'overall_score' in endpoint_data:
                            score_val = int(float(endpoint_data['overall_score']))
                            scores.append(score_val)
                except (ValueError, TypeError, KeyError):
                    pass
        
        # If we have scores from domain endpoints, use average
        if scores:
            overall_score = sum(scores) // len(scores)
            logger.debug(f"✅ Calculated domain overall score from {len(scores)} endpoints: {overall_score}")
        else:
            # Fallback: try seo_content_analysis from first page
            if "seo_content_analysis" in seo_data:
                try:
                    seo_content = seo_data["seo_content_analysis"]
                    if isinstance(seo_content, dict) and "score" in seo_content:
                        overall_score = int(seo_content["score"])
                except (ValueError, TypeError):
                    pass
    
    rating = "EXCELLENT" if overall_score >= 80 else "GOOD" if overall_score >= 60 else "FAIR"
    
    score_data = [
        [f"{overall_score}/100", rating],
    ]
    
    score_table = Table(score_data, colWidths=[1.5*inch, 5.5*inch])
    score_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), HexColor("#1E88E5")),
        ('TEXTCOLOR', (0, 0), (-1, -1), HexColor("#FFFFFF")),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (0, -1), 18),
        ('FONTSIZE', (1, 0), (-1, -1), 14),
        ('TOPPADDING', (0, 0), (-1, -1), 15),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 15),
    ]))
    story.append(score_table)
    story.append(Spacer(1, 0.2*inch))
    
    # Domain Analysis Table
    if primary_project:
        story.append(Paragraph(f"🌐 Domain Level SEO Analysis", section_style))
        story.append(Paragraph(f"Domain: <b>{primary_project.get('domain_name', 'N/A')}</b>", normal_style))
        story.append(Spacer(1, 0.1*inch))
        
        seo_data = primary_project.get("seo_results", {})
        
        # ✅ FIXED: Use correct domain endpoint keys (matching MongoDB model)
        metric_keys = [
            ("Domain Authority", "domain_authority"),
            ("Technical Audit", "technical_audit"),
            ("Website Traffic", "website_traffic"),
            ("Robots.txt", "robots_txt"),
            ("Backlink Overview", "backlink_overview"),
            ("SERP Data", "serp_data"),
        ]
        
        domain_table_data = [["SEO Check", "Score"]]
        
        for display_name, key in metric_keys:
            value = seo_data.get(key, "N/A")
            try:
                if isinstance(value, dict) and "score" in value:
                    score_str = f"{value['score']} /100"
                elif isinstance(value, (int, float)):
                    score_str = f"{int(value)} /100"
                else:
                    score_str = "N/A"
            except:
                score_str = "N/A"
            
            domain_table_data.append([display_name, score_str])
        
        domain_table = Table(domain_table_data, colWidths=[3.5*inch, 3.5*inch])
        domain_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor("#1E88E5")),
            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
            ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
            ('FONTSIZE', (0, 1), (-1, -1), 9),
            ('TOPPADDING', (0, 0), (-1, -1), 10),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
        ]))
        story.append(domain_table)
        story.append(Spacer(1, 0.2*inch))
    
    # =====================================================================
    # PAGE 2/3: PAGE LEVEL ANALYSIS
    # =====================================================================
    
    if len(data["projects"]) > 1:
        story.append(Paragraph("📄 Page Level SEO Overview", section_style))
        
        page_data = [["Page URL", "Score"]]
        
        for proj in data["projects"][:6]:
            page_url = proj.get("domain_url", "N/A")
            
            # Calculate score using SeoScoreCalculator for consistency
            page_score = 50
            seo_results = proj.get("seo_results", {})
            if "seo_content_analysis" in seo_results:
                try:
                    seo_content = seo_results["seo_content_analysis"]
                    # Use SeoScoreCalculator for consistent scoring
                    page_score = SeoScoreCalculator.calculate_score('seo_content_analysis', seo_content)
                except (ValueError, TypeError, KeyError) as e:
                    logger.debug(f"Error calculating page score: {e}")
                    page_score = 50
            
            page_data.append([page_url[:60], f"{page_score} /100"])
        
        page_table = Table(page_data, colWidths=[4.5*inch, 2.5*inch])
        page_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor("#1E88E5")),
            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
            ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
            ('FONTSIZE', (0, 1), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('ROWBACKGROUNDS', (0, 0), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
        ]))
        story.append(page_table)
        story.append(Spacer(1, 0.2*inch))
    
    # =====================================================================
    # PAGE 3/4: OVERALL METRICS
    # =====================================================================
    
    story.append(Paragraph("📈 Overall Page SEO Metrics", section_style))
    
    # Build metrics from primary project SEO results
    metrics_data = [
        ["SEO Metric", "Score"],
    ]
    
    if primary_project and primary_project.get("seo_results"):
        seo_data = primary_project.get("seo_results", {})
        
        # Extract scores from various endpoints
        endpoint_score_mapping = [
            ("SEO Content", "seo_content_analysis"),
            ("Readability", "readability_score"),
            ("Title Tag", "title_tag"),
            ("Meta Description", "meta_description"),
            ("Headings", "headings"),
            ("Images", "image_analysis"),
            ("Keyword Density", "keyword_density"),
            ("Word Count", "word_count"),
            ("Canonical URL", "canonical"),
            ("Helpful Content", "helpful_content"),
            ("Keyword Suggestions", "keyword_suggestions"),
            ("On-Page Links", "internal_links"),
            ("PWA Audit", "pwa_audit"),
        ]
        
        for metric_name, endpoint_key in endpoint_score_mapping:
            score_val = "N/A"
            if endpoint_key in seo_data:
                try:
                    endpoint_data = seo_data[endpoint_key]
                    # Use SeoScoreCalculator for consistent scoring
                    if endpoint_data:
                        score_val = SeoScoreCalculator.calculate_score(endpoint_key, endpoint_data)
                except (ValueError, TypeError, KeyError) as e:
                    logger.debug(f"Error calculating {metric_name} score: {e}")
                    score_val = "N/A"
            
            metrics_data.append([metric_name, str(score_val) if score_val != "N/A" else "N/A"])
    else:
        # Fallback if no primary project
        metrics_data.extend([
            ["SEO Content", "N/A"],
            ["Readability", "N/A"],
            ["Headings", "N/A"],
            ["Images", "N/A"],
            ["Keyword Density", "N/A"],
            ["Internal Links", "N/A"],
        ])
    
    metrics_table = Table(metrics_data, colWidths=[3.5*inch, 3.5*inch])
    metrics_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), HexColor("#1E88E5")),
        ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
        ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
    ]))
    story.append(metrics_table)
    story.append(Spacer(1, 0.3*inch))
    
    # =====================================================================
    # FINAL PAGE: DISCLAIMER & FOOTER
    # =====================================================================
    
    story.append(PageBreak())
    
    # Disclaimer
    story.append(Paragraph("📜 Report Disclaimer", section_style))
    disclaimer_text = """
    This report is generated using automated SEO analysis logic and scoring rules.<br/>
    <br/>
    Results may vary depending on content updates, site changes, and algorithm modifications.<br/>
    <br/>
    For the most accurate analysis, we recommend regular monitoring and updates to your<br/>
    SEO strategy based on the insights provided in this report.
    """
    story.append(Paragraph(disclaimer_text, small_style))
    story.append(Spacer(1, 0.2*inch))
    
    # Footer section
    story.append(Spacer(1, 0.1*inch))
    line_table2 = Table([['']],  colWidths=[7.5*inch])
    line_table2.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 1, HexColor("#1E88E5")),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(line_table2)
    story.append(Spacer(1, 0.15*inch))
    
    footer_text = """
    <b>Generated by:</b><br/>
    SEO UP RANK – SEO Automation Platform<br/>
    www.seouprank.in<br/>
    info@seouprank.com
    """
    story.append(Paragraph(footer_text, small_style))
    
    story.append(Spacer(1, 0.1*inch))
    timestamp_text = f"Report generated on {localtime(timezone.now()).strftime('%d %B %Y at %I:%M %p IST')}"
    story.append(Paragraph(timestamp_text, small_style))
    
    # Build PDF
    doc.build(story)
    
    return out_path


# ============================================================
# Excel REPORT
# ============================================================
def generate_excel_report(user):
    data = collect_full_seo_data(user)

    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    out_path = os.path.join(settings.MEDIA_ROOT, f"{user.username}_seo_report.xlsx")

    wb = Workbook()
    ws = wb.active
    ws.title = "SEO UP RANK Report"

    bold = Font(bold=True, color="FFFFFF")
    fill = PatternFill(start_color="008300", fill_type="solid")

    # Header row
    ws['A1'] = "SEO UP RANK - Performance Report"
    ws['A1'].font = Font(bold=True, size=14, color="008300")
    ws.merge_cells('A1:B1')

    plan = data["plan"]
    rows = [
        ("Plan", _to_compact_plain(plan.get("plan_name", ""))),
        ("Purchase Date", _to_compact_plain(plan.get("purchase_date", ""))),
        ("Expiry Date", _to_compact_plain(plan.get("expiry_date", ""))),
        ("Remaining Credits", _to_compact_plain(plan.get("remaining_credits", ""))),
        ("Billing Cycle", _to_compact_plain(plan.get("billing_cycle", ""))),
    ]

    for idx, r in enumerate(rows, start=3):
        ws[f'A{idx}'] = r[0]
        ws[f'A{idx}'].font = bold
        ws[f'A{idx}'].fill = fill
        ws[f'B{idx}'] = r[1]

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 72

    wb.save(out_path)
    return out_path

# ============================================================
# 🔥 FCM + In-App Notifications (FINAL WORKING VERSION)
# ============================================================

from firebase_admin import messaging
from payments.models import DeviceToken, InAppNotification


def send_in_app_and_fcm(user, title, body, organization=None):
    """
    Sends:
      ✔ In-app notification saved in DB
      ✔ FCM push notification (compatible with old Firebase Admin SDK)
    """

    # 1️⃣ Save in-app notification
    try:
        InAppNotification.objects.create(
            user=user,
            organization=organization,
            title=title,
            body=body
        )
        print("✔ In-app notification saved")
    except Exception as e:
        print("❌ Failed to save in-app notification:", e)

    # 2️⃣ Fetch device tokens
    tokens = list(DeviceToken.objects.filter(user=user).values_list("token", flat=True))

    if not tokens:
        print("⚠ No device tokens found for:", user.email)
        return

    # 3️⃣ Send push notification to each token (works on all SDK versions)
    for token in tokens:
        try:
            messaging.send(
                messaging.Message(
                    notification=messaging.Notification(
                        title=title,
                        body=body
                    ),
                    token=token
                )
            )
            print(f"📨 FCM sent successfully → {token}")

        except Exception as e:
            print(f"❌ Error sending FCM to {token}: {e}")
            
            # Remove expired/invalid tokens
            err_str = str(e)
            if "NotRegistered" in err_str or "InvalidRegistration" in err_str:
                DeviceToken.objects.filter(token=token).delete()
                print("🗑 Removed expired FCM token:", token)

# ============================================================
# 📧 EMAIL INVITE SENDER - DEPRECATED
# ============================================================
# Organization functionality and invitations have been removed

def send_invite_email(invitation):
    """DEPRECATED: Invitation functionality removed with orgs"""
    pass

    send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [invitation.email],
        fail_silently=False,
    )




# change password
import random
from django.core.mail import send_mail
from django.conf import settings


def generate_otp():
    return str(random.randint(100000, 999999))  # ✅ 6 DIGITS


def send_otp_email(email, otp, intent="reset"):
    """
    Send password reset OTP via email from support@novarsis.ai
    
    Args:
        email (str): Recipient's email address
        otp (str): 6-digit OTP code
    """
    from django.core.mail import EmailMultiAlternatives
    
    subject = "Your Password Reset Code - SEO UP Rank"
    text_message = (
        f"Hello,\n\n"
        f"We received a request to reset your password.\n"
        f"Please use the following verification code:\n\n"
        f"Verification Code: {otp}\n\n"
        f"This code will expire in 10 minutes.\n\n"
        f"If you didn't request this password reset, please ignore this email.\n\n"
        f"Best regards,\n"
        f"SEO UP Rank Support Team"
    )
    
    html_message = f"""
    <!DOCTYPE html>
    <html>
    <body>
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #e0e0e0; border-radius: 8px;">
            <h2 style="color: #008300; text-align: center;">Password Reset Request</h2>
            <p>Hello,</p>
            <p>We received a request to reset your password. Please use the following verification code:</p>
            <div style="text-align: center; margin: 30px 0;">
                <span style="font-size: 24px; font-weight: bold; letter-spacing: 5px; background-color: #f5f5f5; padding: 10px 20px; border-radius: 4px; border: 1px solid #ddd;">{otp}</span>
            </div>
            <p>This code will expire in 10 minutes.</p>
            <p style="color: #666; font-size: 14px;">If you didn't request this password reset, please ignore this email.</p>
            <br>
            <p>Best regards,<br><strong>SEO UP Rank Support Team</strong></p>
        </div>
    </body>
    </html>
    """
    
    email_message = EmailMultiAlternatives(
        subject=subject,
        body=text_message,
        from_email="Novarsis Support <support@novarsis.ai>",
        to=[email],
    )
    email_message.attach_alternative(html_message, "text/html")
    email_message.send(fail_silently=False)



# ============================================================
# 📧 SEND SCHEDULED REPORT VIA EMAIL
# ============================================================
def send_report_via_email(user):
    """
    Generates and sends report to user's registered email
    based on their report settings (PDF or Excel format)
    with frequency-specific data
    """
    from django.core.mail import EmailMessage
    from .models import ReportSettings
    
    try:
        # Get user's report settings
        report_settings = ReportSettings.objects.get(user=user)
        
        if not report_settings.auto_mail_reports:
            print(f"⚠️ Auto-mail disabled for {user.email}")
            return False
        
        # Get frequency
        frequency = report_settings.report_frequency
        
        # Generate report based on format preference with frequency
        if report_settings.report_format == "PDF":
            file_path = generate_pdf_report(user, frequency=frequency)
            file_name = f"{user.username}_seo_report_{frequency.lower()}.pdf"
            content_type = "application/pdf"
        else:  # Excel
            file_path = generate_excel_report(user)
            file_name = f"{user.username}_seo_report_{frequency.lower()}.xlsx"
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        
        # Prepare email with frequency-specific subject
        subject = f"Your {frequency} SEO Performance Report - {timezone.now().strftime('%d %B %Y')}"
        
        # Create frequency-specific message
        frequency_msg = {
            "Daily": "This is your daily SEO performance summary covering the last 24 hours.",
            "Weekly": "This is your weekly SEO performance summary covering the last 7 days (Monday to Sunday).",
            "Monthly": "This is your monthly SEO performance summary covering the last 30 days."
        }.get(frequency, "This is your SEO performance report.")
        
        body = f"""
Hello {user.first_name or user.username},

{frequency_msg}

Report Details:
• Format: {report_settings.report_format}
• Frequency: {frequency}
• Generated: {timezone.now().strftime('%d %B %Y at %I:%M %p IST')}

Your detailed analysis is attached below.

Best regards,
SEO UP RANK Team
        """
        
        # Create email with attachment
        email = EmailMessage(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        
        # Attach the report file
        with open(file_path, 'rb') as attachment:
            email.attach(file_name, attachment.read(), content_type)
        
        # Send email
        email.send(fail_silently=False)
        
        # Update report settings to mark as sent
        report_settings.mark_report_sent()
        
        print(f"✅ {frequency} report sent successfully to {user.email}")
        return True
        
    except ReportSettings.DoesNotExist:
        print(f"⚠️ No report settings found for {user.email}")
        return False
    except Exception as e:
        print(f"❌ Error sending report to {user.email}: {str(e)}")
        return False


def safe_deduct_credits(user, cost):
    """
    Deduct credits atomically-ish. Returns (ok: bool, remaining: int | None, err: str | None)
    Deactivates plan automatically if balance becomes 0.
    """
    try:
        plan = UserPlan.objects.filter(user=user, active=True).latest("purchase_date")
    except UserPlan.DoesNotExist:
        return False, None, "NO_PLAN"

    if timezone.now() > plan.expiry_date:
        plan.active = False
        plan.save()
        return False, None, "PLAN_EXPIRED"

    remaining = plan.credits_allowed - plan.credits_used
    if remaining < cost:
        return False, remaining, "NO_CREDITS"

    plan.credits_used += cost
    remaining_after = plan.credits_allowed - plan.credits_used
    if remaining_after <= 0:
        plan.active = False
    plan.save()
    return True, remaining_after, None


def _language_code_to_name(code: str) -> str:
    """
    Convert language code to full language name.
    
    Args:
        code: Language code like 'en', 'es', 'fr', etc.
        
    Returns:
        Full language name or original input if not found
    """
    language_map = {
        'en': 'English',
        'es': 'Spanish',
        'fr': 'French',
        'de': 'German',
        'it': 'Italian',
        'pt': 'Portuguese',
        'ru': 'Russian',
        'ja': 'Japanese',
        'zh': 'Chinese',
        'ko': 'Korean',
        'ar': 'Arabic',
        'hi': 'Hindi',
        'tr': 'Turkish',
        'pl': 'Polish',
        'nl': 'Dutch',
        'sv': 'Swedish',
        'da': 'Danish',
        'fi': 'Finnish',
        'no': 'Norwegian',
        'th': 'Thai',
        'vi': 'Vietnamese',
    }
    return language_map.get(code.lower(), code)


def fetch_serp_rank(keyword, domain_url=None, location=None, language=None):
    """
    Fetch SERP rank for a keyword, optionally filtered by domain.
    
    Args:
        keyword: The search keyword/query
        domain_url: Optional domain URL to find rank for specific domain
        location: Location code (e.g., 'US') or full name (e.g., 'United States'). Defaults to 'United States'
        language: Language code (e.g., 'en') or full name (e.g., 'English'). Defaults to 'English'
        
    Returns:
        Position (int) if found, None otherwise
        
    Example API call:
        https://api.seoreviewtools.com/serp/?keyword=seo+tools&hl=English&location=United+States&key=YOUR-API-KEY
    """
    try:
        # ✅ Verify API key is set
        if not SEO_REVIEW_API_KEY:
            logger.error("❌ SEO_REVIEW_API_KEY is not set in environment variables")
            return None
        
        if not keyword:
            logger.error("❌ Keyword is empty or None")
            return None
        
        # Convert location code to full name if needed
        location_name = get_location_name(location or "US")
        
        # Convert language code to full name if needed
        if language:
            language_name = language if len(language) > 2 or ' ' in language else _language_code_to_name(language)
        else:
            language_name = "English"
        
        params = {
            "key": SEO_REVIEW_API_KEY,
            "keyword": keyword,
            "hl": language_name,
            "location": location_name,
        }
        
        logger.info(f"🔍 Fetching SERP rank for keyword: '{keyword}' | Location: {location_name} | Language: {language_name}")
        
        url = f"{BASE_V1}/serp/"
        r = requests.get(url, params=params, timeout=40)
        
        j = r.json()

        # Check for API key errors
        api_error = False
        if r.status_code != 200:
            api_error = True
        elif isinstance(j, dict) and j.get("status") == "error":
            err_msg = str(j.get("error message", "") or j.get("error_message", "")).lower()
            if any(x in err_msg for x in ["api key", "expired", "invalid", "limit", "credits", "quota"]):
                api_error = True

        if api_error:
            logger.error(f"❌ SERP API issue detected. Status: {r.status_code}, Msg: {j.get('error message')}")
            if domain_url and "novarsistech.in" in domain_url:
                logger.info("⚡ [MOCK] Providing fallback SERP data for novarsistech.in")
                from seo_results.mock_seo_responses import get_mock_domain_data
                mock_data = get_mock_domain_data("serp_data")
                if mock_data:
                    j = mock_data
                    # Map mock data format to standard results format
                    results = j.get("data", {}).get("data", [])
                    # The mock data uses 'rank_absolute' instead of 'position'
                    for item in results:
                        if "position" not in item:
                            item["position"] = item.get("rank_absolute") or 0
                else:
                    return None
            else:
                return None
        else:
            # Log API response for debugging
            logger.debug(f"📄 SERP API response: {str(j)[:500]}")
            results = (
                j.get("results") or
                j.get("organic_results") or
                j.get("items") or
                []
            )

        if not isinstance(results, list):
            logger.warning(f"⚠️ Results is not a list: {type(results)}")
            return None
        
        logger.info(f"✅ Found {len(results)} search results")

        # If domain is known, find its rank
        if domain_url:
            domain = domain_url.replace("http://", "").replace("https://", "").strip("/")
            logger.info(f"🔎 Searching for domain: {domain}")
            
            for item in results:
                pos = item.get("position") or item.get("rank") or item.get("index")
                link = item.get("url") or item.get("link") or item.get("target")
                if link and domain in link:
                    try:
                        rank = int(pos)
                        logger.info(f"✅ Found domain rank: #{rank}")
                        return rank
                    except Exception as e:
                        logger.error(f"❌ Error converting position to int: {e}")
                        continue
            
            logger.warning(f"⚠️ Domain {domain} not found in top results")
            return None

        # Otherwise, return first result position
        if results:
            pos = results[0].get("position") or results[0].get("rank") or results[0].get("index")
            if pos is not None:
                try:
                    rank = int(pos)
                    logger.info(f"✅ First result rank: #{rank}")
                    return rank
                except Exception as e:
                    logger.error(f"❌ Error converting first result position: {e}")
                    return None

        logger.warning("⚠️ No results found in API response")
        return None
        
    except requests.exceptions.Timeout:
        logger.error("❌ SERP API request timeout (40s)")
        return None
    except requests.exceptions.ConnectionError as e:
        logger.error(f"❌ Connection error to SERP API: {e}")
        return None
    except ValueError as e:
        logger.error(f"❌ JSON decode error from SERP API: {e}")
        return None
    except Exception as e:
        logger.error(f"❌ Unexpected error in fetch_serp_rank: {e}", exc_info=True)
        return None

# ============================================================
# HELPER: Extract score from endpoint data (handles nested structures)
# ============================================================
def extract_endpoint_score(endpoint_data, format_type="pdf"):
    """
    Extract score from endpoint data, handling various nested structures.
    
    Args:
        endpoint_data: The endpoint data dict
        format_type: 'pdf' for "XX/100" format, 'excel' or 'raw' for just the number
    
    Returns: Score as string or int, or "N/A"
    """
    if not isinstance(endpoint_data, dict):
        return "N/A"
    
    try:
        score_val = None
        
        # ========== PATH 0: Pre-calculated score field (NEW!) ==========
        # Check if score was pre-calculated and stored at save time
        if "score" in endpoint_data:
            score_val = endpoint_data["score"]
            if score_val not in [None, "N/A", ""]:
                logger.debug(f"✅ Found pre-calculated 'score': {score_val}")
        elif "overall_score" in endpoint_data:
            score_val = endpoint_data["overall_score"]
            if score_val not in [None, "N/A", ""]:
                logger.debug(f"✅ Found pre-calculated 'overall_score': {score_val}")
        
        # ========== PATH 1: Direct score keys at root ==========
        if score_val is None:
            if "seo_score" in endpoint_data:
                score_val = endpoint_data["seo_score"]
                logger.debug(f"✅ Found 'seo_score' at root: {score_val}")
            elif "Overall SEO score" in endpoint_data:
                score_val = endpoint_data["Overall SEO score"]
                logger.debug(f"✅ Found 'Overall SEO score' at root: {score_val}")
        
        # ========== PATH 2: Inside "data" dict (common structure) ==========
        if score_val is None and "data" in endpoint_data and isinstance(endpoint_data["data"], dict):
            data_inner = endpoint_data["data"]
            
            # Try score keys in data
            if "seo_score" in data_inner:
                score_val = data_inner["seo_score"]
                logger.debug(f"✅ Found 'seo_score' in data dict: {score_val}")
            elif "score" in data_inner:
                score_val = data_inner["score"]
                logger.debug(f"✅ Found 'score' in data dict: {score_val}")
            
            # Try Overview section for seo_content_analysis
            if score_val is None and isinstance(data_inner.get("Overview"), dict):
                overview = data_inner["Overview"]
                if "Overall SEO score" in overview:
                    score_val = overview["Overall SEO score"]
                    logger.debug(f"✅ Found 'Overall SEO score' in Overview: {score_val}")
        
        # ========== PATH 3: Inside "Overview" dict at root ==========
        if score_val is None and "Overview" in endpoint_data and isinstance(endpoint_data["Overview"], dict):
            overview = endpoint_data["Overview"]
            if "Overall SEO score" in overview:
                score_val = overview["Overall SEO score"]
                logger.debug(f"✅ Found 'Overall SEO score' in root Overview: {score_val}")
        
        # ========== PATH 4: Check for "Rating" or similar ==========
        if score_val is None:
            # Sometimes API returns "Rating" instead of score
            if "Rating" in endpoint_data:
                score_val = endpoint_data["Rating"]
                logger.debug(f"✅ Found 'Rating': {score_val}")
            elif "rating" in endpoint_data:
                score_val = endpoint_data["rating"]
                logger.debug(f"✅ Found 'rating': {score_val}")
            elif "data" in endpoint_data and isinstance(endpoint_data["data"], dict):
                data_inner = endpoint_data["data"]
                if "Rating" in data_inner:
                    score_val = data_inner["Rating"]
                    logger.debug(f"✅ Found 'Rating' in data dict: {score_val}")
        
        # ========== FORMAT AND RETURN ==========
        if score_val not in [None, "N/A", ""]:
            try:
                score_int = int(float(score_val))  # Handle both int and float
                if format_type == "pdf":
                    result = f"{score_int}/100"
                else:  # excel or raw
                    result = score_int
                logger.debug(f"✅ Extracted score: {result}")
                return result
            except (ValueError, TypeError) as e:
                # If we can't convert to int, return as string
                logger.warning(f"⚠️ Could not convert score to int: {score_val} ({e})")
                if format_type == "pdf":
                    return f"{str(score_val)}"
                else:
                    return str(score_val)
        
        logger.debug(f"❌ No score found in endpoint data")
        return "N/A"
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        logger.error(f"❌ Error extracting score: {e}")
        return "N/A"



def generate_pdf_report_enhanced(user, frequency=None):
    """
    Generate an enhanced PDF report with ALL projects and detailed endpoint scores.
    This is used by the report_format_page for comprehensive reporting.
    
    Features:
    - Shows user's current plan details
    - Lists ALL projects with their scores
    - Shows domain-level endpoint scores for each project
    - Shows page-level endpoint scores (if available)
    - Professional formatting with consistent styling
    """
    from django.utils.timezone import localtime
    from reportlab.lib.colors import HexColor
    from .models import ReportSettings
    
    # Get frequency from user settings if not provided
    if not frequency:
        try:
            rs = ReportSettings.objects.get(user=user)
            frequency = rs.report_frequency
        except:
            frequency = "Weekly"
    
    # Collect data with frequency filtering
    data = collect_full_seo_data(user, frequency=frequency)
    
    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    out_path = os.path.join(settings.MEDIA_ROOT, f"{user.username}_seo_report_enhanced.pdf")
    
    # Create document with custom page template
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
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=HexColor("#008300"),
        spaceAfter=6,
        alignment=1,  # Center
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
    
    # Build the story (content)
    story = []
    
    # =====================================================================
    # PAGE 1: HEADER & WELCOME
    # =====================================================================
    story.append(Spacer(1, 0.2*inch))
    story.append(Paragraph("SEO UP RANK", title_style))
    story.append(Paragraph("COMPREHENSIVE SEO PERFORMANCE REPORT", 
        ParagraphStyle(
            'Subtitle',
            parent=styles['Heading2'],
            fontSize=14,
            textColor=HexColor("#333333"),
            spaceAfter=20,
            alignment=1,
            fontName='Helvetica-Bold'
        )))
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
    metadata_info = data.get("metadata", {})
    date_range = metadata_info.get("date_range", {})
    start_date = date_range.get("start", "N/A")
    end_date = date_range.get("end", "N/A")
    
    metadata_data = [
        ["Prepared For:", user.email],
        ["Report Frequency:", f"{frequency} Report"],
        ["Period:", f"{start_date} to {end_date}"],
        ["Report Generated:", f"{localtime(timezone.now()).strftime('%d %B %Y | %I:%M %p')} IST"],
        ["Total Projects:", f"{len(data['projects'])} project(s)"],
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
    # PLAN DETAILS
    # =====================================================================
    story.append(Paragraph("📋 Your Plan Details", section_style))
    
    plan = data["plan"]
    plan_data = [
        ["Plan Name", plan.get("plan_name", "N/A")],
        ["Billing Type", plan.get("billing_cycle", "N/A")],
        ["Purchased On", str(plan.get("purchase_date", "N/A"))[:10]],
        ["Valid Till", str(plan.get("expiry_date", "N/A"))[:10]],
        ["Credits Available", f"{plan.get('remaining_credits', 0):,}"],
        ["Status", "Active ✅"],
    ]
    
    plan_table = Table(plan_data, colWidths=[2.5*inch, 4.5*inch])
    plan_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), HexColor("#E8F5E9")),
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
    story.append(Spacer(1, 0.2*inch))
    
    # =====================================================================
    # ALL PROJECTS & THEIR ENDPOINT SCORES
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("📊 All Projects Overview", section_style))
    
    # Summary table of all projects
    projects_summary_data = [["Project", "Domain", "Score", "Status"]]
    for proj in data["projects"]:
        domain_name = proj.get("domain_name", "N/A")
        domain_url = proj.get("domain_url", "N/A")
        seo_results = proj.get("seo_results", {})
        
        # ✅ Extract domain overall score from domain-level endpoints
        overall_score = 50
        
        # Try domain-level endpoints first
        domain_endpoints = ['domain_authority', 'technical_audit', 'backlink_overview', 'website_traffic', 'serp_data', 'robots_txt']
        scores = []
        
        for endpoint_key in domain_endpoints:
            if endpoint_key in seo_results:
                try:
                    endpoint_data = seo_results[endpoint_key]
                    if isinstance(endpoint_data, dict):
                        # ✅ Calculate score using backend calculator
                        from seo_results.services import DomainScoreCalculator
                        score_val = DomainScoreCalculator.calculate_domain_score(endpoint_key, {endpoint_key: endpoint_data})
                        if score_val > 0:
                            scores.append(score_val)
                            logger.debug(f"✅ Calculated score for {endpoint_key}: {score_val}")
                except Exception as e:
                    logger.error(f"Error calculating score for {endpoint_key}: {e}")
        
        if scores:
            overall_score = sum(scores) // len(scores)
            logger.debug(f"✅ Domain overall score (avg of {len(scores)} endpoints): {overall_score}")
        else:
            # Fallback to seo_content_analysis if available
            if "seo_content_analysis" in seo_results:
                try:
                    from seo_results.services import SeoScoreCalculator
                    seo_content = seo_results["seo_content_analysis"]
                    overall_score = SeoScoreCalculator.calculate_score('seo_content_analysis', seo_content)
                    logger.debug(f"✅ Overall score from SEO content analysis: {overall_score}")
                except Exception as e:
                    logger.error(f"Error calculating SEO content analysis score: {e}")
        
        status = "Good ✅" if overall_score >= 60 else "Fair ⚠️" if overall_score >= 40 else "Poor ❌"
        projects_summary_data.append([domain_name[:30], domain_url[:35], f"{overall_score}/100", status])
    
    projects_table = Table(projects_summary_data, colWidths=[1.5*inch, 2.5*inch, 1.5*inch, 1.5*inch])
    projects_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), HexColor("#008300")),
        ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
        ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('ALIGN', (2, 0), (3, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
        ('FONTSIZE', (0, 1), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
    ]))
    story.append(projects_table)
    story.append(Spacer(1, 0.2*inch))
    
    # =====================================================================
    # DETAILED ENDPOINT SCORES FOR EACH PROJECT
    # =====================================================================
    for project in data["projects"]:
        story.append(PageBreak())
        
        domain_name = project.get("domain_name", "N/A")
        domain_url = project.get("domain_url", "N/A")
        seo_results = project.get("seo_results", {})
        
        logger.debug(f"🔍 Processing project: {domain_name}")
        logger.debug(f"   Available endpoints: {list(seo_results.keys())}")
        
        # Check if we have any SEO data
        if not seo_results:
            logger.warning(f"⚠️ No SEO results available for {domain_name}, adding placeholder section")
            story.append(Paragraph(f"🌐 {domain_name}", section_style))
            story.append(Paragraph(f"<b>Domain:</b> {domain_url}", normal_style))
            story.append(Spacer(1, 0.1*inch))
            story.append(Paragraph(
                "<font color='#FF6B6B'><b>Note:</b> SEO analysis data not available. Please run an SEO analysis first.</font>",
                normal_style
            ))
            story.append(Spacer(1, 0.3*inch))
            continue  # Skip to next project
        
        story.append(Paragraph(f"🌐 {domain_name}", section_style))
        story.append(Paragraph(f"<b>Domain:</b> {domain_url}", normal_style))
        story.append(Spacer(1, 0.1*inch))
        
        # Domain-level endpoints
        story.append(Paragraph("Domain-Level Endpoints", 
            ParagraphStyle(
                'SubsectionHeader',
                parent=styles['Heading3'],
                fontSize=11,
                textColor=HexColor("#1E88E5"),
                spaceAfter=8,
                fontName='Helvetica-Bold'
            )))
        
        domain_endpoints = [
            ("Technical Audit", "technical_audit"),
            ("Domain Authority", "domain_authority"),
            ("Backlink Overview", "backlink_overview"),
            ("Website Traffic", "website_traffic"),
            ("SERP Data", "serp_data"),
            ("Robots.txt", "robots_txt"),
        ]
        
        domain_endpoint_data = [["Endpoint", "Score"]]
        for endpoint_label, endpoint_key in domain_endpoints:
            score_val = "N/A"
            if endpoint_key in seo_results:
                try:
                    endpoint_data_obj = seo_results[endpoint_key]
                    if endpoint_data_obj is None:
                        logger.warning(f"  ⚠️ {endpoint_label} data is None")
                        score_val = "N/A"
                    else:
                        # ✅ Calculate score using backend calculator
                        score = DomainScoreCalculator.calculate_domain_score(endpoint_key, {endpoint_key: endpoint_data_obj})
                        label = SeoScoreCalculator.get_score_label(score)
                        score_val = f"{score}/100 ({label})"
                        logger.info(f"   ✅ Calculated score for {endpoint_label}: {score_val}")
                except Exception as e:
                    logger.error(f"Error calculating score for {endpoint_key}: {e}", exc_info=True)
                    score_val = "N/A"
            else:
                logger.debug(f"  ⚠️ {endpoint_label} (key={endpoint_key}) not found in seo_results")
            
            domain_endpoint_data.append([endpoint_label, score_val])
        
        domain_endpoint_table = Table(domain_endpoint_data, colWidths=[3.5*inch, 3.5*inch])
        domain_endpoint_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor("#1E88E5")),
            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
            ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
            ('FONTSIZE', (0, 1), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
        ]))
        story.append(domain_endpoint_table)
        story.append(Spacer(1, 0.15*inch))
        
        # Page-level endpoints
        story.append(Paragraph("Page-Level Endpoints", 
            ParagraphStyle(
                'SubsectionHeader',
                parent=styles['Heading3'],
                fontSize=11,
                textColor=HexColor("#1E88E5"),
                spaceAfter=8,
                fontName='Helvetica-Bold'
            )))
        
        page_endpoints = [
            ("SEO Content Analysis", "seo_content_analysis"),
            ("Readability Score", "readability_score"),
            ("Headings", "headings"),
            ("Canonical", "canonical"),
            ("Helpful Content", "helpful_content"),
            ("Keyword Suggestions", "keyword_suggestions"),
            ("Keyword Density", "keyword_density"),
            ("PWA Audit", "pwa_audit"),
        ]
        
        page_endpoint_data = [["Endpoint", "Score"]]
        for endpoint_label, endpoint_key in page_endpoints:
            score_val = "N/A"
            if endpoint_key in seo_results:
                try:
                    endpoint_data_obj = seo_results[endpoint_key]
                    if endpoint_data_obj is None:
                        logger.warning(f"  ⚠️ {endpoint_label} data is None")
                        score_val = "N/A"
                    else:
                        # ✅ Calculate score using backend calculator
                        score = SeoScoreCalculator.calculate_score(endpoint_key, endpoint_data_obj)
                        label = SeoScoreCalculator.get_score_label(score)
                        score_val = f"{score}/100 ({label})"
                        logger.info(f"   ✅ Calculated score for {endpoint_label}: {score_val}")
                except Exception as e:
                    logger.error(f"Error calculating score for {endpoint_key}: {e}", exc_info=True)
                    score_val = "N/A"
            else:
                logger.debug(f"  ⚠️ {endpoint_label} (key={endpoint_key}) not found in seo_results")
            
            page_endpoint_data.append([endpoint_label, score_val])
        
        page_endpoint_table = Table(page_endpoint_data, colWidths=[3.5*inch, 3.5*inch])
        page_endpoint_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor("#008300")),
            ('TEXTCOLOR', (0, 0), (-1, 0), HexColor("#FFFFFF")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 9),
            ('BACKGROUND', (0, 1), (-1, -1), HexColor("#F5F5F5")),
            ('TEXTCOLOR', (0, 1), (-1, -1), HexColor("#333333")),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor("#DDDDDD")),
            ('FONTSIZE', (0, 1), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor("#F5F5F5"), HexColor("#FFFFFF")]),
        ]))
        story.append(page_endpoint_table)
    
    # =====================================================================
    # FINAL PAGE: DISCLAIMER
    # =====================================================================
    story.append(PageBreak())
    story.append(Paragraph("📜 Report Disclaimer", section_style))
    
    disclaimer_text = """
    This report is generated using automated SEO analysis logic and scoring rules.<br/>
    <br/>
    Results may vary depending on content updates, site changes, and algorithm modifications.<br/>
    <br/>
    For the most accurate analysis, we recommend regular monitoring and updates to your<br/>
    SEO strategy based on the insights provided in this report.
    """
    story.append(Paragraph(disclaimer_text, small_style))
    story.append(Spacer(1, 0.2*inch))
    
    # Footer section
    story.append(Spacer(1, 0.1*inch))
    line_table2 = Table([['']],  colWidths=[7.5*inch])
    line_table2.setStyle(TableStyle([
        ('LINEABOVE', (0, 0), (-1, 0), 1, HexColor("#008300")),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(line_table2)
    story.append(Spacer(1, 0.15*inch))
    
    footer_text = """
    <b>Generated by:</b><br/>
    SEO UP RANK<br/>
    Comprehensive SEO Analysis Platform
    """
    story.append(Paragraph(footer_text, small_style))
    story.append(Spacer(1, 0.1*inch))
    
    timestamp_text = f"Report generated on {localtime(timezone.now()).strftime('%d %B %Y at %I:%M %p IST')}"
    story.append(Paragraph(timestamp_text, small_style))
    
    # Build PDF
    doc.build(story)
    
    return out_path


def generate_excel_report_enhanced(user):
    """
    Generate enhanced Excel report with ALL projects and detailed endpoint scores.
    """
    from .pdf_score_fetcher import PDFScoreFetcher
    from seo_results.services import SeoScoreCalculator
    
    data = collect_full_seo_data(user)

    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
    out_path = os.path.join(settings.MEDIA_ROOT, f"{user.username}_seo_report_enhanced.xlsx")

    wb = Workbook()
    
    # =====================================================================
    # SHEET 1: SUBSCRIPTION/PLAN
    # =====================================================================
    ws = wb.active
    ws.title = "Subscription"

    bold = Font(bold=True)
    header_fill = PatternFill(start_color="D9EAF7", fill_type="solid")

    plan = data["plan"]
    rows = [
        ("User Email", user.email),
        ("Plan", plan.get("plan_name", "N/A")),
        ("Purchase Date", str(plan.get("purchase_date", "N/A"))[:10]),
        ("Expiry Date", str(plan.get("expiry_date", "N/A"))[:10]),
        ("Remaining Credits", plan.get("remaining_credits", 0)),
        ("Billing Cycle", plan.get("billing_cycle", "N/A")),
        ("Report Generated At", timezone.now().strftime('%Y-%m-%d %H:%M:%S')),
    ]

    for r in rows:
        ws.append(r)

    for cell in ws["A1:A7"]:
        cell[0].font = bold
        cell[0].fill = header_fill

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 50
    
    # =====================================================================
    # SHEET 2: PROJECTS SUMMARY
    # =====================================================================
    ws_summary = wb.create_sheet("Projects Summary")
    ws_summary.append(["Project Name", "Domain URL", "Overall Domain Score", "Status"])
    
    # Header styling
    for cell in ws_summary[1]:
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    # Fetch projects from DB to get IDs
    from .models import Project as DjangoProject
    projects_qs = DjangoProject.objects.filter(user=user).order_by('-created_at')
    
    for project in projects_qs:
        overall_domain_score = PDFScoreFetcher.get_overall_domain_score(project.id)
        status = "Excellent" if overall_domain_score >= 80 else "Good" if overall_domain_score >= 60 else "Average" if overall_domain_score >= 40 else "Poor"
        
        ws_summary.append([
            project.domain_name,
            project.domain_url,
            f"{overall_domain_score}/100",
            status
        ])
    
    ws_summary.column_dimensions["A"].width = 25
    ws_summary.column_dimensions["B"].width = 45
    ws_summary.column_dimensions["C"].width = 25
    ws_summary.column_dimensions["D"].width = 20

    # =====================================================================
    # SHEET 3: DETAILED PAGE SCORES
    # =====================================================================
    ws_pages = wb.create_sheet("Analyzed Pages")
    ws_pages.append(["Project", "Page URL", "Page Title", "Overall SEO Score", "Rating"])
    
    for cell in ws_pages[1]:
        cell.font = bold
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for project in projects_qs:
        pages_with_scores = PDFScoreFetcher.get_analyzed_pages_with_scores(project.id)
        
        for p in pages_with_scores:
            rating = SeoScoreCalculator.get_score_label(p['score'])
            ws_pages.append([
                project.domain_name,
                p['url'],
                p['title'],
                f"{p['score']}/100",
                rating
            ])
            
    ws_pages.column_dimensions["A"].width = 20
    ws_pages.column_dimensions["B"].width = 50
    ws_pages.column_dimensions["C"].width = 40
    ws_pages.column_dimensions["D"].width = 20
    ws_pages.column_dimensions["E"].width = 15

    wb.save(out_path)
    return out_path


# ============================================================
# 🔥 FCM NOTIFICATION HELPERS (CALLED FROM SEO ENDPOINTS)
# ============================================================

def notify_seo_analysis_complete(user, project_name, endpoint_count):
    """
    Notify user that SEO analysis is complete for a project
    Called when all endpoints are analyzed for a project
    """
    try:
        from .fcm_notifications import FCMNotificationService
        FCMNotificationService.send_seo_analysis_complete_notification(
            user=user,
            project_name=project_name,
            endpoint_count=endpoint_count
        )
    except Exception as e:
        print(f"❌ Error sending SEO completion notification: {str(e)}")


def notify_rank_changed(user, keyword, project_name, old_rank, new_rank):
    """
    Notify user that keyword ranking has changed
    Called when SERP rank check detects a rank change
    """
    try:
        from .fcm_notifications import FCMNotificationService
        FCMNotificationService.send_rank_changed_notification(
            user=user,
            keyword=keyword,
            project_name=project_name,
            old_rank=old_rank,
            new_rank=new_rank
        )
    except Exception as e:
        print(f"❌ Error sending rank change notification: {str(e)}")
