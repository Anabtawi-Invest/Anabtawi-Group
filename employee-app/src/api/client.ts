import { Platform } from 'react-native';
import { APP_VERSION } from '@/lib/appInfo';
import { mockResponse } from './mock';

// The web build is served by the same Odoo database it talks to (production, staging, ...), so it always
// uses same-origin requests. EXPO_PUBLIC_WEB_API_URL exists only for local web development.
const trim = (value?: string) => (value ?? '').replace(/\/+$/, '');
export const API_BASE =
  Platform.OS === 'web' ? trim(process.env.EXPO_PUBLIC_WEB_API_URL) : trim(process.env.EXPO_PUBLIC_API_URL) || 'https://anabtawi-group.odoo.com';

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

type Listener = () => void;
let unauthorizedListener: Listener | null = null;
let authToken: string | null = null;

export function setAuthToken(token: string | null) {
  authToken = token;
}
export function onUnauthorized(listener: Listener | null) {
  unauthorizedListener = listener;
}

type Options = {
  method?: 'GET' | 'POST';
  query?: Record<string, string | number | undefined>;
  body?: unknown;
  auth?: boolean;
  timeoutMs?: number;
};

function buildUrl(path: string, query?: Options['query']) {
  const params = Object.entries(query ?? {})
    .filter(([, value]) => value !== undefined)
    .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
    .join('&');
  return `${API_BASE}/anabtawi/mobile/${path}${params ? `?${params}` : ''}`;
}

function headers(auth: boolean, json: boolean) {
  // The server uses these to ask old app versions to update.
  const result: Record<string, string> = { Accept: 'application/json', 'X-App-Version': APP_VERSION, 'X-App-Platform': Platform.OS };
  if (json) result['Content-Type'] = 'application/json';
  if (auth && authToken) result.Authorization = `Bearer ${authToken}`;
  return result;
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const { method = 'GET', query, body, auth = true, timeoutMs = 20000 } = options;
  if (process.env.EXPO_PUBLIC_MOCK === '1') {
    await new Promise((resolve) => setTimeout(resolve, 350));
    const mocked = mockResponse(path, method, body, query);
    if (mocked.status >= 400) throw new ApiError(mocked.data.error, mocked.data.message, mocked.status);
    return mocked.data as T;
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers: headers(auth, body !== undefined),
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    throw new ApiError('network', 'network', 0);
  } finally {
    clearTimeout(timer);
  }

  let data: any = null;
  try {
    data = await response.json();
  } catch {
    /* non-JSON body */
  }

  if (!response.ok) {
    const code: string = data?.error ?? 'server_error';
    if (response.status === 401 && auth && (code === 'session_expired' || code === 'unauthorized')) {
      unauthorizedListener?.();
    }
    throw new ApiError(code, data?.message ?? 'Request failed', response.status);
  }
  return data as T;
}

/** Authenticated binary download (payslip PDFs). */
export async function apiBlob(path: string, query?: Options['query']): Promise<Blob> {
  const hdrs = headers(true, false);
  hdrs.Accept = 'application/pdf, application/json;q=0.9, */*;q=0.8';
  const response = await fetch(buildUrl(path, query), { headers: hdrs });
  const contentType = (response.headers.get('content-type') || '').toLowerCase();
  if (!response.ok || contentType.includes('application/json')) {
    let data: any = null;
    try {
      data = await response.json();
    } catch {
      /* ignore */
    }
    throw new ApiError(data?.error ?? 'server_error', data?.message ?? 'Download failed', response.status || 500);
  }
  const blob = await response.blob();
  // Guard against HTML/error bodies served as 200 with a non-JSON content type.
  const head = await blob.slice(0, 5).text();
  if (!head.startsWith('%PDF')) {
    throw new ApiError('pdf_failed', 'Download failed', 500);
  }
  return blob;
}

export function authHeader(): Record<string, string> {
  return authToken ? { Authorization: `Bearer ${authToken}` } : {};
}

export function endpointUrl(path: string, query?: Options['query']) {
  return buildUrl(path, query);
}
