from pydantic_settings import BaseSettings
from typing import Literal


class Settings(BaseSettings):
    # LLM provider: openai | anthropic | tencent
    LLM_PROVIDER: Literal["openai", "anthropic", "tencent"] = "openai"

    # API keys
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://chunfeng.mentalout.top/v1"
    ANTHROPIC_API_KEY: str = ""
    HUNYUAN_API_KEY: str = ""
    HUNYUAN_BASE_URL: str = "https://tokenhub.tencentmaas.com/v1"

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./worldseller.db"

    # ChromaDB
    CHROMA_PERSIST_DIR: str = "./data/chroma_db"

    # Data paths
    DATA_DIR: str = "./data"
    COUNTRIES_DIR: str = "./data/countries"
    KNOWLEDGE_BASE_DIR: str = "./data/knowledge_base"
    TRENDS_DIR: str = "./data/trends"
    REVIEWS_DIR: str = "./data/competitor_reviews"
    RULES_DIR: str = "./data/rules"
    SEED_MEMORY_DIR: str = "./data/memory/seed"

    # Concurrency
    MAX_CONCURRENT_LLM_CALLS: int = 5
    MEMORY_JOB_MAX_CONCURRENCY: int = 2
    MEMORY_JOB_MAX_ATTEMPTS: int = 2
    ENABLE_MEMORY_RETRIEVAL: bool = True
    ENABLE_MEMORY_JOBS: bool = True
    ENABLE_COUNTRY_WEB_RESEARCH: bool = False
    WEB_SEARCH_PROVIDER: str = "serper"
    WEB_SEARCH_API_KEY: str = ""
    WEB_SEARCH_TIMEOUT_SECONDS: int = 15
    WEB_SEARCH_MAX_RESULTS_PER_QUERY: int = 5
    WEB_SEARCH_MAX_QUERIES_PER_MARKET: int = 3
    PUBLIC_BASE_URL: str = ""
    COS_SECRET_ID: str = ""
    COS_SECRET_KEY: str = ""
    COS_REGION: str = ""
    COS_BUCKET: str = ""
    COS_TOKEN: str = ""
    COS_SCHEME: str = "https"
    COS_UPLOAD_PREFIX: str = "worldseller"
    COS_PUBLIC_BASE_URL: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()


# LLM configuration by task type
LLM_CONFIG = {
    "director": {
        "openai": {"model": "gpt-5.2", "temperature": 0.3, "max_tokens": 4096},
        "anthropic": {"model": "claude-opus-4-7-20251101", "temperature": 0.3, "max_tokens": 4096},
        "tencent": {"model": "deepseek-v4-flash", "temperature": 0.3, "max_tokens": 8000},
    },
    "country_expert": {
        "openai": {"model": "gpt-5.2", "temperature": 0.7, "max_tokens": 8000},
        "anthropic": {"model": "claude-sonnet-4-6", "temperature": 0.7, "max_tokens": 8000},
        "tencent": {"model": "deepseek-v4-flash", "temperature": 0.7, "max_tokens": 8000},
    },
    "product_intake": {
        "openai": {"model": "gpt-5.2", "temperature": 0.1, "max_tokens": 1000},
        "anthropic": {"model": "claude-haiku-4-5-20251001", "temperature": 0.1, "max_tokens": 1000},
        "tencent": {"model": "youtu-vita", "temperature": 0.1, "max_tokens": 1000},
    },
    "reflection": {
        "openai": {"model": "gpt-5.2", "temperature": 0.2, "max_tokens": 1500},
        "anthropic": {"model": "claude-haiku-4-5-20251001", "temperature": 0.2, "max_tokens": 1500},
        "tencent": {"model": "deepseek-v4-flash", "temperature": 0.2, "max_tokens": 1500},
    },
    "research_summary": {
        "openai": {"model": "gpt-5.2", "temperature": 0.2, "max_tokens": 1200},
        "anthropic": {"model": "claude-haiku-4-5-20251001", "temperature": 0.2, "max_tokens": 1200},
        "tencent": {"model": "deepseek-v4-flash", "temperature": 0.2, "max_tokens": 1200},
    },
    "embedding": {
        "openai": {"model": "text-embedding-3-small"},
        "anthropic": {"model": "text-embedding-3-small"},  # fallback to OpenAI
        "tencent": {"model": "hunyuan-embedding"},
    },
}


def get_llm_config(task_type: str) -> dict:
    """Get LLM config for the current provider and task type."""
    provider = settings.LLM_PROVIDER
    return LLM_CONFIG[task_type][provider]
