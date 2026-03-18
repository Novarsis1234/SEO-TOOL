"""
Content writing and image search services
Ported from main2.py FastAPI to Django
"""

import os
import json
import requests
from datetime import datetime
from typing import List
from pydantic import BaseModel

from .planner import BlogPlan
from .research import ResearchSource


class ContentWriter:
    """Writes blog content following plan"""
    
    def __init__(self, groq_api_key: str):
        self.api_key = groq_api_key
        self.base_url = "https://api.groq.com/openai/v1/chat/completions"
        self.model = "llama-3.3-70b-versatile"
    
    def write_content(
        self,
        plan: BlogPlan,
        topic: str,
        research_sources: List[ResearchSource]
    ) -> str:
        """Write full blog content following plan (without image placeholders)"""
        
        current_year = datetime.now().year
        
        # Build research context
        research_text = ""
        if research_sources:
            research_text = "\\n\\nRESEARCH SOURCES (cite these with [Source](url)):\\n"
            for src in research_sources[:15]:
                research_text += f"- {src.title}\\n  URL: {src.url}\\n  Info: {src.snippet[:200]}...\\n\\n"
        
        # Build section requirements
        sections_text = ""
        for section in plan.sections:
            sections_text += f"\\n<h3>{section.heading}</h3>\\n"
            sections_text += f"Goal: {section.goal}\\n"
            sections_text += f"Key points: {', '.join(section.key_points)}\\n"
            sections_text += f"Target: {section.target_words} words\\n\\n"
        
        prompt = f"""You are an expert {plan.tone} content writer.

Write a complete blog post following this exact plan.

TOPIC: {topic}
AUDIENCE: {plan.audience}
TONE: {plan.tone}
CURRENT YEAR: {current_year}

STRUCTURE TO FOLLOW:
{sections_text}

FAQ QUESTIONS:
{chr(10).join('- ' + q for q in plan.faq_questions)}

{research_text}

WRITING GUIDELINES:
1. Start with compelling introduction (2-3 paragraphs)
2. Write each section in order, covering ALL key points
3. Use {current_year-1}-{current_year} examples (use research sources)
4. Keep it {plan.tone} and appropriate for {plan.audience}
5. Add H3 subheadings within sections for better structure
6. Include FAQ section with clear H3 questions and answers
7. End with conclusion + call-to-action
8. DO NOT add image placeholders - user will add images later

CITATIONS:
- When using research sources, add [Source](url) links
- Example: "AI adoption grew 45% in 2025 [Source](https://example.com)"

⚠️ CRITICAL - OUTPUT FORMAT:
YOU MUST USE PURE HTML ONLY - NO MARKDOWN SYNTAX!
- Use <h3></h3> for main section headers (NOT ## markdown)
- Use <h4></h4> for subheadings
- Use <p></p> for all paragraphs
- NEVER use markdown syntax like ##, ###, **, *, etc.

Write the complete blog now:"""

        try:
            print("\\n✍️ Writing content...")
            
            response = requests.post(
                self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": f"You are an expert {plan.tone} content writer for {plan.audience} audience."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.8,
                    "max_tokens": 4000
                },
                timeout=90
            )
            
            response.raise_for_status()
            content = response.json()['choices'][0]['message']['content'].strip()
            
            print(f"✅ Content written: {len(content)} characters")
            
            return content
            
        except Exception as e:
            print(f"❌ Writing Error: {e}")
            raise
