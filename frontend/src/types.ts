import type { Locale } from "./i18n/locales";

export interface Message {
  role: "user" | "assistant";
  text: string;
  timestamp?: number;
  image_data?: string;
  image_mime?: string;
}

export interface ChatSession {
  id: string;
  title: string;
  messages: Message[];
  createdAt: number;
  updatedAt: number;
}

export interface SystemMetrics {
  memory: number;
  context_buffer: number;
  agent_status: "online" | "busy" | "offline";
  cpu: number;
}

export type SessionGroup = "today" | "yesterday" | "last7" | "older";

export interface ProviderInfo {
  name: string;
  models: string[];
  configured: boolean;
}

export interface PendingImage {
  data: string;
  mime: string;
  filename: string;
}

export interface OrbController {
  setEnabled(enabled: boolean): void;
  setState(state: string, options?: { sticky?: boolean }): void;
}

export interface SettingsData {
  theme?: string;
  language?: Locale;
  font_size?: number;
  interface_radius?: number;
  animations_enabled?: boolean;
  compact_mode?: boolean;
  orb_animation?: boolean;
  accent_color?: string;
  font_family?: string;
  sidebar_visible?: boolean;
  sidebar_width?: number;
  temperature?: number;
  top_p?: number;
  max_tokens?: number;
  send_mode?: string;
  auto_scroll?: boolean;
  show_timestamps?: boolean;
  syntax_highlighting?: boolean;
  auto_title?: boolean;
  confirm_delete?: boolean;
  provider?: string;
  model?: string;
  providers?: ProviderInfo[];
  custom_api_urls?: { openai?: string; ollama?: string };
  timeout?: number;
  max_sessions?: number;
  context_size?: number;
  max_tool_calls?: number;
  auto_save_interval?: number;
  system_prompt?: string;
  explain_mode?: boolean;
  scan_allowlist?: string;
}

declare global {
  interface Window {
    __pendingImage?: PendingImage;
    __nexOrb?: OrbController;
    __miniOrb?: OrbController;
    __NEX_TOKEN__?: string;
  }
}
