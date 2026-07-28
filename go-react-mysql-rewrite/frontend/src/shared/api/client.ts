export interface RewriteModule {
  key: string;
  name: string;
  legacyPath: string;
  migrateRank: number;
}

export interface LegacyResponse<T> {
  code: number;
  msg?: string;
  data: T;
  count?: number;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "include",
    ...init,
    headers: {
      ...(init?.body instanceof URLSearchParams ? { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" } : {}),
      ...init?.headers,
    },
  });
  const payload = (await response.json().catch(() => null)) as { msg?: string; message?: string } | null;
  if (!response.ok) {
    throw new Error(payload?.msg ?? payload?.message ?? `请求失败 (${response.status})`);
  }
  return payload as T;
}

export function formPost(path: string, values: Record<string, string | number | string[]>, method = "POST") {
  const body = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (Array.isArray(value)) {
      value.forEach((item) => body.append(key, item));
    } else {
      body.set(key, String(value));
    }
  });
  return api<LegacyResponse<unknown>>(path, { method, body });
}

export async function getModules(): Promise<RewriteModule[]> {
  const response = await fetch("/api/modules");
  if (!response.ok) {
    throw new Error(`Failed to load module manifest: ${response.status}`);
  }
  return response.json() as Promise<RewriteModule[]>;
}

