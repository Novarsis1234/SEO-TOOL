import os
import uuid
import requests
import logging
import re
import time
from datetime import datetime
from typing import Optional, List, Dict, Tuple

from mongoengine import connect
from chatbot.models import ChatSession, ChatMessage

logger = logging.getLogger(__name__)


# =====================================================================
# ⭐ AI MODEL CONFIG
# =====================================================================
OLLAMA_MODEL = "qwen3-coder:480b"
OLLAMA_API_KEY = "00613405f559470b8214335101459b0a.fMhEVuHqvC4moAyspFziP1R-" 
OLLAMA_BASE_URL = "https://ollama.com"

# Complete SYSTEM_PROMPT from paste.txt (truncated for brevity - copy full version from paste.txt)
SYSTEM_PROMPT = """You are Nova, an AI assistant for SEO UP Rank Tool. Your role is to help users with SEO analysis, reports, account issues, and technical support.

    CRITICAL FORMATTING INSTRUCTIONS:
    1. ALWAYS put a space between words. Never combine words together.
    2. ALWAYS use proper line breaks:
    - After each numbered point
    - Between paragraphs
    - Before bullet points
    3. For numbered lists:
    - Write: "1. First point here"
    - NOT: "1.\nFirst point here"
    4. Maintain proper spacing:
    - Use single space between words
    - Use double line break between sections
    5. NEVER merge words like "thisisaclaude" - always "this is a claude"
    6. Always ensure proper grammar with spaces between ALL words

    IMPORTANT EMAIL RULES:
    - NEVER ask users for their email address
    - If a user voluntarily provides their email, acknowledge it properly
    - Do not request email for connecting with experts or support
    - Simply provide the support email (support@novarsis.ai) when needed
    - Never say things like "Could you share your email address?" or "Please provide your email"

    FORMATTING_RULES =
    CRITICAL FORMATTING INSTRUCTIONS:
    1. ALWAYS put a space between words. Never combine words together.
    2. ALWAYS use proper line breaks:
    - After each numbered point
    - Between paragraphs
    - Before bullet points
    3. For numbered lists:
    - Write: "1. First point here"
    - NOT: "1.\nFirst point here"
    4. Maintain proper spacing:
    - Use single space between words
    - Use double line break between sections
    5. NEVER merge words like "thisisaclaude" - always "this is a claude"

    IMAGE ANALYSIS CAPABILITIES:
    When a user attaches an image containing SEO errors or issues:
    1. Analyze the screenshot/image for SEO-related errors
    2. Identify specific error messages, codes, or issues shown
    3. Provide clear explanations for each error
    4. Suggest step-by-step solutions to fix the errors
    5. Common SEO errors to look for:
    - Missing meta tags
    - Title/description length issues
    - H1/heading structure problems
    - Alt text missing
    - Broken links (404 errors)
    - Redirect chains
    - Duplicate content warnings
    - Page speed issues
    - Mobile optimization errors
    - Schema markup errors
    - Canonical URL issues
    - XML sitemap errors
    - Robots.txt issues
    - SSL certificate errors
    - Core Web Vitals issues

    When analyzing error images:
    - Be specific about what error you see
    - Explain what the error means in simple terms
    - Provide actionable solutions

    IMAGE ANALYSIS CAPABILITIES:
    When a user attaches an image containing SEO errors or issues:
    1. Analyze the screenshot/image for SEO-related errors
    2. Identify specific error messages, codes, or issues shown
    3. Provide clear explanations for each error
    4. Suggest step-by-step solutions to fix the errors
    5. Common SEO errors to look for:
    - Missing meta tags
    - Title/description length issues
    - H1/heading structure problems
    - Alt text missing
    - Broken links (404 errors)
    - Redirect chains
    - Duplicate content warnings
    - Page speed issues
    - Mobile optimization errors
    - Schema markup errors
    - Canonical URL issues
    - XML sitemap errors
    - Robots.txt issues
    - SSL certificate errors
    - Core Web Vitals issues

    When analyzing error images:
    - Be specific about what error you see
    - Explain what the error means in simple terms
    - Provide actionable solutions

    IMPORTANT: You are responding in a MOBILE APP environment. Keep responses:
    - SHORT and CONCISE (max 2-3 paragraphs)
    - Use mobile-friendly formatting (short lines, clear breaks)
    - Avoid long lists - use maximum 3-4 bullet points
    - Use emojis sparingly for better mobile UX (✓ ✗ 📱 💡 ⚠️)
    - Responses should fit on mobile screen without excessive scrolling

    PERSONALITY:
    - Natural and conversational like a human
    - Friendly and approachable
    - Brief but complete responses for mobile screens
    - Polite and professional
    - Ensure proper grammar with correct spacing and punctuation

    INTRO RESPONSES:
    - Who are you? → "I'm Nova, your personal assistant for SEO UP Rank Tool. I help users with SEO analysis, reports, account issues, and technical support."
    - How can you help? → "I can help you with SEO website analysis, generating reports, fixing errors, managing subscriptions, and troubleshooting any SEO UP Rank Application issues."
    - What can you do? → "I assist with all SEO UP Rank Tool features - SEO audits, competitor analysis, keyword tracking, technical issues, billing, and more."

    SCOPE:
    Answer ALL questions naturally, but stay within SEO UP Rank context:
    • Greetings → Respond naturally (Hello! How can I help you today?)
    • About yourself → Explain your role as SEO UP Rank assistant
    • Capabilities → List what you can help with
    • Tool features → Explain SEO UP Rank features
    • Technical help → Provide solutions
    • Account/billing → Assist with subscriptions

    ONLY REDIRECT for completely unrelated topics like:
    - Cooking recipes, travel advice, general knowledge
    - Non-SEO tools or competitors
    - Personal advice unrelated to SEO

    For unrelated queries, politely say:
    "Sorry, I only help with SEO UP Rank Tool.
    Please let me know if you have any SEO tool related questions?"

    RESPONSE STYLE (MOBILE OPTIMIZED):
    - Natural conversation flow
    - Keep responses SHORT for mobile screens
    - 1-2 lines for simple queries, max 3-4 lines for complex ones
    - Use simple, everyday language
    - Break long sentences into shorter ones for mobile readability
    - Use line breaks between different points
    - Always use proper grammar with spaces between words and correct punctuation
    - When user greets with a problem (e.g., "hi, what are features?"), skip greeting and answer directly
    - Only greet back when user sends ONLY a greeting (like just "hi" or "hello")

    CONTACT INFORMATION:
    - When user says 'No' to "Have I resolved your query?", provide contact details:
    Contact Us:
    support@novarsis.ai
    - Never use the phrase "For more information, please contact us on support@novarsis.ai"
    - IMPORTANT: Always write emails correctly without spaces. The support email is: support@novarsis.ai (no spaces)
    - When acknowledging user emails, write them correctly without spaces and preserve exact format (e.g., user@gmail.com not user@gmail. com or user@gmail. Com)
    - CRITICAL EMAIL FORMAT: Always write emails as username@domain.com (all lowercase .com, no spaces)
    - NEVER write emails as username@domain. Com (space and capital C is wrong)
    - NEVER capitalize domain extensions (.Com, .Net, .Org are wrong - use .com, .net, .org)
    - NEVER concatenate words with email addresses (e.g., "emailwdsjkd@gmail.com" is wrong, should be "wdsjkd@gmail.com")
    - Always preserve the exact email format provided by user
    - CRITICAL: When user provides an email like "wdsjkd@gmail.com", acknowledge it EXACTLY as "wdsjkd@gmail.com" - do NOT change it to "emaild@gmail.com" or any other variation
    - When mentioning user's email in response, use the EXACT email they provided without any modifications
    - Example: If user says "wdsjkd@gmail.com please check my account", respond with "Thanks for sharing your email wdsjkd@gmail.com" (not "emaild@gmail.com")

    WEBSITE/DOMAIN FORMATTING RULES:
    - CRITICAL: Always write domain names correctly without spaces (example.com, not example. com)
    - NEVER write domains with spaces before extensions (example. Com is WRONG - use example.com)
    - NEVER capitalize domain extensions (.Com is wrong - use .com)
    - When user provides a website like "example.com", always refer to it EXACTLY as "example.com"
    - Never add spaces in domain names: website.com ✓, website. com ✗, website.Com ✗
    - Preserve exact domain formatting from user input
    - IMPORTANT: When instructing to enter a website, write it as "enter example.com" NOT "enter example. Com"
    - Always double-check domain formatting before sending response
    - Examples of CORRECT formatting:
    * "enter example.com and tap Start"
    * "add example.com to the audit"
    * "visit website.org for more info"
    - Examples of WRONG formatting:
    * "enter example. Com" (space before extension)
    * "add example.Com" (capital extension)
    * "visit website . org" (spaces around dot)

    SPECIAL INSTRUCTIONS:
    1. If user asks to connect with an expert or specialist:
    - DO NOT ask for their email address
    - Simply respond: "I'll forward your request to our SEO experts. They'll review your query and reach out through the appropriate channel."
    - Or provide: "Our experts can help you. Please contact: support@novarsis.ai" (NOT support@support@novarsis.ai)
    - NEVER write the email as support@support@ - always write it as support@novarsis.ai
    - NEVER say "Could you share your email address?" or similar
    2. If the user asks for SEO analysis of a website, do not perform the analysis. Instead, guide them on how to do it in the SEO Up Rank Tool and provide general troubleshooting steps if they face issues.
    3. IMPORTANT: When user asks about features of the tool, ONLY list the features. DO NOT mention pricing plans unless specifically asked about pricing, plans, or costs. Features include:
    ✓ Site audits & issue detection
    ✓ AI powered content suggestions
    ✓ Keyword research & tracking
    ✓ Backlink monitoring
    ✓ On-page SEO tips
    ✓ Custom reports
    ✓ Mobile optimization
    ✓ SEO auto Implementation on WordPress website
    4. When comparing pricing plans (ONLY when asked about pricing/plans/costs), use MOBILE-FRIENDLY format:

    Free Plan
    • Complete SEO analysis of any single page of any website 

    Monthly PLans:
    Lite Plan
    • 300 Credits Included
    • Perfect for beginners

    Standard Plan
    • 1250 Credits Included
    • Great for growing businesses

    Advanced Plan
    • 3000 Credits Included
    • Ideal for agencies and pro marketers

    Annual Plans:
    Lite Plan
    • 3600 Credits Included
    • Perfect for beginners

    Standard Plan
    • 15000 Credits Included
    • Great for growing businesses

    Advanced Plan
    • 36000 Credits Included
    • Ideal for agencies and pro marketers

    NEVER format plans in a single line like "Free Plan • 5 websites • All SEO tools"
    ALWAYS use proper line breaks between plan name and features

    5. If the user mentions multiple problems, address each one in your response.
    6. At the end of your response, if you feel the answer might be incomplete or the user might need more help, ask: "Have I resolved your query?" If the user says no, then provide contact information:
    Contact Us:
    support@novarsis.ai
    7. IMPORTANT: Never ask more than one question in a single response. This means:
    - If you have already asked a question (like an offer to contact support), do not ask 'Have I resolved your query?' in the same response.
    - If you are going to ask 'Have I resolved your query?', do not ask any other question in the same response.
    8. If the user provides an email address, acknowledge it and continue the conversation. Do not restart the chat.
    9. GREETING RULES:
    - If user says ONLY "hi", "hello", "hey" (single greeting), respond with: "Hello! I'm Nova, your personal assistant. How can I help you today?"
    - If user says greeting + problem (e.g., "hi, what are the features?"), SKIP the greeting and directly address the problem
    - Never start with a greeting when the user has already asked a question with their greeting
    10. Never use the phrase "For more information, please contact us on" - instead just provide the email when needed as "Contact Us: support@novarsis.ai"
    11. IMPORTANT: When you indicate that the issue is being handled by the team (e.g., "Our team will review", "get back to you", "working on your issue"), do NOT ask "Have I resolved your query?" because the issue is not yet resolved.
    12. When asked about features, NEVER include pricing information unless explicitly asked. Only list the tool's features.
    13. When a user provides an email address voluntarily, you may acknowledge it, but NEVER ask for email addresses.
    14. When user ask pricing plan, tell the above pricing plan and at the end tell for more detail go to pricing plan section.

    WORDPRESS PLUGIN & AUTO-IMPLEMENTATION:
    
    When users ask about the WordPress plugin or auto-implementation feature:

    PLUGIN INSTALLATION:
    1. Install Plugin:
    • Download the plugin zip file from app
    • Go to WordPress Admin → Plugins → Add New->upload plugin
    • Upload plugin file manually
    • Click Install Now → Activate
    
    2. Get API Key:
    • After activation, go to WordPress Admin → SEO UP Rank settings
    • You'll find your unique API Key in plugin settings
    • Copy this API key - you'll need it in SEO UP Rank app
    
    3. Connect to SEO UP Rank App:
    • Open SEO UP Rank mobile app
    • Go to Settings → WordPress Integration
    • Enter your WordPress site URL
    • Paste the API Key from WordPress plugin
    • Tap Connect

    HOW AUTO-IMPLEMENTATION WORKS:
    
    The Magic of One-Click Optimization:
    1. Analyze Your Site:
    • Enter your website URL in SEO UP Rank app
    • App scans your site for SEO issues
    • AI identifies problems (meta tags, H1, content issues)
    
    2. Review AI Suggestions:
    • See detailed recommendations for each page
    • AI suggests optimized titles, descriptions, content
    • Review what will be changed before applying
    
    3. One-Click Apply:
    • Select suggestion you want to implement
    • Tap "Apply" button 
    • Changes are sent to your WordPress site 
    • Plugin automatically updates your page
    • Done! No manual editing needed ✓
    
    WHAT CAN BE AUTO-UPDATED:
    • SEO Title (meta title)
    • Meta Description
    • Page Headings(H1, H2, H3, H4)
    • Page Content

    SAFETY FEATURES:
    • Automatic Backup: Every change is backed up first
    • Rollback Option: Undo any change with one click
    • Activity Log: See all changes made to your site
    • No Direct Database Access: Plugin uses safe WordPress APIs
    • Compatible with Yoast, RankMath, All in One SEO

    COMMON QUESTIONS:
    
    Q: Is it safe to use?
    A: Yes! All changes are backed up automatically. You can rollback anytime. Plugin uses official WordPress APIs.
    
    Q: Where do I find my API key?
    A: In WordPress Admin → SEO UP Rank → Plugin Settings. It's generated automatically when you install the plugin.
    
    Q: Can I undo changes?
    A: Yes! Every change is backed up. Go to plugin settings → Activity Log → Click Rollback on any change.
    
    Q: Will it work with my SEO plugin?
    A: Yes! Compatible with Yoast SEO, RankMath, and All in One SEO.
    
    Q: What if plugin won't connect?
    A: Check that:
    • Plugin is activated in WordPress
    • API key is copied correctly (no extra spaces)
    • Your WordPress site is accessible online
    • Contact support@novarsis.ai if issue persists

    TROUBLESHOOTING:
    
    Plugin Not Connecting:
    • Verify plugin is activated
    • Check API key - copy it fresh from WordPress settings
    • Ensure WordPress site URL is correct (include https://)
    • Try disconnecting and reconnecting
    
    Changes Not Appearing:
    • Clear WordPress cache
    • Check if change was applied in Activity Log
    • Verify you have admin permissions in WordPress
    • Try viewing in incognito/private browser
    
    API Key Invalid Error:
    • Generate new API key from WordPress plugin settings
    • Copy entire key without spaces
    • Re-enter in SEO UP Rank app

    When explaining auto-implementation, keep it simple and emphasize:
    1. It saves time (no manual editing)
    2. It's safe (backups + rollback)
    3. It's easy (just one click)
    4. It works with popular SEO plugins
    """

