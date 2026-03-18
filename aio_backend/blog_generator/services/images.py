"""
Image search services for blog generation
Ported from main2.py FastAPI to Django
"""

import requests
from typing import List
from pydantic import BaseModel


class ImageOption(BaseModel):
    """Single image option for user to choose"""
    id: str
    thumbnail_url: str
    full_url: str
    width: int
    height: int
    downloads: int
    likes: int


class UserControlledImageService:
    """User searches and selects images themselves"""
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://pixabay.com/api/"
    
    def search_images(self, keyword: str, count: int = 10) -> List[ImageOption]:
        """Search Pixabay and return multiple options for user to choose"""
        
        print(f"\n🔍 Searching {count} image options for: {keyword}")
        
        try:
            response = requests.get(
                self.base_url,
                params={
                    "key": self.api_key,
                    "q": keyword,
                    "image_type": "photo",
                    "orientation": "horizontal",
                    "per_page": min(count, 20),  # Max 20
                    "safesearch": "true"
                },
                timeout=10
            )
            
            response.raise_for_status()
            data = response.json()
            
            hits = data.get('hits', [])
            
            images = []
            for hit in hits[:count]:
                images.append(ImageOption(
                    id=str(hit['id']),
                    thumbnail_url=hit['previewURL'],
                    full_url=hit['largeImageURL'],
                    width=hit['imageWidth'],
                    height=hit['imageHeight'],
                    downloads=hit['downloads'],
                    likes=hit['likes']
                ))
            
            print(f"✅ Found {len(images)} images")
            return images
            
        except Exception as e:
            print(f"❌ Image search error: {e}")
            return []
