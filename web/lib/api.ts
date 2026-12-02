import { getSupabase } from "./supabase";

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
    this.name = "ApiError";
  }
}

type Deps = {
  baseUrl: string;
  getToken: () => Promise<string | null>;
  onUnauthorized: () => void;
  fetchImpl?: typeof fetch;
};

function detailFrom(body: unknown, status: number): string {
  const fallback = `Request failed (${status})`;
  if (typeof body !== "object" || body === null || !("detail" in body)) return fallback;
  const detail = (body as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      const { loc, msg } = item as { loc?: unknown[]; msg?: string };
      const field = loc?.filter((p) => p !== "body").join(".");
      return field ? `${field}: ${msg}` : String(msg);
    });
    return parts.join("; ") || fallback;
  }
  return fallback;
}

export function createApiFetch({ baseUrl, getToken, onUnauthorized, fetchImpl }: Deps) {
  return async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    const token = await getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body !== undefined && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const response = await (fetchImpl ?? fetch)(`${baseUrl}${path}`, { ...init, headers });

    if (!response.ok) {
      if (response.status === 401) onUnauthorized();
      const body = await response.json().catch(() => null);
      throw new ApiError(response.status, detailFrom(body, response.status));
    }
    if (response.status === 204) return undefined as T;
    return (await response.json()) as T;
  };
}

export const apiFetch = createApiFetch({
  baseUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  getToken: async () => (await getSupabase().auth.getSession()).data.session?.access_token ?? null,
  // Signing out fires SIGNED_OUT, which AuthGate turns into a redirect to /login.
  onUnauthorized: () => {
    void getSupabase().auth.signOut();
  },
});
