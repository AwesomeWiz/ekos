from secrets import token_urlsafe
from typing import Literal
from pydantic import Field, model_validator
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # App Settings
    PROJECT_NAME: str = "AEKOS - Autonomous Enterprise Knowledge Operating System"
    VERSION: str = "1.0.0"
    API_PREFIX: str = "/api"
    CORS_ORIGINS: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]

    # Request-local attachment budgets. Durable publication is separately gated.
    ATTACHMENT_PDF_MB: int = Field(25, ge=1, le=100)
    ATTACHMENT_IMAGE_MB: int = Field(20, ge=1, le=100)
    ATTACHMENT_TEXT_MB: int = Field(10, ge=1, le=100)
    ATTACHMENT_CSV_MB: int = Field(25, ge=1, le=100)
    ATTACHMENT_TOTAL_MB: int = Field(100, ge=1, le=256)
    ATTACHMENT_COUNT: int = Field(10, ge=1, le=20)
    ATTACHMENT_PAGES: int = Field(100, ge=1, le=500)
    ATTACHMENT_PIXELS: int = Field(24000000, ge=1, le=32000000)
    ATTACHMENT_ITEMS: int = Field(5000, ge=10, le=20000)
    ATTACHMENT_ROWS: int = Field(500000, ge=1, le=1000000)
    ATTACHMENT_UPLOAD_SECONDS: int = Field(120, ge=1, le=600)
    ATTACHMENT_WORK_SECONDS: int = Field(60, ge=1, le=300)
    ATTACHMENT_WORK_MB: int = Field(512, ge=128, le=1024)
    ATTACHMENT_CONCURRENCY: int = Field(2, ge=1, le=4)

    # JWT Settings
    AEKOS_DEMO_MODE: bool = False
    AEKOS_CONTROLLED_CONVERSATION: bool = False
    AEKOS_KNOWLEDGE_V3: bool = False
    AEKOS_ENVIRONMENT: Literal["development", "production"] = "development"
    JWT_SECRET: str = Field(default_factory=lambda: token_urlsafe(48), repr=False)
    JWT_ALGORITHM: Literal["HS256"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # PostgreSQL / Database Settings
    POSTGRES_URL: str = "sqlite:///./aekos.db"

    # Placeholder Settings for future modules
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USERNAME: str = "neo4j"
    NEO4J_PASSWORD: str = "password"
    CHROMA_PATH: str = "./data/chroma"
    OLLAMA_URL: str = "http://localhost:11434"
    LLM_MODEL: str = "qwen3:1.7b"
    EMBEDDING_MODEL: str = "BAAI/bge-base-en-v1.5"
    GITHUB_TOKEN: str = ""
    GITHUB_CONNECTOR_ID: str = ""
    GITHUB_OWNER: str = ""
    GITHUB_REPO: str = ""
    JIRA_URL: str = ""
    JIRA_EMAIL: str = ""
    JIRA_API_TOKEN: str = ""
    JIRA_PROJECT_KEY: str = ""
    CONFLUENCE_URL: str = ""
    CONFLUENCE_EMAIL: str = ""
    CONFLUENCE_API_TOKEN: str = ""
    CONFLUENCE_SPACE_KEY: str = ""
    SLACK_API_URL: str = "https://slack.com/api"
    SLACK_BOT_TOKEN: str = ""
    SLACK_CHANNEL_ID: str = ""

    @model_validator(mode="after")
    def validate_authentication(self):
        if self.JWT_SECRET == "change-this-to-a-secure-secret-key-in-production" or len(self.JWT_SECRET.encode()) < 32:
            raise ValueError("Configure a strong JWT signing key of at least 32 bytes")
        if self.AEKOS_ENVIRONMENT == "production" and (self.AEKOS_DEMO_MODE or "JWT_SECRET" not in self.model_fields_set):
            raise ValueError("Production requires a configured signing key and disabled demo mode")
        return self

    model_config = SettingsConfigDict(
        env_file=(Path(__file__).resolve().parents[2] / ".env", Path(__file__).resolve().parents[1] / ".env"),
        env_file_encoding="utf-8",
        hide_input_in_errors=True,
        extra="ignore"
    )

settings = Settings()
