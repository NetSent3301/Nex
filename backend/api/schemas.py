from pydantic import BaseModel, Field

from config.settings import NexSettings


class ChatRequest(BaseModel):
    message: str = Field(..., description="El mensaje o instrucción del usuario")
    session_id: str = Field(..., description="Identificador único de la sesión de chat")
    image_data: str | None = Field(None, description="Imagen en base64 para análisis visual")
    image_mime: str | None = Field(None, description="Tipo MIME de la imagen (e.g. image/png)")
    provider: str | None = Field(
        None, description="Proveedor LLM a usar (gemini, openai, ollama, etc.)"
    )
    model: str | None = Field(None, description="Modelo específico a usar")
    language: str | None = Field(None, description="Idioma del usuario (es, en, fr, pt, de)")


class ChatResponse(BaseModel):
    response: str = Field(..., description="Respuesta generada por Nex después del ciclo autónomo")


class MetricsResponse(BaseModel):
    memory: float = Field(..., description="Porcentaje de uso de memoria RAM")
    context_buffer: float = Field(..., description="Porcentaje de uso del buffer de contexto")
    agent_status: str = Field(..., description="Estado del agente: online, busy, offline")
    cpu: float = Field(..., description="Porcentaje de uso de CPU")


class WorkspaceResponse(BaseModel):
    path: str = Field(..., description="Ruta del workspace activo")


class WorkspaceUpdateRequest(BaseModel):
    path: str = Field(..., min_length=1, description="Ruta absoluta del nuevo workspace")


class OllamaModelsResponse(BaseModel):
    models: list[str] = Field(default_factory=list, description="Modelos de Ollama detectados")
    running: bool = Field(False, description="Si Ollama está corriendo")


class ProviderInfo(BaseModel):
    name: str = Field(..., description="Nombre del proveedor")
    models: list[str] = Field(default_factory=list, description="Modelos disponibles")
    configured: bool = Field(..., description="Si el proveedor tiene API key configurada")


class ProviderStatus(BaseModel):
    name: str
    label: str
    kind: str
    configured: bool
    key_masked: str | None = None
    base_url: str = ""
    reachable: bool | None = None
    models: list[str] = Field(default_factory=list)
    default_model: str | None = None
    active: bool = False


class ProviderConnectRequest(BaseModel):
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None
    start: bool = False


class ProviderTestResponse(BaseModel):
    ok: bool
    message: str
    models: list[str] = Field(default_factory=list)
    latency_ms: int = 0


class SettingsResponse(NexSettings):
    providers: list[ProviderInfo] = Field(
        default_factory=list, description="Proveedores disponibles"
    )


class SettingsUpdateRequest(BaseModel):
    api_keys: dict[str, str | None] | None = Field(None, description="API keys a actualizar")
    provider: str | None = None
    model: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None
    workspace_path: str | None = None
    interface_radius: int | None = None
    theme: str | None = None
    language: str | None = None
    font_size: int | None = None
    animations_enabled: bool | None = None
    compact_mode: bool | None = None
    orb_animation: bool | None = None
    send_mode: str | None = None
    auto_scroll: bool | None = None
    show_timestamps: bool | None = None
    syntax_highlighting: bool | None = None
    custom_api_urls: dict[str, str | None] | None = None
    system_prompt: str | None = None
    max_tool_calls: int | None = None
    max_sessions: int | None = None
    context_size: int | None = None
    timeout: int | None = None
    auto_save_interval: int | None = None
    sidebar_width: int | None = None
    accent_color: str | None = None
    font_family: str | None = None
    sidebar_visible: bool | None = None
    auto_title: bool | None = None
    confirm_delete: bool | None = None
    explain_mode: bool | None = None
    scan_allowlist: str | None = None
