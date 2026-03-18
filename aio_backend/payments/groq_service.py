import requests
import os

GROQ_API_KEY = os.getenv("GROQ_API_KEY")


def call_groq(message: str) -> str:
    """
    Calls Groq Chat Completions API safely and returns the assistant response.
    No print logs — clean and silent.
    """

    url = "https://api.groq.com/openai/v1/chat/completions"

    payload = {
        "model": "llama-3.3-70b-versatile",
        "messages": [
            {"role": "user", "content": message}
        ]
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {GROQ_API_KEY}"
    }

    response = requests.post(url, json=payload, headers=headers)

    # Convert to JSON safely
    try:
        data = response.json()
    except Exception:
        return "⚠️ Error: Invalid response from Groq."

    # If Groq returned an error
    if "choices" not in data:
        error_msg = data.get("error", "Unknown error from Groq")
        return f"⚠️ Groq Error: {error_msg}"

    # Successful response
    try:
        return data["choices"][0]["message"]["content"]
    except Exception:
        return "⚠️ Error: Unexpected response format from Groq."