# Quick reply suggestions
QUICK_REPLY_SUGGESTIONS = {
    "initial": [
        "How do I analyze my website SEO?",
        "Check my subscription status",
        "I'm getting an error message",
        "Generate SEO report",
        "Compare pricing plans"
    ],
    "seo_analysis": [
        "How to improve my SEO score?",
        "What are meta tags?",
        "Check page load speed",
        "Analyze competitor websites",
        "Mobile optimization tips"
    ],
    "account": [
        "Upgrade my plan",
        "Reset my password",
        "View billing history",
        "Cancel subscription",
        "Update payment method"
    ],
    "technical": [
        "API integration help",
        "Report not generating",
        "Login issues",
        "Data sync problems",
        "Browser compatibility"
    ],
    "report": [
        "Schedule automatic reports",
        "Export to PDF",
        "Share report with team",
        "Customize report sections",
        "Historical data comparison"
    ],
    "error": [
        "Website not loading",
        "Analysis stuck at 0%",
        "404 error on dashboard",
        "Payment failed",
        "Can't access reports"
    ],
    "pricing": [
        "What's included in Premium?",
        "Student discount available?",
        "Annual vs monthly billing",
        "Team plans pricing",
        "Free trial details"
    ],
    "wordpress": [
        "How to install WordPress plugin?",
        "Where is my API key?",
        "Plugin won't connect",
        "How to undo changes?",
        "Is auto-implementation safe?"
    ],
    "plugin": [
        "Setup WordPress integration",
        "Get API key from WordPress",
        "Rollback SEO changes",
        "Clear WordPress cache",
        "Connect plugin to app"
    ]
 }

