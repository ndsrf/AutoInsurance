"""Configuración. Todos los valores tienen un defecto funcional para la demo."""

import os
from pathlib import Path

NS_PROPERTY = "uw-property"
NS_LIFE = "uw-life"
NS_LINES = "uw-ramos"  # los Ramos que no tienen el suyo
NS_CLAIMS = "claims"
NS_FINANCE = "finance-prod"
NAMESPACES = [NS_PROPERTY, NS_LIFE, NS_LINES, NS_CLAIMS, NS_FINANCE]

TQ_WORKFLOWS = "tq-workflows"
TQ_INGESTION = "tq-ingestion"
TQ_LLM = "tq-llm-agents"
TQ_INTERNAL = "tq-internal-apis"
TQ_FRAUD = "tq-claims-fraud"
TQ_FINANCE = "tq-finance-payouts"
TQ_PAS = "tq-pas-sync"


def env(name: str, default: str = "") -> str:
    # Compose pasa cadena vacía cuando la variable opcional no existe.
    return os.environ.get(name) or default


DATABASE_URL = env("DATABASE_URL", "postgresql+psycopg://aip:aip@localhost:5432/aip")
# Conexiones que puede abrir cada proceso. La suma de todas las copias debe caber en max_connections.
DB_POOL_SIZE = int(env("DB_POOL_SIZE", "10"))
TEMPORAL_ADDRESS = env("TEMPORAL_ADDRESS", "localhost:7233")

AUTH_URL = env("AUTH_URL", "http://localhost:8001")
CODEC_URL = env("CODEC_URL", "http://localhost:8002")
PAS_URL = env("PAS_URL", "http://localhost:8003")
EVALUATION_URL = env("EVALUATION_URL", "http://localhost:8004")
FRAUD_URL = env("FRAUD_URL", "http://localhost:8005")
BANK_URL = env("BANK_URL", "http://localhost:8006")
GATEWAY_URL = env("GATEWAY_URL", "http://localhost:8000")

JWT_ISSUER = "http://auth.aip.local"
JWT_AUDIENCE = "aip"

MINIO_ENDPOINT = env("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = env("MINIO_ACCESS_KEY", "aipadmin")
MINIO_SECRET_KEY = env("MINIO_SECRET_KEY", "aipadmin-dev-only")
BUCKET_DOCUMENTS = "documents-encrypted"
BUCKET_AUDIT = "audit-worm"
WORM_RETENTION_DAYS = int(env("WORM_RETENTION_DAYS", "365"))

# Credenciales internas: cada contenedor recibe solo las que necesita.
KMS_TOKEN = env("KMS_TOKEN")
# Clave con la que se cifran los datos de los Expedientes en PostgreSQL. Vacía: en claro.
DATA_KEY = env("DATA_KEY")
# Proveedores externos autorizados a recibir datos de salud. Los locales y el simulado siempre pueden.
HEALTH_PROVIDERS = frozenset(env("HEALTH_PROVIDERS", "anthropic").split(","))
# Proveedores externos autorizados a buscar datos personales, y por tanto a ver los que aún no están ocultos.
# Vacío: solo un modelo local. También tienen que estar en HEALTH_PROVIDERS.
PII_PROVIDERS = frozenset(env("PII_PROVIDERS").split(","))
# Modelo local que reconoce nombres sin rótulo. «off»: solo reglas.
PII_MODEL = env("PII_MODEL", "es_core_news_md").replace("off", "")
# Cuánto se guardan las trazas de llamadas que no acaban en un Expediente.
UNFILED_TRACE_DAYS = int(env("UNFILED_TRACE_DAYS", "30"))
# Servidores, con su puerto si no es el de siempre, a los que puede llamar una Herramienta de la Compañía (ADR 029).
# Vacío: a ninguno. Sus claves van en `TOOL_KEY_<ID>`.
TOOL_HOSTS = frozenset(filter(None, (h.strip().lower() for h in env("TOOL_HOSTS").split(","))))
# Lo mismo para las Integraciones (ADR 030). Sus claves van en `INTEGRATION_KEY_<ID>`.
INTEGRATION_HOSTS = frozenset(filter(None, (h.strip().lower() for h in env("INTEGRATION_HOSTS").split(","))))
# Dónde deja los ficheros EIAC el transporte local, que hace de CIMA.
EIAC_DIR = env("EIAC_DIR", "data/eiac")
# Hora a la que sale el lote diario de EIAC, con los movimientos del día anterior.
EIAC_HOUR = int(env("EIAC_HOUR", "2"))
# Cada cuánto se envía lo pendiente a las Integraciones de salida.
INTEROP_SECONDS = float(env("INTEROP_SECONDS", "5"))
# Webhook al que avisar de cada alerta. Vacío: solo se anota en el registro.
ALERT_WEBHOOK_URL = env("ALERT_WEBHOOK_URL")
# Colector OTLP/HTTP. Vacío: sin trazas.
OTEL_ENDPOINT = env("OTEL_EXPORTER_OTLP_ENDPOINT")
# Copia de las llamadas a la IA. Vacío: apagada. Las claves son las del proyecto de Langfuse.
LANGFUSE_URL = env("LANGFUSE_URL")
LANGFUSE_PUBLIC_KEY = env("LANGFUSE_PUBLIC_KEY")
LANGFUSE_SECRET_KEY = env("LANGFUSE_SECRET_KEY")
LANGFUSE_RETENTION_DAYS = int(env("LANGFUSE_RETENTION_DAYS", "30"))
PAS_API_KEY = env("PAS_API_KEY")
BANK_API_KEY = env("BANK_API_KEY")
INGEST_TOKEN = env("INGEST_TOKEN")

# Cada cuánto se buscan pólizas que vencen. Los plazos, en las reglas de la Compañía.
RENEWALS_SECONDS = float(env("RENEWALS_SECONDS", "3600"))

MOCK_LLM = env("MOCK_LLM", "true").lower() != "false"
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
OPENAI_API_KEY = env("OPENAI_API_KEY")
# Ollama con los modelos locales. Solo se usa si la versión de un agente lo nombra.
OLLAMA_URL = env("OLLAMA_URL")
# Modo de pruebas de la demo: un agente puede usar un modelo que no ha pasado el Golden Dataset. Con modelos de
# proveedor (MOCK_LLM=false) no existe, aunque la variable siga puesta.
MODEL_PLAYGROUND = MOCK_LLM and env("MODEL_PLAYGROUND", "false").lower() == "true"

SAMPLES_DIR = env("SAMPLES_DIR", "data/samples")
SFTP_DIR = env("SFTP_DIR", "data/sftp")
KEYS_DIR = env("KEYS_DIR", "/keys")
TIMEZONE = "Europe/Madrid"
# Paquetes de reglas. En la imagen se montan en /companias; en el repositorio están en la raíz.
COMPANIES_DIR = env("COMPANIES_DIR", str(Path(__file__).resolve().parents[2] / "companias"))
# La de esta instalación. Solo cuenta la primera vez: después mandan las versiones de la base de datos.
COMPANY = env("COMPANY", "compania-a")
