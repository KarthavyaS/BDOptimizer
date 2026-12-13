import os
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "BDOptimizer"
    app_env: str = "development"
    debug: bool = True
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./bdoptimizer.db"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str = "change-me-in-production"
    access_token_expire_minutes: int = 60
    prune_base_url: str = "https://api.prune.ai/v1"
    prune_api_key: str = ""
    featherless_base_url: str = "https://api.featherless.ai/v1"
    featherless_api_key: str = ""
    featherless_model: str = ""
    graphify_base_url: str = "https://api.graphify.com"
    graphify_api_key: str = ""
    graphify_timeout: int = 60
    graphify_retries: int = 3
    graphify_mode: str = "auto"  # mock | auto | real
    graphify_mcp_url: str = "https://api.graphify.com/mcp"
    graphify_mcp_token: str = ""
    graphify_repo: str = ""
    default_model: str = "meta-llama/Meta-Llama-3.1-8B-Instruct"
    fallback_model: str = "meta-llama/Meta-Llama-3.1-70B-Instruct"
    job_timeout_seconds: int = 300
    max_retries: int = 3

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()