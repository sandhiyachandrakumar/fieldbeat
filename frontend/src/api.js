// Authenticated fetch helpers shared by every component.
import {
  clearAuth, getAuth, notifyAuthChange, setNotice, tokenFor,
} from "./auth.js";

async function request(path, options) {
  const token = tokenFor(path);
  const headers = { ...(options.headers || {}) };
  if (token) {
    headers.Authorization = "Bearer " + token.value;
  }
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let message = "Request failed (" + response.status + ")";
    try {
      const body = await response.json();
      if (body.detail) {
        message = body.detail;
      }
    } catch {
      // Keep the generic message when the body is not JSON.
    }
    if (response.status === 401 && token) {
      clearAuth(token.role);
      setNotice("Your session expired. Sign in again.");
      notifyAuthChange();
    }
    throw new Error(message);
  }
  return response.json();
}

export function getJson(path) {
  return request(path, {});
}

export function postJson(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
}

export function postForm(path, formData) {
  return request(path, { method: "POST", body: formData });
}

export async function fetchBlobUrl(path, role) {
  const session = getAuth(role);
  const response = await fetch(path, {
    headers: session ? { Authorization: "Bearer " + session.token } : {},
  });
  if (!response.ok) {
    throw new Error("Could not load the photo.");
  }
  return URL.createObjectURL(await response.blob());
}
