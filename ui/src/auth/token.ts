const TOKEN_KEY = "lncrawl.ui.token";
const LEGACY_TOKEN_KEY = "lncrawl_token";
const REFRESH_KEY = "lncrawl.ui.refresh";

type TokenListener = (token: string | null) => void;

const listeners = new Set<TokenListener>();

function notify(token: string | null) {
  for (const listener of listeners) listener(token);
}

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY) ?? window.localStorage.getItem(LEGACY_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_KEY, token);
      // Older builds stored the token under this key.
      window.localStorage.setItem(LEGACY_TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_KEY);
      window.localStorage.removeItem(LEGACY_TOKEN_KEY);
    }
  } catch {
    // Storage can be unavailable in private modes; the session still works in memory.
  }
  notify(token);
}

export function getRefreshToken(): string | null {
  try {
    return window.localStorage.getItem(REFRESH_KEY);
  } catch {
    return null;
  }
}

export function setRefreshToken(token: string | null) {
  try {
    if (token) window.localStorage.setItem(REFRESH_KEY, token);
    else window.localStorage.removeItem(REFRESH_KEY);
  } catch {
    // ignore
  }
}

export function clearToken() {
  setToken(null);
  setRefreshToken(null);
}

export function onTokenChange(listener: TokenListener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
