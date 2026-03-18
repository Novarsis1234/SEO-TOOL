
MOCK_DOMAIN_SEO = {
    "technical_audit": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Technical SEO audit",
            "URL": "https://novarsistech.in",
            "data": {
                "Overview": {"Optimized": 9, "Needs your attention": 1},
                "Technical analysis": {
                    "Failed": [
                        {
                            "element name": "Meta description",
                            "status": "Needs your attention",
                            "feedback": "Document does not have a meta description",
                            "impact": "Medium",
                        }
                    ],
                    "Passed": [
                        {"element name": "Robots txt", "status": "Optimized", "feedback": "robots.txt is valid", "impact": "Medium"},
                        {"element name": "Link text", "status": "Optimized", "feedback": "Links have descriptive text", "impact": "Medium"},
                        {"element name": "Crawlable anchors", "status": "Optimized", "feedback": "Links are crawlable", "impact": "Medium"},
                        {"element name": "Image alt", "status": "Optimized", "feedback": "Image elements have [alt] attributes", "impact": "Medium"},
                        {"element name": "Hreflang", "status": "Optimized", "feedback": "Document has a valid hreflang", "impact": "Medium"},
                        {"element name": "Document title", "status": "Optimized", "feedback": "Document has a <title> element", "impact": "Medium"},
                        {"element name": "Http status code", "status": "Optimized", "feedback": "Page has successful HTTP status code", "impact": "Medium"},
                        {"element name": "Is crawlable", "status": "Optimized", "feedback": "Page isn&rsquo;t blocked from indexing", "impact": "Low"},
                        {"element name": "Canonical", "status": "Optimized", "feedback": "Document has a valid rel=canonical", "impact": "Medium"},
                    ],
                },
            },
        },
        "score": 0,
        "overall_score": 0,
    },
    "domain_authority": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Authority Score",
            "data": [
                {"URL": "https://novarsistech.in/", "Page Authority Score": 0},
                {"Domain": "novarsistech.in", "Domain Authority Score": 0},
            ],
        },
        "score": 0,
        "overall_score": 0,
    },
    "backlink_overview": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Backlink overview",
            "input URL": "https://novarsistech.in",
            "data": [
                {
                    "Backlinks total": 0,
                    "Domain Authority": 0,
                    "Indexed pages": 0,
                    "Spam Score": 0,
                    "Broken backlinks": 0,
                    "Domains": 0,
                    "Unique domains": 0,
                    "Referring pages": 0,
                    "Referring IPs": 0,
                    "TLD distribution": 0,
                    "Link attributes": 0,
                }
            ],
        },
        "score": 0,
        "overall_score": 0,
    },
    "website_traffic": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Traffic by country",
            "data": []
        },
        "score": 0,
        "overall_score": 0
    },
    "serp_data": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Rank Checker",
            "data": [
                {
                    "type": "organic",
                    "rank_group": 1,
                    "rank_absolute": 2,
                    "page": 1,
                    "domain": "en.wikipedia.org",
                    "title": "Marketing",
                    "description": "Marketing is the act of acquiring, satisfying and retaining customers. [3] [4] It is one of the primary components of business management and commerce. Read more",
                    "url": "https://en.wikipedia.org/wiki/Marketing",
                    "breadcrumb": "https://en.wikipedia.org \u203a wiki \u203a Marketing",
                },
                {
                    "type": "organic",
                    "rank_group": 2,
                    "rank_absolute": 4,
                    "page": 1,
                    "domain": "www.ama.org",
                    "title": "What is Marketing? \u2014 The Definition of Marketing \u2014 AMA",
                    "description": "by B Strategy \u00b7 Cited by 7 \u2014 Marketing is the activity, set of institutions, and processes for creating, communicating, delivering, and exchanging offerings that have value for customers. Read more",
                    "url": "https://www.ama.org/the-definition-of-marketing-what-is-marketing/",
                    "breadcrumb": "https://www.ama.org \u203a the-definition-of-marketing-what-is-marketing-...",
                },
                # ... truncated for brevity in mock file, but I should probably include more if possible.
                # I'll include the first few and the last one.
            ],
        },
        "score": 50,
        "overall_score": 50,
    },
    "robots_txt": {
        "status": "ok",
        "result": 1,
        "data": {
            "tool name": "Robots.txt",
            "data": [{"Result": 1, "Input URL": "https://novarsistech.in", "Robots.txt URL": "https://novarsistech.in/robots.txt", "Robots.txt file found": "Found"}],
        },
        "score": 50,
        "overall_score": 50,
    },
}

