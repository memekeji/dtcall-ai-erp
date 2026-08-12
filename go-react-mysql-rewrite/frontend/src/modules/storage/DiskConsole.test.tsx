import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DiskConsole } from "./DiskConsole";
describe("DiskConsole", () => { afterEach(() => { cleanup(); vi.unstubAllGlobals(); }); it("lists files and creates a folder", async () => { const fetchMock = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { folders: [{ id: 2, name: "项目资料" }], files: [{ id: 4, name: "报价单.pdf", file_type: "document", file_size: 1024, updated_at: "2026-07-29 09:00:00" }] } }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "文件夹创建成功", data: { id: 5 } }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { folders: [], files: [] } }) }); vi.stubGlobal("fetch", fetchMock); render(<DiskConsole />); expect(await screen.findByText("报价单.pdf")).toBeInTheDocument(); fireEvent.click(screen.getByRole("button", { name: "新建文件夹" })); fireEvent.change(screen.getByLabelText("文件夹名称"), { target: { value: "合同资料" } }); fireEvent.click(screen.getByRole("button", { name: "创建" })); expect(await screen.findByRole("status")).toHaveTextContent("文件夹创建成功"); expect(fetchMock).toHaveBeenNthCalledWith(2, "/disk/folder/create/", expect.objectContaining({ method: "POST" })); }); });

describe("DiskConsole file actions", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("renames a file through the restored legacy route", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/rename/")) return { ok: true, json: async () => ({ code: 0, msg: "重命名成功" }) };
      return { ok: true, json: async () => ({ code: 0, data: { folders: [], files: [{ id: 4, name: "报价单.pdf", file_type: "document", file_size: 1024, updated_at: "2026-07-29 09:00:00" }] } }) };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DiskConsole />);

    expect(await screen.findByText("报价单.pdf")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重命名报价单.pdf" }));
    fireEvent.change(screen.getByLabelText("新名称"), { target: { value: "最终报价单.pdf" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    expect(await screen.findByRole("status")).toHaveTextContent("重命名成功");
    expect(fetchMock).toHaveBeenCalledWith("/disk/file/rename/4/", expect.objectContaining({ method: "POST" }));
  });
});

describe("DiskConsole advanced views", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("opens the favorites view and restores a recycled file", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/recycle/")) return { ok: true, json: async () => ({ code: 0, data: { deleted_folders: [], deleted_files: [{ id: 7, name: "已删除方案.docx", file_type: "document", file_size: 24, updated_at: "2026-08-12" }] } }) };
      if (path.includes("/restore/")) return { ok: true, json: async () => ({ code: 0, msg: "文件已恢复" }) };
      if (path.includes("/starred/")) return { ok: true, json: async () => ({ code: 0, data: { starred_files: [{ id: 4, name: "报价单.pdf", file_type: "document", file_size: 1024, updated_at: "2026-08-12" }] } }) };
      return { ok: true, json: async () => ({ code: 0, data: { folders: [], files: [] } }) };
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<DiskConsole />);
    await screen.findByText("暂无文件");
    fireEvent.click(screen.getByRole("tab", { name: "收藏" }));
    expect(await screen.findByText("报价单.pdf")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "回收站" }));
    fireEvent.click(await screen.findByRole("button", { name: "恢复已删除方案.docx" }));
    expect(fetchMock).toHaveBeenCalledWith("/disk/file/restore/7/", expect.objectContaining({ method: "POST" }));
  });
});
