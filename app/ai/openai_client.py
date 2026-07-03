from openai import OpenAI

from app.config import settings


def get_openai_client() -> OpenAI:
    api_key = (settings.openai_api_key or "").strip()
    if not api_key:
        raise RuntimeError(
            "OpenAI API key is not configured. "
            "Set OPENAI_API_KEY before generating a post."
        )

    return OpenAI(api_key=api_key)
