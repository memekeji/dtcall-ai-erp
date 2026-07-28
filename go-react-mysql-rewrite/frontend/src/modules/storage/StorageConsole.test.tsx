import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StorageConsole } from "./StorageConsole";

function response(data: unknown) {
  return Promise.resolve({ ok: true, json: async () => ({ code: 0, data }) });
}

describe("StorageConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("offers every legacy storage provider when creating a configuration", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => response([])));
    render(<StorageConsole />);

    fireEvent.click(await screen.findByRole("button", { name: "新增存储配置" }));

    const storageType = screen.getByRole("combobox", { name: "存储类型*" });
    expect(storageType).toHaveTextContent("阿里云OSS");
    expect(storageType).toHaveTextContent("群晖NAS");
    expect(storageType).toHaveTextContent("WebDAV");
  });

  it("provides an edit action for existing configurations", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(() => response([{
      id: 7,
      name: "归档 OSS",
      storage_type: "aliyun",
      is_default: false,
      sync_to_local: true,
      access_key: "ak",
      secret_key: "sk",
      bucket_name: "archive",
      endpoint: "oss.example.com",
      region: "cn-test",
      domain: "",
      base_path: "uploads",
      nas_host: "",
      nas_port: 0,
      nas_share_path: "",
      webdav_url: "",
      webdav_username: "",
      webdav_password: "",
      local_path: "",
      max_file_size: 0,
      allowed_extensions: "",
      status: "active",
      last_error: "",
      description: "归档文件",
    }])));
    render(<StorageConsole />);

    expect(await screen.findByRole("button", { name: "编辑" })).toBeInTheDocument();
  });
});