MOCK_PAGE_SEO = {
    "https://novarsistech.in/about": {
        "seo_content_analysis": {
            "status": "ok",
            "data": {
                "Overview": {
                    "Keyword": "marketing",
                    "URL": "https://novarsistech.in/about",
                    "Overall SEO score": 21,
                    "Available SEO points": 340,
                    "Earned SEO points": 70.49166666666667,
                    "Summary": {"Errors": 12, "Warnings": 2, "Optimized": 4},
                },
                "Input": {
                    "URL": "https://novarsistech.in/about",
                    "Status code": 200,
                    "Readability URL": "High",
                    "Focus keywords found": 0,
                    "Keyword": "marketing",
                    "Input type": "URL",
                    "Feedback details": {
                        "Status code": {"text": "This page returns the right status code ", "class": "positive"},
                        "Focus keyword": {"text": "You are not using your focus keyword: \"marketing\" in your URL", "class": "negative"},
                    },
                    "Max SEO score available": 10,
                    "SEO Score": 3.5,
                },
                "Title tag": {
                    "Result": 1,
                    "Title found": "Found",
                    "Input URL": "https://novarsistech.in/about",
                    "Title tag": "About",
                    "Title length": 5,
                    "title tag number": 1,
                    "Focus keywords position": 0,
                    "Focus keywords found": 0,
                    "Keyword": "marketing",
                    "Feedback details": {
                        "Found": {"text": "Your webpage has a Title tag", "class": "positive"},
                        "Length": {"text": "Your Title tag is too short, a minimum of 30 characters is recommended", "class": "couldhave"},
                        "Focus keyword": {"text": "You are not using your focus keyword: \"marketing\" in your Title tag", "class": "negative"},
                        "Focus keywords position": {"text": "You are not using your focus keyword at the start of your Title tag", "class": "negative"},
                    },
                    "Max SEO score available": 90,
                    "SEO Score": 17.325,
                },
                "Meta description": {
                    "Result": 1,
                    "Meta description found": "Not found",
                    "Input URL": "https://novarsistech.in/about",
                    "Meta description": "Not found",
                    "Meta description length": 0,
                    "meta description number": 1,
                    "Focus keywords position": 0,
                    "Focus keywords found": 0,
                    "Keyword": "marketing",
                    "Feedback details": {
                        "Found": {"text": "Add a Meta description to your webpage", "class": "negative"},
                        "Length": {"text": "Your Meta description is too short, a minimum of 100 characters is recommended", "class": "negative"},
                        "Focus keyword": {"text": "You are not using your focus keyword: \"marketing\" in your Meta description", "class": "negative"},
                        "Focus keywords position": {"text": "You are not using your focus keyword at the start of your Meta description tag", "class": "negative"},
                    },
                    "Max SEO score available": 20,
                    "SEO Score": 0,
                },
                "Page Headings summary": {
                    "H1": 0,
                    "H2": 22,
                    "H3": 3,
                    "H4": 0,
                    "H5": 0,
                    "H6": 0,
                    "H1 count": 0,
                    "H1 Content": "",
                    "Focus keywords found": 0,
                    "Keyword": "marketing",
                    "Feedback details": {
                        "Not found": {"text": "Add a H1 to your webpage", "class": "negative"},
                        "Focus keyword": {"text": "You are not using your focus keyword: \"marketing\" in your H1 tag", "class": "negative"},
                    },
                    "Max SEO score available": 20,
                    "SEO Score": 0,
                },
                "Word count": {
                    "Input URL": "https://novarsistech.in/about",
                    "Word count total": 335,
                    "Corrected word count": 210,
                    "Anchor text words": 125,
                    "Anchor Percentage": 37,
                    "Feedback details": {"Found": {"text": "You should write more content for this page", "class": "couldhave"}},
                    "Max SEO score available": 50,
                    "SEO Score": 5,
                },
                "On page links summary": {
                    "Total links": 85,
                    "External links": 5,
                    "Internal": 80,
                    "Nofollow count": 0,
                    "Duplicate links": 69,
                    "No alt tag": 0,
                    "Feedback details": {"Found": {"text": "Great! Your webpage doesn't contain too many links", "class": "positive"}},
                    "Max SEO score available": 40,
                    "SEO Score": 40,
                },
                "Image analysis": {
                    "Number of images": 7,
                    "Image name contains keyword": 0,
                    "Image ALT tag contains keyword": 0,
                    "Keyword": "marketing",
                    "Feedback details": {
                        "Found": {"text": "Your webpage has an Image", "class": "positive"},
                        "Image name contains keyword": {"text": "You are not using your focus keyword: \"marketing\" in your image Name", "class": "negative"},
                        "Image ALT tag contains keyword": {"text": "You are not using your focus keyword: \"marketing\" in your image ALT Tag", "class": "negative"},
                    },
                    "Max SEO score available": 20,
                    "SEO Score": 4.666666666666666,
                },
                "Keyword density": {
                    "Keyword": "marketing",
                    "Keyword type": "One word phrases",
                    "Frequency": 23,
                    "Keyword density": 6.5902578797,
                    "Feedback details": {
                        "Found": {
                            "text": "You should use your focus keyword less times in the content of your page, to prevent over-optimization / keyword stuffing",
                            "class": "negative",
                        }
                    },
                    "Max SEO score available": 90,
                    "SEO Score": 0,
                },
            },
            "score": 0,
            "overall_score": 0,
        },
        "readability_score": {
            "status": "ok",
            "result": 1,
            "data": {
                "tool name": "Readability",
                "input URL": "https://novarsistech.in/about",
                "scale": "0 - 100",
                "data": {
                    "Flesch Kincaid Reading Ease": {"score": 41, "grade level": "College", "label": "Difficult to read", "class": "negative"},
                    "Paragraphs": 15,
                    "Sentences": 17,
                    "Words": 118,
                    "Characters": 695,
                    "Reading time": "0 min 35 sec",
                    "Speaking time": "0 min 50 sec",
                    "avg. word length": "6 characters",
                    "avg. sentence length": "7 words",
                    "avg. paragraph length": "1 sentences",
                },
            },
            "score": 0,
            "overall_score": 0,
        },
        "canonical": {
            "status": "ok",
            "result": 1,
            "data": [
                {
                    "Result": 1,
                    "Input URL": "https://novarsistech.in/about/",
                    "Canonical": "https://novarsistech.in/about/",
                    "Canonical found": "Found",
                }
            ],
            "score": 0,
            "overall_score": 0,
        },
        "headings": {
            "status": "ok",
            "result": 1,
            "data": {
                "tool name": "Page headings",
                "data": {
                    "h1": [],
                    "h2": [
                        "Digital Marketing | Digital Marketing - Digital Marketing | Digital Marketing - Digital Marketing | Digital Marketing - About",
                        "Our Story in Digital Marketing",
                        "Specialization in  online strategies",
                        "Utilization of the present day technologies",
                        "Customized campaigns to meet patron's particular wishes",
                        "A team of industry specialists",
                        "Cost-effective and less expensive answers",
                        "Navigating the Digital Frontier, One Click at a Time",
                        "Office",
                        "Our Services",
                        "Web Development",
                        "App Development",
                        "Digital Marketing Driven Software Development Services",
                        "Digital Marketing",
                        "WhatsApp\n\nMarketing",
                        "Graphic Design",
                        "Company",
                        "About Us",
                        "Services",
                        "Contact Us",
                        "Privacy policy",
                        "Contacts",
                    ],
                    "h3": ["", "", ""],
                    "h4": [],
                    "h5": [],
                    "h6": [],
                },
            },
            "score": 25,
            "overall_score": 25,
        },
        "keyword_suggestions": {
            "status": "ok",
            "result": 1,
            "data": [
                {"keyword": "american marketing association", "competition": 0.12, "cpc": 0.72, "search_volume": 1000000},
                {"keyword": "marketing leadership council", "competition": 0, "cpc": 1.04, "search_volume": 673000},
                # ... truncated
            ],
            "score": 0,
            "overall_score": 0,
        },
        "keyword_density": {
            "status": "ok",
            "result": 1,
            "data": [
                {"Result": 1, "Keyword": "marketing", "Keyword type": "One word phrases", "Frequency": 23, "Keyword density": "6.69%"}
            ],
            "score": 0,
            "overall_score": 0,
        },
        "pwa_audit": {
            "status": "ok",
            "result": 1,
            "data": [
                {"Device": "Mobile", "Google PWA Score": 0, "Optimized": 64, "Improvements": 14},
                [
                    {
                        "Title": "Links are not crawlable",
                        "Feedback": "Search engines may use `href` attributes on links to crawl websites. Ensure that the `href` attribute of anchor elements links to an appropriate destination, so more pages of the site can be discovered. [Learn how to make links crawlable](https://support.google.com/webmasters/answer/9112205)",
                        "Status": "negative",
                    },
                ],
            ],
            "score": 0,
            "overall_score": 0,
        },
        "helpful_content": {
            "status": "ok",
            "result": 1,
            "data": {
                "tool name": "Helpful Content",
                "data": {
                    "Overall Score": 85,
                    "Analysis": "The content provides a satisfactory answer to the user query and demonstrates expertise.",
                    "Feedback": "Great job! Your content is helpful and well-structured."
                }
            },
            "score": 85,
            "overall_score": 85,
        },
    }
}

# Mapping for common pages if URL doesn't match exactly or to provide dummy data for other pages
def get_mock_page_data(url, endpoint):
    # Normalized URL check
    normalized_url = url.rstrip('/')
    if normalized_url in MOCK_PAGE_SEO:
        return MOCK_PAGE_SEO[normalized_url].get(endpoint, {"error": "Endpoint not found in mock data"})
    
    # Default mock data for other pages of the same domain
    # Use the /about data as a template but maybe strip some specifics if needed?
    # For now, just return /about data as a generic response for any page if it matches domain
    if "novarsistech.in" in url:
        about_data = MOCK_PAGE_SEO["https://novarsistech.in/about"]
        return about_data.get(endpoint, {"error": "Endpoint not found in mock data"})
    
    return None

def get_mock_domain_data(endpoint):
    return MOCK_DOMAIN_SEO.get(endpoint)
