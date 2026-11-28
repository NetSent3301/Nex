from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Theme = Literal["dark", "light", "system"]
Language = Literal["es", "en", "fr", "pt", "de"]
SendMode = Literal["enter", "ctrl_enter"]

DEFAULT_FONT_FAMILY = "'Inter', system-ui, -apple-system, sans-serif"


class NexSettings(BaseModel):
    provider: str = Field("gemini", min_length=1, description="Proveedor activo")
    model: str = Field("gemini-2.5-flash", min_length=1, description="Modelo activo")
    temperature: float = Field(0.7, ge=0, le=2, description="Temperatura del modelo")
    max_tokens: int = Field(8192, ge=1, le=200000, description="Máximo de tokens de salida")
    top_p: float = Field(0.95, ge=0, le=1, description="Top-p sampling")
    workspace_path: str = Field("", description="Ruta del workspace activo")
    interface_radius: int = Field(12, ge=0, le=48, description="Radio de curvatura de la interfaz")
    theme: Theme = Field("dark", description="Tema: dark, light o system")
    language: Language = Field("es", description="Idioma de la interfaz")
    font_size: int = Field(14, ge=10, le=24, description="Tamaño de fuente base")
    animations_enabled: bool = Field(True, description="Animaciones de interfaz")
    compact_mode: bool = Field(False, description="Modo compacto")
    orb_animation: bool = Field(True, description="Animación del orb")
    send_mode: SendMode = Field("enter", description="Modo de envío: enter o ctrl_enter")
    auto_scroll: bool = Field(True, description="Auto-scroll en nuevos mensajes")
    show_timestamps: bool = Field(False, description="Mostrar marcas de tiempo")
    syntax_highlighting: bool = Field(True, description="Resaltado de sintaxis")
    custom_api_urls: dict[str, str] = Field(
        default_factory=dict, description="URLs base personalizadas por proveedor"
    )
    system_prompt: str = Field("", max_length=10000, description="Prompt de sistema adicional")
    max_tool_calls: int = Field(10, ge=1, le=50, description="Máximo de llamadas a herramientas")
    max_sessions: int = Field(50, ge=1, le=500, description="Máximo de sesiones guardadas")
    context_size: int = Field(
        32, ge=1, le=256, description="Ventana de contexto en miles de tokens"
    )
    timeout: int = Field(60, ge=1, le=600, description="Timeout de conexión en segundos")
    auto_save_interval: int = Field(60, ge=1, le=3600, description="Intervalo de auto-guardado")
    sidebar_width: int = Field(270, ge=180, le=600, description="Ancho de la barra lateral")
    accent_color: str = Field(
        "#6366f1", pattern=r"^#[0-9a-fA-F]{6}$", description="Color de acento"
    )
    font_family: str = Field(DEFAULT_FONT_FAMILY, description="Familia tipográfica")
    sidebar_visible: bool = Field(True, description="Visibilidad de la barra lateral")
    auto_title: bool = Field(True, description="Generar título automático de sesión")
    confirm_delete: bool = Field(True, description="Confirmar antes de eliminar sesión")
    explain_mode: bool = Field(True, description="Explicar por qué se usa cada herramienta")
    scan_allowlist: str = Field("127.0.0.1", description="Redes autorizadas para port_scan")

    @field_validator("custom_api_urls")
    @classmethod
    def _validate_urls(cls, value: dict[str, str]) -> dict[str, str]:
        for name, url in value.items():
            if not name or not isinstance(url, str):
                raise ValueError("custom_api_urls debe ser un mapa nombre -> URL")
            if url and not url.startswith(("http://", "https://")):
                raise ValueError(f"URL inválida para {name}: {url}")
        return value

    @classmethod
    def field_definitions(cls, optional: bool = False) -> dict[str, Any]:
        definitions: dict[str, Any] = {}
        for name, field in cls.model_fields.items():
            description = field.description or ""
            if optional:
                definitions[name] = (field.annotation | None, Field(None, description=description))
            elif field.default_factory is not None:
                definitions[name] = (
                    field.annotation,
                    Field(default_factory=field.default_factory, description=description),
                )
            else:
                definitions[name] = (
                    field.annotation,
                    Field(field.default, description=description),
                )
        return definitions
