// Browser-side session storage and auth-token helpers shared by all components.
const AUTH_EVENT = "fieldbeat-auth";
const NOTICE_KEY = "fieldbeat_notice";

function storageKey(role) {
  return "fieldbeat_auth_" + role;
}

export function getAuth(role) {
  try {
    const raw = window.localStorage.getItem(storageKey(role));
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function setAuth(role, value) {
  window.localStorage.setItem(storageKey(role), JSON.stringify(value));
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function clearAuth(role) {
  window.localStorage.removeItem(storageKey(role));
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function notifyAuthChange() {
  window.dispatchEvent(new Event(AUTH_EVENT));
}

export function onAuthChange(handler) {
  window.addEventListener(AUTH_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(AUTH_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

export function setNotice(message) {
  window.sessionStorage.setItem(NOTICE_KEY, message);
}

export function peekNotice() {
  return window.sessionStorage.getItem(NOTICE_KEY);
}

export function clearNotice() {
  window.sessionStorage.removeItem(NOTICE_KEY);
}

// Pick which stored session (if any) should authorize a given API path.
export function tokenFor(path) {
  if (path.startsWith("/api/auth/") || path.startsWith("/api/confirmations")) {
    return null;
  }
  if (path.startsWith("/api/manager") || path === "/api/bdms") {
    const manager = getAuth("manager");
    return manager ? { role: "manager", value: manager.token } : null;
  }
  const bdm = getAuth("bdm");
  return bdm ? { role: "bdm", value: bdm.token } : null;
}