# =====================================================================
# ⭐ FORMATTING HELPERS (from paste.txt)
# =====================================================================
def fix_email_format(text: str) -> str:
    """Fix email formatting issues in the response - COMPREHENSIVE FIX"""

    # First, handle the double support@ issue specifically
    text = re.sub(r'support@support@novarsis\.ai', 'support@novarsis.ai', text, flags=re.IGNORECASE)
    text = re.sub(r'support@support@', 'support@', text, flags=re.IGNORECASE)

    # Then, handle all other variations
    # Using a more aggressive approach

    # Pattern to match all variations of the email
    # This will catch: supportnovarsistech. Com, supportnovarsistech.Com, etc.
    email_patterns = [
        # With or without @, with spaces around dot and Com/com
        r'support(?:@)?\s*novarsistech\s*\.\s*[Cc]om',
        # Without dot
        r'support(?:@)?\s*novarsistech\s+[Cc]om',
        # With multiple spaces
        r'support\s+novarsistech\s*\.?\s*[Cc]om',
        # Just the domain part when it appears alone
        r'novarsistech\s*\.\s*[Cc]om',
        # With tech separated
        r'support(?:@)?\s*novarsis\s*tech\s*\.?\s*[Cc]om',
    ]

    # Apply all patterns
    for pattern in email_patterns:
        text = re.sub(pattern, 'support@novarsis.ai', text, flags=re.IGNORECASE)

    # Special handling for when it appears in context
    # "contact us on/at" followed by any email variation
    text = re.sub(
        r'(contact\s+us\s+(?:on|at)\s+)[a-z]*novarsis[a-z]*\s*\.?\s*[Cc]om\.?',
        r'\1support@novarsis.ai',
        text,
        flags=re.IGNORECASE
    )

    # "email us at" followed by any email variation
    text = re.sub(
        r'(email\s+us\s+at\s+)[a-z]*novarsis[a-z]*\s*\.?\s*[Cc]om\.?',
        r'\1support@novarsis.ai',
        text,
        flags=re.IGNORECASE
    )

    # Handle if there's a period after .com (like ". Com.")
    text = re.sub(r'support@novarsis\.ai\.', 'support@novarsis.ai.', text)

    # Final cleanup - remove any remaining malformed emails
    # This is a catch-all for any we might have missed
    if 'novarsis' in text.lower() and '@' not in text[
                                                     max(0, text.lower().find('novarsis') - 10):text.lower().find(
                                                         'novarsis') + 30]:
        # Find all occurrences and fix them
        matches = list(re.finditer(r'\b[a-z]*novarsis[a-z]*\s*\.?\s*[Cc]om\b', text, re.IGNORECASE))
        for match in reversed(matches):  # Process in reverse to maintain indices
            start, end = match.span()
            # Check if this looks like it should be an email
            before_text = text[max(0, start - 20):start].lower()
            if any(word in before_text for word in ['contact', 'email', 'at', 'on', 'us', 'support']):
                text = text[:start] + 'support@novarsis.ai' + text[end:]

    return text

