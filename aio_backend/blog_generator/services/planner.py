"""
Blog planning service for blog generation
Ported from main2.py FastAPI to Django
"""

import os
import json
import requests
from datetime import datetime
from typing import List
from pydantic import BaseModel, Field

from .research import ResearchSource


class BlogSection(BaseModel):
    """Single blog section"""
    id: int
    heading: str
    goal: str
    key_points: List[str]
    target_words: int


class BlogPlan(BaseModel):
    """Complete blog structure plan"""
    title: str
    seo_title: str
    meta_description: str
    audience: str
    tone: str
    total_words: int
    sections: List[BlogSection]
    faq_questions: List[str] = Field(default_factory=list)


class BlogPlanner:
    """Creates structured blog plan WITHOUT image suggestions"""
    
    def __init__(self, groq_api_key: str):
        self.api_key = groq_api_key
        self.base_url = "https://api.groq.com/openai/v1/chat/completions"
        self.model = "llama-3.3-70b-versatile"
    
    def create_plan(
        self,
        topic: str,
        audience: str,
        goal: str,
        tone: str,
        length: str,
        keywords: List[str],
        research_sources: List[ResearchSource],
        notes: str = ""
    ) -> BlogPlan:
        """Create structured blog plan (user will add images later)"""
        
        word_counts = {
            "short": 800,
            "medium": 1600,
            "long": 2800
        }
        target_words = word_counts.get(length, 1600)
        
        current_year = datetime.now().year
        
        # Build research context
        research_context = ""
        if research_sources:
            research_context = "\\n\\nRESEARCH SOURCES (use these for current examples):\\n"
            for src in research_sources[:10]:
                research_context += f"- {src.title} ({src.url[:50]}...)\\n  {src.snippet[:150]}...\\n"
        
        prompt = f"""You are an expert blog planner.

Create a detailed structural plan for a blog post.

INPUTS:
- Topic: {topic}
- Audience: {audience}
- Goal: {goal}
- Tone: {tone}
- Target words: {target_words}
- Keywords: {', '.join(keywords) if keywords else 'none'}
- Notes: {notes or 'none'}
- Current year: {current_year}
{research_context}

PLANNING REQUIREMENTS:

1. Create 5-7 main sections
2. Each section should have:
   - Clear heading (H2 level)
   - Specific goal (what reader learns)
   - 3-5 key points to cover
   - Target word count (distribute {target_words} words)

3. FAQ: Generate 3-5 questions beginners would ask about {topic}

4. DO NOT suggest image keywords - user will add images themselves

TITLE CREATION: Match the audience type and create compelling, specific titles.

OUTPUT JSON ONLY:
{{
    "title": "Audience-specific title (70-90 chars)",
    "seo_title": "SEO-optimized title 55-60 chars with keywords",
    "meta_description": "Compelling meta 150-160 chars",
    "audience": "{audience}",
    "tone": "{tone}",
    "total_words": {target_words},
    "sections": [
        {{
            "id": 1,
            "heading": "Section heading",
            "goal": "What reader should learn",
            "key_points": ["point 1", "point 2", "point 3"],
            "target_words": 250
        }}
    ],
    "faq_questions": ["Question 1?", "Question 2?"]
}}
"""

        try:
            response = requests.post(
                self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": "You are an expert blog planner. Always return valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.7,
                    "max_tokens": 2000
                },
                timeout=60
            )
            
            response.raise_for_status()
            content = response.json()['choices'][0]['message']['content'].strip()
            
            # Clean JSON
            if content.startswith('```json'):
                content = content.replace('```json', '').replace('```', '').strip()
            elif content.startswith('```'):
                content = content.replace('```', '').strip()
            
            plan_dict = json.loads(content)
            plan = BlogPlan(**plan_dict)
            
            print(f"\\n📋 Blog Plan Created:")
            print(f"   Title: {plan.title}")
            print(f"   Sections: {len(plan.sections)}")
            
            return plan
            
        except Exception as e:
            print(f"❌ Planning Error: {e}")
            raise
