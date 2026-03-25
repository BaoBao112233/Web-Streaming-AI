from functools import lru_cache
import os
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


@lru_cache
def get_env_filename():
    runtime_env = os.getenv("ENV")
    return f".env.{runtime_env}" if runtime_env else ".env"


class EnvironmentSettings(BaseSettings):
    API_VERSION: str
    APP_NAME: str
    OPENAI_API_KEY: str
    DEBUG_MODE: bool
    PLAN_API_URL: Optional[str] = None
    PLAN_API_ADMIN_SECRET: Optional[str] = None
    PLAN_API_TRIGGER: str = "SYSTEM"
    PLAN_API_PRIORITY: int = 1
    PLAN_API_MAX_RETRIES: int = 2

    model_config = SettingsConfigDict(env_file=get_env_filename(), env_file_encoding="utf-8")


@lru_cache
def get_environment_variables():
    return EnvironmentSettings()

env = get_environment_variables()