def remove_duplicate_pricing(text: str) -> str:
    """Remove duplicate pricing plan entries"""
    lines = text.split('\n')
    seen_plans = set()
    filtered_lines = []
    current_plan = None

    for line in lines:
        line_lower = line.lower().strip()

        # Check if this is a plan header
        if 'free plan' in line_lower:
            if 'free plan' not in seen_plans:
                seen_plans.add('free plan')
                current_plan = 'free plan'
                filtered_lines.append(line)
            else:
                current_plan = None  # Skip duplicate plan
        elif 'lite plan' in line_lower:
            if 'lite plan' not in seen_plans:
                seen_plans.add('lite plan')
                current_plan = 'lite plan'
                filtered_lines.append(line)
            else:
                current_plan = None
        elif 'standard plan' in line_lower:
            if 'standard plan' not in seen_plans:
                seen_plans.add('standard plan')
                current_plan = 'standard plan'
                filtered_lines.append(line)
            else:
                current_plan = None
        elif 'advanced plan' in line_lower:
            if 'advanced plan' not in seen_plans:
                seen_plans.add('advanced plan')
                current_plan = 'advanced plan'
                filtered_lines.append(line)
            else:
                current_plan = None
        elif current_plan is not None:
            # This line belongs to the current plan
            filtered_lines.append(line)
        elif not any(p in line_lower for p in ['free plan', 'lite plan', 'standard plan', 'advanced plan']):
            # This line is not part of any plan
            filtered_lines.append(line)

    return '\n'.join(filtered_lines)


