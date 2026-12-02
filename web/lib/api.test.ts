import { describe, expect, it, vi } from "vitest";
import { ApiError, createApiFetch } from "./api";

function jsonResponse(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
  });
}

function setup(response: Response, token: string | null = "tok") {
  const fetchImpl = vi.fn().mockResolvedValue(response);
  const onUnauthorized = vi.fn();
  const api = createApiFetch({
    baseUrl: "http://api.test",
    getToken: async () => token,
    onUnauthorized,
    fetchImpl,
  });
  return { api, fetchImpl, onUnauthorized };
}

describe("createApiFetch", () => {
  it("prefixes the base url, attaches the bearer token and parses json", async () => {
    const { api, fetchImpl } = setup(jsonResponse(200, { ok: true }));
    await expect(api("/positions")).resolves.toEqual({ ok: true });
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("http://api.test/positions");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok");
  });

  it("omits Authorization when there is no session", async () => {
    const { api, fetchImpl } = setup(jsonResponse(200, {}), null);
    await api("/positions");
    expect(new Headers(fetchImpl.mock.calls[0][1].headers).has("Authorization")).toBe(false);
  });

  it("sends json bodies with a content type", async () => {
    const { api, fetchImpl } = setup(jsonResponse(201, { id: "p1" }));
    await api("/positions/buy", { method: "POST", body: JSON.stringify({ a: 1 }) });
    const init = fetchImpl.mock.calls[0][1];
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(init.body).toBe('{"a":1}');
  });

  it("returns undefined for 204", async () => {
    const { api } = setup(jsonResponse(204));
    await expect(api("/positions/p1", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("throws ApiError carrying status and the server's detail", async () => {
    const { api, onUnauthorized } = setup(jsonResponse(404, { detail: "position not found" }));
    await expect(api("/positions/x")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      detail: "position not found",
    });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("turns FastAPI validation errors into a readable detail", async () => {
    const { api } = setup(
      jsonResponse(422, { detail: [{ loc: ["body", "price"], msg: "Input should be greater than 0" }] }),
    );
    const error = (await api("/positions/buy", { method: "POST" }).catch((e) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.detail).toBe("price: Input should be greater than 0");
  });

  it("calls onUnauthorized on 401 and still throws", async () => {
    const { api, onUnauthorized } = setup(jsonResponse(401, { detail: "Invalid or missing credentials" }));
    await expect(api("/positions")).rejects.toMatchObject({ status: 401 });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("survives an error body that is not json", async () => {
    const { api } = setup(new Response("<html>bad gateway</html>", { status: 502 }));
    await expect(api("/positions")).rejects.toMatchObject({ status: 502, detail: "Request failed (502)" });
  });
});
