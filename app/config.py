from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    devin_api_key: str = ""
    devin_api_base: str = "https://api.devin.ai/v3"
    devin_org_id: str = ""

    github_fork_repo: str = "Samanvay96/superset"
    github_base_branch: str = "master"
    github_token: str = ""

    database_path: str = "./orchestrator.db"
    poll_interval_seconds: int = 30
    github_poll_interval_seconds: int = 60
    max_acu: int = 10
    log_level: str = "INFO"

    trigger_label: str = "devin-remediate"


settings = Settings()
