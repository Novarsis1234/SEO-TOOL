import os
from pathlib import Path
from dotenv import load_dotenv
import dj_database_url

load_dotenv()

# ==================================================
# BASE DIR
# ==================================================
BASE_DIR = Path(__file__).resolve().parent.parent

# ==================================================
# SECURITY
# ==================================================
SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-change-this-in-production"
)

DEBUG = os.getenv("DEBUG", "True").lower() == "true"

ALLOWED_HOSTS = os.getenv(
    "ALLOWED_HOSTS",
    "*"
).split(",")

# ==================================================
# APPLICATION DEFINITION
# ==================================================
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "rest_framework",
    "corsheaders",

    "payments.apps.PaymentsConfig",
    "chatbot",
    "seo_results",
    "auto_implementation",
    "support",
    "blog_generator"
]

# ==================================================
# MIDDLEWARE
# ==================================================
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "aio_backend.urls"

# ==================================================
# CORS
# ==================================================
CORS_ALLOW_CREDENTIALS = True

# ⚠️ Keep this TRUE if you want open access (Render-safe)
CORS_ALLOW_ALL_ORIGINS = True

# Optional explicit origins (useful for frontend auth)
CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    # "https://your-frontend-domain.com",
]

# ==================================================
# TEMPLATES
# ==================================================
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "aio_backend.wsgi.application"

# ==================================================
# DATABASE (Postgres via DATABASE_URL with local SQLite fallback)
# ==================================================
DATABASE_URL = os.getenv("DATABASE_URL")

if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            ssl_require=True,
        )
    }
else:
    # Fallback to SQLite for local development
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# ==================================================
# MONGODB (MongoEngine)
# ==================================================
from mongoengine import connect

connect(
    db="novarsis_chatbot",
    host=os.getenv("MONGODB_URI"),
    alias="default",
)

MONGODB_URI = os.getenv("MONGODB_URI")
MONGO_DB_NAME = "novarsis_chatbot"

# ==================================================
# AUTH / DRF
# ==================================================
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "aio_backend.middleware.firebase_auth.FirebaseAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

# ==================================================
# INTERNATIONALIZATION
# ==================================================
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# ==================================================
# STATIC & MEDIA
# ==================================================
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ✅ Ensure directories exist on startup
import os
for path in [STATIC_ROOT, MEDIA_ROOT]:
    os.makedirs(path, exist_ok=True)

# ==================================================
# RAZORPAY
# ==================================================
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET")

# ✅ Render Backend URL (Public Host)
BACKEND_URL = os.getenv("BACKEND_URL", "https://backendfinal-j8s0.onrender.com")

# ✅ External API for SEO data
SEO_REVIEW_API_BASE_URL = "https://api.seoreviewtools.com"
SEO_REVIEW_API_KEY = os.getenv("SEO_REVIEW_API_KEY")

# ==================================================
# EMAIL (RESEND – PRODUCTION SAFE)
# ==================================================
EMAIL_BACKEND = "aio_backend.email_backend.ResendEmailBackend"

RESEND_API_KEY = os.getenv("RESEND_API_KEY")

DEFAULT_FROM_EMAIL = "Novarsis Support <support@novarsis.ai>"

# ==================================================
# SECURITY HEADERS
# ==================================================
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ✅ KEEP Render + add localhost
CSRF_TRUSTED_ORIGINS = [
    "https://*.onrender.com",
    "http://localhost:3000",
    "http://127.0.0.1:8000",
]

SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

# ==================================================
# CRON / INTERNAL
# ==================================================
CRON_SECRET = os.getenv("CRON_SECRET", "change-me")

# ==================================================
# FRONTEND
# ==================================================
FRONTEND_URL = os.getenv(
    "FRONTEND_URL",
    "aio://"
)
