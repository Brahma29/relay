from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.settings import ModelSettings

from app.config import Settings


def create_chat_model(settings: Settings) -> Model:
    provider = OpenRouterProvider(base_url=settings.llm_base_url, api_key=settings.llm_api_key, app_title="Relay")
    return OpenAIChatModel(
        settings.llm_model,
        provider=provider,
        settings=ModelSettings(max_tokens=settings.llm_max_tokens),
    )
