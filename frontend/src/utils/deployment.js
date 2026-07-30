export const PROJECT_BASE = "ntalk"

export const FRONTEND_BASE_PATH = `/${PROJECT_BASE}/`

export const API_ROOT_PREFIX = `/${PROJECT_BASE}/api`

export const API_BASE = `${typeof window === "undefined" ? "" : window.location.origin}${API_ROOT_PREFIX}/v1`

export const DECISION_API = `${typeof window === "undefined" ? "" : window.location.origin}${API_ROOT_PREFIX}/decision`

export const ROUTER_BASENAME = `/${PROJECT_BASE}`

export const DEPLOYMENT_ORIGIN =
  typeof window === "undefined" ? "" : window.location.origin

