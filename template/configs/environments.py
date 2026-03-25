from functools import lru_cache
import os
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
    # Groq – Real-time Voice pipeline
    GROQ_API_KEY: str = ""
    GROQ_STT_MODEL: str = "whisper-large-v3"
    GROQ_LLM_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_TTS_MODEL: str = "playai-tts"
    GROQ_TTS_VOICE: str = "Fritz-PlayAI"

    model_config = SettingsConfigDict(env_file=get_env_filename(), env_file_encoding="utf-8")


@lru_cache
def get_environment_variables():
    return EnvironmentSettings()

env = get_environment_variables()