import os
from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()

SUPABASE_REST_URL = os.getenv(
    "SUPABASE_REST_URL",
    f"{os.getenv('SUPABASE_URL', '').rstrip('/')}/rest/v1/",
)


def get_supabase_client() -> Client:
    """Create and return a configured Supabase client from environment variables."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_KEY")

    if not url or not key:
        raise ValueError(
            "SUPABASE_URL dan SUPABASE_PUBLISHABLE_KEY harus diisi di file .env"
        )

    return create_client(url, key)


supabase: Client = get_supabase_client()