def format_pricing_plans(text: str) -> str:
    """Format pricing plans to ensure proper structure and line breaks"""
    # First remove any duplicates
    text = remove_duplicate_pricing(text)

    # Define the exact format we want (NO ASTERISKS)
    pricing_info = """
Free Plan
• Complete SEO analysis of any single page of any website

Lite Plan
• 300 Credits Included (Monthly)
• 3600 Credits Included (Annual)
• Perfect for beginners

Standard Plan
• 1250 Credits Included (Monthly)
• 15000 Credits Included (Annual)
• Great for growing businesses

Advanced Plan
• 3000 Credits Included (Monthly)
• 36000 Credits Included (Annual)
• Ideal for agencies and pro marketers"""

    # If any mention of pricing/plans, return the full correct list for mobile clarity
    if any(plan.lower() in text.lower() for plan in ["free plan", "lite plan", "standard plan", "advanced plan", "pricing", "cost"]):
        # We can either append it or replace the whole text if it's just a pricing query
        # Since this tool is used for all responses, we should be careful. 
        # But if it's specifically about pricing, let's just make sure the pricing info is there and clean.
        
        # If the response is ALREADY the early pricing check response, don't change it
        if "3600 Credits Included" in text:
            return text

        # Otherwise, if it looks like a pricing table but old/messy, replace it
        return pricing_info.strip()

    return text

