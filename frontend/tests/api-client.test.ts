import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createApiClient, publicApi } from "@/lib/api/client";

afterEach(() => vi.restoreAllMocks());

describe("authenticated API client", () => {
  it("attaches a Clerk bearer token to protected requests", async () => {
    const response = { query: "policy", results: [], duration: 0.0123 };
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(response), { status: 200, headers: { "Content-Type": "application/json" } }));
    const api = createApiClient(async () => "session-token");
    await expect(api.search({ query: "policy", k: 5 })).resolves.toEqual(response);
    expect(fetchMock).toHaveBeenCalledWith("/api/search", expect.objectContaining({ method: "POST", body: JSON.stringify({ query: "policy", k: 5 }), headers: expect.objectContaining({ Authorization: "Bearer session-token" }) }));
  });

  it("fails closed when no session token is available", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch");
    const api = createApiClient(async () => null);
    await expect(api.listDocuments({ page: 1 })).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("keeps the minimal health request public", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ status: "healthy" }), { status: 200, headers: { "Content-Type": "application/json" } }));
    await expect(publicApi.health()).resolves.toEqual({ status: "healthy" });
    expect(fetchMock).toHaveBeenCalledWith("/api/health", expect.objectContaining({ headers: { "Content-Type": "application/json" } }));
  });

  it("surfaces consistent FastAPI detail messages", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Organisation access denied" }), { status: 403, headers: { "Content-Type": "application/json" } }));
    const api = createApiClient(async () => "session-token");
    await expect(api.workspaceSettings()).rejects.toMatchObject<ApiError>({ name: "ApiError", message: "Organisation access denied", status: 403 });
  });
});
