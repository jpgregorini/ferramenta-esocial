from pydantic_settings import BaseSettings, SettingsConfigDict


class Configuracoes(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://esocial:esocial@postgres:5432/esocial_conf"
    redis_url: str = "redis://redis:6379/0"

    # Sem default — obriga configuracao via variavel de ambiente em producao.
    # Gere com: openssl rand -hex 32
    secret_key: str

    # Sem default — obriga configuracao via variavel de ambiente em producao.
    # Gere com: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    fernet_key: str

    anthropic_api_key: str = ""

    jwt_algoritmo: str = "HS256"
    jwt_expiracao_minutos: int = 60 * 12


configuracoes = Configuracoes()