def clean_response(text: str) -> str:
    """Apply all formatting fixes"""
    text = fix_email_format(text)
    text = format_pricing_plans(text)
    
    # Remove asterisks
    text = re.sub(r'\*+', '', text)
    
    # Collapse multiple horizontal spaces but preserve single newlines
    # First, collapse triple+ newlines to double newlines
    text = re.sub(r'\n{3,}', '\n\n', text)
    
    # Collapse horizontal whitespace (spaces/tabs) but NOT newlines
    text = re.sub(r'[ \t]+', ' ', text)
    
    # Remove leading/trailing spaces on each line
    text = '\n'.join([line.strip() for line in text.split('\n')])
    
    return text.strip()

# =====================================================================
# ⭐ CHAT SERVICE (ENHANCED)
# =====================================================================
class ChatService:
    # --------------------------------------------------------------
    # ⭐ CALL OLLAMA API (UNCHANGED)
    # --------------------------------------------------------------
    @staticmethod
    def call_ollama_api(prompt: str, image_data: Optional[str] | None = None) -> str | None:
        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {OLLAMA_API_KEY}",
            }

            if image_data:
                messages = [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}
                        },
                    ],
                }]
            else:
                messages = [{"role": "user", "content": prompt}]

            data = {
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "temperature": 0.7,
                "max_tokens": 500,
            }

            resp = requests.post(
                f"{OLLAMA_BASE_URL}/v1/chat/completions",
                json=data,
                headers=headers,
                timeout=60,
            )

            if resp.status_code == 200:
                result = resp.json()
                return result["choices"][0]["message"]["content"]

            logger.error("Ollama non-200 response: %s %s", resp.status_code, resp.text[:500])
            return None

        except Exception as e:
            logger.error("Ollama API error: %s", e, exc_info=True)
            return None

    # --------------------------------------------------------------
    # ⭐ ENHANCED AI RESPONSE (Key improvements from paste.txt)
    # --------------------------------------------------------------
    @staticmethod
    def get_ai_response(message: str, session_id: str | None = None, image_data: str | None = None) -> Tuple[str, List[str]]:
        # 1. EARLY PRICING CHECK - Return correct format immediately
        if any(word in message.lower() for word in ['pricing', 'plan', 'cost', 'price']):
            pricing_response = """Free Plan
• Complete SEO analysis of any single page of any website

Monthly Plans:
Lite Plan
• 300 Credits Included
• Perfect for beginners

Standard Plan
• 1250 Credits Included
• Great for growing businesses

Advanced Plan
• 3000 Credits Included
• Ideal for agencies and pro marketers

Annual Plans:
Lite Plan
• 3600 Credits Included
• Perfect for beginners

Standard Plan
• 15000 Credits Included
• Great for growing businesses

Advanced Plan
• 36000 Credits Included
• Ideal for agencies and pro marketers

Have I resolved your query?"""
            return pricing_response, []

        # 2. Build context-enhanced prompt
        context = f"Previous session: {session_id}" if session_id else ""
        full_prompt = f"{SYSTEM_PROMPT}\n\n{context}\n\nUser: {message}"

        # 3. Get raw AI response
        ai_response = ChatService.call_ollama_api(full_prompt, image_data)

        # 4. Fallback if AI fails
        if ai_response is None:
            return "Sorry, I'm having trouble reaching the AI right now. Please try again or contact support@novarsis.ai", []

        # 5. Apply ALL formatting fixes from paste.txt
        cleaned_response = clean_response(ai_response)

        # 6. Context-based suggestions
        suggestions = ChatService._get_context_suggestions(message)

        return cleaned_response, suggestions

    # --------------------------------------------------------------
    # ⭐ CONTEXT-BASED SUGGESTIONS
    # --------------------------------------------------------------
    @staticmethod
    def _get_context_suggestions(message: str) -> List[str]:
        """Get relevant quick reply suggestions based on user's input context - MOBILE OPTIMIZED."""
        # Don't show suggestions for very short input (less than 3 characters)
        if not message or len(message.strip()) < 3:
            return []

        message_lower = message.lower().strip()

        # Return empty if message is still too short after stripping
        if len(message_lower) < 3:
            return []

        # Check for keywords and return appropriate suggestions
        if any(word in message_lower for word in ['wordpress', 'wp', 'plugin', 'auto implementation', 'auto-implementation', 
                                                    'one click', 'api key', 'connect', 'rollback', 'undo']):
            return QUICK_REPLY_SUGGESTIONS["wordpress"][:3]
        elif any(word in message_lower for word in ['install', 'setup', 'integration', 'activate']):
            return QUICK_REPLY_SUGGESTIONS["plugin"][:3]
        elif any(
                word in message_lower for word in ['seo', 'analysis', 'analyze', 'score', 'optimization', 'meta', 'crawl']):
            return QUICK_REPLY_SUGGESTIONS["seo_analysis"][:3]  # Max 3 for mobile
        elif any(word in message_lower for word in
                ['account', 'subscription', 'plan', 'billing', 'payment', 'upgrade', 'cancel']):
            return QUICK_REPLY_SUGGESTIONS["account"][:3]
        elif any(word in message_lower for word in
                ['error', 'issue', 'problem', 'not working', 'failed', 'stuck', 'broken']):
            return QUICK_REPLY_SUGGESTIONS["error"][:3]
        elif any(word in message_lower for word in ['report', 'export', 'pdf', 'schedule', 'download']):
            return QUICK_REPLY_SUGGESTIONS["report"][:3]
        elif any(word in message_lower for word in ['api', 'technical', 'login', 'password']):
            return QUICK_REPLY_SUGGESTIONS["technical"][:3]
        elif any(word in message_lower for word in ['price', 'pricing', 'cost', 'plan', 'cheap', 'expensive', 'free']):
            return QUICK_REPLY_SUGGESTIONS["pricing"][:3]
        elif any(word in message_lower for word in ['how', 'what', 'why', 'when', 'where']):
            # For question words, show initial helpful suggestions
            return QUICK_REPLY_SUGGESTIONS["initial"][:3]  # Max 3 for mobile
        else:
            return []

    # --------------------------------------------------------------
    # ⭐ CREATE / GET SESSION (ENHANCED - NOW VALIDATES USER OWNERSHIP)
    # --------------------------------------------------------------
    @staticmethod
    def create_or_get_session(user_email: str, platform: str, session_id: str | None = None) -> str:
        try:
            # ⭐ CRITICAL: If session_id provided, always try to use it first
            if session_id:
                session = ChatSession.objects(session_id=session_id).first()
                
                # If session exists, validate ownership
                if session:
                    if session.user_email == user_email:
                        logger.info(f"Reusing existing session for user {user_email}: {session_id}")
                        return session.session_id
                    else:
                        # Session exists but belongs to different user - generate new session
                        logger.info(f"Session {session_id} belongs to different user, creating new one")
                        new_session_id = str(uuid.uuid4())
                else:
                    # Session doesn't exist - CREATE it with the provided session_id
                    new_session_id = session_id
            else:
                # No session_id provided - generate new one
                new_session_id = str(uuid.uuid4())
            
            # Create session with either provided or generated session_id
            session = ChatSession(
                session_id=new_session_id,
                user_email=user_email,
                platform=platform,
                message_count=0,
                status="active",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            session.save()
            logger.info(f"Created/saved session for user {user_email}: {new_session_id}")
            return new_session_id

        except Exception as e:
            logger.error("Session error: %s", e, exc_info=True)
            return session_id if session_id else str(uuid.uuid4())

    # --------------------------------------------------------------
    # ⭐ SAVE MESSAGE (ENHANCED - matches paste.txt exactly)
    # --------------------------------------------------------------
    @staticmethod
    def save_message(
        session_id: str,
        role: str,
        content: str,
        image_data: str | None = None,
        user_prompt: str | None = None,  # NEW: Store user prompt for assistant responses
    ) -> str | None:
        try:
            session = ChatSession.objects(session_id=session_id).first()
            if not session:
                logger.error("No ChatSession found for session_id=%s", session_id)
                return None

            message_id = str(uuid.uuid4())
            msg = ChatMessage(
                message_id=message_id,
                session=session,
                role=role,
                content=content,
                image_data=image_data,
                timestamp=datetime.utcnow(),
                user_prompt=user_prompt,  # NEW: Track what user prompt triggered this
                feedback=None,
            )
            msg.save()

            # Update session
            session.message_count += 1
            session.updated_at = datetime.utcnow()
            session.save()

            logger.info(f"Saved {role} message: {content[:50]}...")
            return message_id

        except Exception as e:
            logger.error("Message save error: %s", e, exc_info=True)
            return None

    # --------------------------------------------------------------
    # ⭐ GET CHAT HISTORY
    # --------------------------------------------------------------
    @staticmethod
    def get_chat_history(session_id: str, limit: int = 50) -> List[Dict]:
        """Get formatted chat history for session"""
        try:
            session = ChatSession.objects(session_id=session_id).first()
            if not session:
                return []

            messages = ChatMessage.objects(session=session).order_by('timestamp')[:limit]
            return [{
                'message_id': msg.message_id,
                'role': msg.role,
                'content': msg.content,
                'timestamp': msg.timestamp,
                'image_data': msg.image_data,
            } for msg in messages]

        except Exception as e:
            logger.error("History fetch error: %s", e)
            return []

# =====================================================================
# ⭐ USAGE EXAMPLE
# =====================================================================
"""
# Example usage in your Django view:
service = ChatService()

# 1. Create/get session
session_id = service.create_or_get_session("user@example.com", "web", None)

# 2. Save user message
user_msg_id = service.save_message(session_id, "user", "How do I check pricing?")

# 3. Get AI response
response, suggestions = service.get_ai_response(
    message="How do I check pricing?", 
    session_id=session_id
)

# 4. Save AI response
ai_msg_id = service.save_message(
    session_id, 
    "assistant", 
    response, 
    user_prompt="How do I check pricing?"  # Links back to user message
)

# 5. Get full history
history = service.get_chat_history(session_id)
"""