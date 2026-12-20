/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Full API base for hosted builds, e.g. https://api.wipit.dev/api/v1. Unset locally (uses /api/v1). */
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
