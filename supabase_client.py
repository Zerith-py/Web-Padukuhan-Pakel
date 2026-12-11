import os
from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()

SUPABASE_REST_URL = os.getenv(
    "SUPABASE_REST_URL",
    f"{os.getenv('SUPABASE_URL', '').rstrip('/')}/rest/v1/",
)
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "media")


def get_supabase_client(use_secret: bool = False) -> Client:
    """Create and return a configured Supabase client from environment variables."""
    url = os.getenv("SUPABASE_URL")
    if use_secret:
        key = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    else:
        key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_KEY")

    if not url or not key:
        missing = "SUPABASE_SECRET_KEY" if use_secret else "SUPABASE_PUBLISHABLE_KEY"
        raise ValueError(f"SUPABASE_URL dan {missing} harus diisi di file .env")

    return create_client(url, key)


supabase: Client = get_supabase_client()


def get_storage_client() -> Client:
    """Return Supabase client with secret key if available (for server-side Storage uploads)."""
    if os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        return get_supabase_client(use_secret=True)
    return supabase
