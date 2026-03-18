# payments/services/device_detector.py

def detect_device_from_agent(ua: str) -> tuple[str, str]:
    """
    Returns (device_name, device_type)
    device_type → mobile / tablet / desktop / other
    """
    ua_lower = ua.lower().strip()

    # ---------------------------------------------------
    # ⭐ iPhone / iPad
    # ---------------------------------------------------
    if "iphone" in ua_lower:
        return "iPhone", "mobile"

    if "ipad" in ua_lower:
        return "iPad", "tablet"

    # ---------------------------------------------------
    # ⭐ ANDROID PHYSICAL DEVICES
    # ---------------------------------------------------
    if "android" in ua_lower and "mobile" in ua_lower:
        # Try reading device model
        # Examples:
        #   "SM-A515F" → Samsung
        #   "M2004J19C" → Xiaomi
        #   "Pixel 7"   → Google Pixel
        model = extract_android_model(ua_lower)
        name = f"Android {model}" if model else "Android Mobile"
        return name, "mobile"

    # ---------------------------------------------------
    # ⭐ ANDROID TABLETS
    # ---------------------------------------------------
    if "android" in ua_lower and "tablet" in ua_lower:
        return "Android Tablet", "tablet"

    # ---------------------------------------------------
    # ⭐ ANDROID EMULATOR
    # ---------------------------------------------------
    if "android" in ua_lower and ("sdk" in ua_lower or "emulator" in ua_lower or "google_sdk" in ua_lower):
        return "Android Emulator", "mobile"

    # ---------------------------------------------------
    # ⭐ WINDOWS DESKTOP
    # ---------------------------------------------------
    if "windows" in ua_lower:
        return "Windows Desktop", "desktop"

    # ---------------------------------------------------
    # ⭐ MAC + SAFARI
    # ---------------------------------------------------
    if "macintosh" in ua_lower or "mac os" in ua_lower:
        return "Mac OS", "desktop"

    # ---------------------------------------------------
    # ⭐ LINUX PC
    # ---------------------------------------------------
    if "linux" in ua_lower and "android" not in ua_lower:
        return "Linux PC", "desktop"

    # ---------------------------------------------------
    # ⭐ CHROME (but could be desktop or mobile web)
    # ---------------------------------------------------
    if "chrome" in ua_lower:
        if "android" in ua_lower:
            return "Chrome Android Browser", "mobile"
        return "Chrome Browser", "desktop"

    # ---------------------------------------------------
    # ⭐ Flutter Web (VERY IMPORTANT)
    # ---------------------------------------------------
    if "flutter" in ua_lower:
        return "Flutter Web App", "desktop"

    # ---------------------------------------------------
    # ⭐ Postman or unknown tools
    # ---------------------------------------------------
    if "postman" in ua_lower:
        return "Postman Client", "other"

    # ---------------------------------------------------
    # ⭐ Default fallback
    # ---------------------------------------------------
    return "Unknown Device", "other"


# ------------------------------------------------------------------
# ⭐ Extract Android Model Name (Samsung, Xiaomi, Pixel etc.)
# ------------------------------------------------------------------
def extract_android_model(ua_lower: str) -> str | None:
    """
    Tries to extract model code (SM-XXXX, Pixel, OnePlus etc.)
    """
    tokens = ua_lower.split()

    # Samsung: SM-A515F, SM-G991B etc.
    for t in tokens:
        if t.startswith("sm-"):
            return t.upper()

    # Google Pixel
    if "pixel" in ua_lower:
        return "Pixel"

    # Xiaomi (Mxxxx)
    for t in tokens:
        if t.startswith("m") and t[1:].isdigit():
            return t.upper()

    # OnePlus
    if "oneplus" in ua_lower:
        return "OnePlus"

    return None
