import { supabase } from './supabase';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1').replace(/\/+$/, '');

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function getAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = await getAccessToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options.headers as Record<string, string>) ?? {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path.startsWith('/') ? path : `/${path}`}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      'Could not reach the LUMINA AI backend API. If hosted on a free tier, it may be waking up—please retry in a few seconds.',
      0
    );
  }

  if (resp.status === 401) {
    throw new ApiError('Your session has expired or requires sign-in. Please log in again.', 401);
  }

  if (!resp.ok) {
    let detail = `Request failed (HTTP ${resp.status}).`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // keep fallback detail
    }
    throw new ApiError(detail, resp.status);
  }

  return (await resp.json()) as T;
}

export async function apiUpload<T>(
  path: string,
  formData: FormData,
  onProgress?: (percent: number) => void
): Promise<T> {
  const token = await getAccessToken();
  // XMLHttpRequest, because fetch cannot report upload progress
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`);
    if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress?.(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () =>
      reject(
        new ApiError(
          'Could not reach the LUMINA AI backend API. If hosted on a free tier, it may be waking up—please retry in a few seconds.',
          0
        )
      );
    xhr.onload = () => {
      if (xhr.status === 401) {
        reject(new ApiError('Your session has expired or requires sign-in. Please log in again.', 401));
        return;
      }
      let body: any = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        // non-JSON response
      }
      if (xhr.status < 200 || xhr.status >= 300 || body === null) {
        reject(new ApiError(body?.detail ? String(body.detail) : `Upload failed (HTTP ${xhr.status}).`, xhr.status));
        return;
      }
      resolve(body as T);
    };
    xhr.send(formData);
  });
}

export const api = {
  get: <T>(path: string) => apiRequest<T>(path, { method: 'GET' }),
  post: <T>(path: string, body: unknown) =>
    apiRequest<T>(path, { method: 'POST', body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    apiRequest<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
  delete: <T>(path: string) => apiRequest<T>(path, { method: 'DELETE' }),
  upload: apiUpload,
};
