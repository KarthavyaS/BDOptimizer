from packages.platform.config import settings


def provider_config() -> dict:
    return {
        "primary": {
            "name": "prune",
            "base_url": settings.prune_base_url,
            "api_key": settings.prune_api_key,
        },
        "fallback": {
            "name": "featherless",
            "base_url": settings.featherless_base_url,
            "api_key": settings.featherless_api_key,
        },
        "featherless_model": settings.featherless_model,
        "default_model": settings.default_model,
        "fallback_model": settings.fallback_model,
        "timeout": 60,
        "max_retries": settings.max_retries,
    }