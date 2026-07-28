import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./client";

describe("api", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("uses a legacy message field when a request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: false,
      status: 400,
      json: async () => ({ message: "请填写完整的云存储配置信息" }),
    }));

    await expect(api("/system/storage/test/", { method: "POST" })).rejects.toThrow("请填写完整的云存储配置信息");
  });
});
