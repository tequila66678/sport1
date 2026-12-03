from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite:///./sports.db"
    secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    # 刷新令牌有效期（天）：只要在这个窗口内用过系统，就不用重新输密码
    refresh_expire_days: int = 30

    class Config:
        env_file = ".env"


settings = Settings()
