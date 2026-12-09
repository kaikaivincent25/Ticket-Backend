import os

from dotenv import load_dotenv

load_dotenv()


SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SENSITIVE_DATA_ENCRYPTION_KEY = os.getenv("SENSITIVE_DATA_ENCRYPTION_KEY", "")
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "60"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
FLOWPASS_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("FLOWPASS_ALLOWED_ORIGINS", "http://localhost:5173").split(",") if origin.strip()]
