"""
Research services for blog generation
Ported from main2.py FastAPI to Django
"""

import os
import json
import requests
from datetime import datetime
from typing import List, Dict, Any
from pydantic import BaseModel


class ResearchSource(BaseModel):
    """Single research source from Tavily"""
    title: str
    url: str
    snippet: str
    published_at: str | None = None


class ResearchRouter:
    """Automatically decides if web research is needed"""
    
    def __init__(self, groq_api_key: str):
        self.api_key = groq_api_key
        self.base_url = "https://api.groq.com/openai/v1/chat/completions"
        self.model = "llama-3.3-70b-versatile"
    
    def decide_research(self, topic: str, goal: str, audience: str) -> Dict[str, Any]:
        """
        Auto-detect if research needed
        
        Returns:
        {
            "needs_research": bool,
            "mode": "closed_book" | "hybrid" | "open_book",
            "reason": str,
            "queries": [str]
        }
        """
        
        current_year = datetime.now().year
        
        prompt = f"""You are a research router for a blog generator.

Topic: {topic}
Goal: {goal}
Audience: {audience}
Current year: {current_year}

Decide if web research is needed BEFORE writing.

MODES:
1. "closed_book" (needs_research=false)
   - Evergreen topics that don't change (basics, fundamentals, how-to guides)
   - Examples: "What is SEO?", "Python for loops", "Meditation benefits"

2. "hybrid" (needs_research=true) 
   - Evergreen concepts BUT need current examples/tools/statistics
   - Examples: "AI applications", "Best SEO tools", "Mobile app trends"
   - Need: Latest tool names, 2025-2026 statistics, current examples

3. "open_book" (needs_research=true)
   - Volatile topics, news, latest updates, pricing, policies
   - Examples: "AI news this week", "2026 market trends", "Latest Google algorithm"
   - Need: Very recent information (last 7-30 days)

If needs_research=true, generate 3-5 focused search queries.

Return ONLY JSON:
{{
    "needs_research": true/false,
    "mode": "closed_book" | "hybrid" | "open_book",
    "reason": "Brief explanation why",
    "queries": ["query 1", "query 2", ...]
}}"""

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
                        {"role": "system", "content": "You are a research routing expert. Always return valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 500
                },
                timeout=30
            )
            
            response.raise_for_status()
            content = response.json()['choices'][0]['message']['content'].strip()
            
            # Clean JSON
            if content.startswith('```json'):
                content = content.replace('```json', '').replace('```', '').strip()
            elif content.startswith('```'):
                content = content.replace('```', '').strip()
            
            decision = json.loads(content)
            
            print(f"📊 Research Router Decision:")
            print(f"   Mode: {decision['mode']}")
            print(f"   Research Needed: {decision['needs_research']}")
            print(f"   Reason: {decision['reason']}")
            
            return decision
            
        except Exception as e:
            print(f"❌ Router Error: {e}")
            # Fallback: no research
            return {
                "needs_research": False,
                "mode": "closed_book",
                "reason": "Router error - defaulting to closed book",
                "queries": []
            }


class TavilyResearcher:
    """Web research using Tavily API"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
    
    def search(self, queries: List[str], max_results: int = 5) -> List[ResearchSource]:
        """
        Search multiple queries and return sources
        """
        
        if not self.api_key:
            print("⚠️ Tavily API key not set - skipping research")
            return []
        
        try:
            from langchain_community.tools.tavily_search import TavilySearchResults
            
            tool = TavilySearchResults(
                api_key=self.api_key,
                max_results=max_results
            )
            
            all_sources = []
            
            for query in queries[:5]:  # Max 5 queries
                print(f"🔍 Searching: {query}")
                
                try:
                    results = tool.invoke({"query": query})
                    
                    for r in results:
                        source = ResearchSource(
                            title=r.get('title', ''),
                            url=r.get('url', ''),
                            snippet=r.get('content', r.get('snippet', ''))[:300],
                            published_at=r.get('published_date') or r.get('published_at')
                        )
                        all_sources.append(source)
                        
                except Exception as e:
                    print(f"   ⚠️ Query failed: {e}")
                    continue
            
            # Deduplicate by URL
            seen_urls = set()
            unique_sources = []
            for source in all_sources:
                if source.url and source.url not in seen_urls:
                    seen_urls.add(source.url)
                    unique_sources.append(source)
            
            print(f"✅ Found {len(unique_sources)} unique sources")
            return unique_sources[:15]  # Max 15 sources
            
        except ImportError:
            print("⚠️ langchain_community not installed - install: pip install langchain-community")
            return []
        except Exception as e:
            print(f"❌ Tavily search error: {e}")
            return []
