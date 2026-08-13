import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AdminOfficeConsole } from "./AdminOfficeConsole";

const response = (data: unknown, msg = "success") => ({ ok: true, json: async () => ({ code: 0, msg, data }) });

describe("AdminOfficeConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists meeting rooms and surfaces a reservation conflict", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("meeting_room")) return response([{ id: 1, name: "A101", code: "A101", location: "一楼", capacity: 12, status: "active" }]);
      if (path.includes("meeting_reservation/create")) return { ok: false, status: 400, json: async () => ({ msg: "会议室该时段已被占用" }) };
      if (path.includes("meeting_reservation")) return response([]);
      return response([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AdminOfficeConsole />);
    expect((await screen.findAllByText("A101")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "预订会议室" }));
    fireEvent.change(screen.getByLabelText("预订主题"), { target: { value: "评审会" } });
    fireEvent.change(screen.getByLabelText("开始时间"), { target: { value: "2026-08-13T10:00" } });
    fireEvent.change(screen.getByLabelText("结束时间"), { target: { value: "2026-08-13T11:00" } });
    fireEvent.click(screen.getByRole("button", { name: "提交预订" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("会议室该时段已被占用");
  });

  it("creates a seal application from the available seals", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("seal_application/create")) return response({ id: 9 }, "印章申请已提交");
      if (path.includes("seal_application")) return response([]);
      if (path.includes("seal/")) return response([{ id: 2, name: "合同专用章", seal_type: "合同章", is_active: true }]);
      return response([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AdminOfficeConsole initialTab="seals" />);
    expect(await screen.findByText("合同专用章")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "发起用印申请" }));
    fireEvent.change(screen.getByLabelText("用印事由"), { target: { value: "签订采购合同" } });
    fireEvent.change(screen.getByLabelText("文件名称"), { target: { value: "采购合同" } });
    fireEvent.change(screen.getByLabelText("用印日期"), { target: { value: "2026-08-14" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    expect(await screen.findByRole("status")).toHaveTextContent("印章申请已提交");
    expect(fetchMock).toHaveBeenCalledWith("/system/admin_office/seal_application/create/", expect.objectContaining({ method: "POST" }));
  });

  it("creates document categories and submits a document workflow", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("document_category/create")) return response({ id: 5 }, "公文分类保存成功");
      if (path.includes("document/create")) return response({ id: 11 }, "公文保存成功");
      if (path.includes("document_category")) return response([{ id: 3, name: "通知", code: "notice", is_active: true }]);
      if (path.includes("document/")) return response([{ id: 7, title: "关于培训的通知", document_number: "DT-01", category_id: 3, category_name: "通知", content: "正文", status: "draft", urgency: "normal", security_level: "internal" }]);
      return response([]);
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<AdminOfficeConsole initialTab="documents" />);
    expect(await screen.findByText("关于培训的通知")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增公文分类" }));
    fireEvent.change(screen.getByLabelText("分类名称"), { target: { value: "制度" } });
    fireEvent.change(screen.getByLabelText("分类编码"), { target: { value: "policy" } });
    fireEvent.click(screen.getByRole("button", { name: "保存分类" }));
    expect(await screen.findByRole("status")).toHaveTextContent("公文分类保存成功");
    fireEvent.click(screen.getByRole("button", { name: "新建公文" }));
    fireEvent.change(screen.getByLabelText("公文标题"), { target: { value: "制度发布" } });
    fireEvent.change(screen.getByLabelText("公文正文"), { target: { value: "制度正文" } });
    fireEvent.click(screen.getByRole("button", { name: "保存公文" }));
    expect(await screen.findByRole("status")).toHaveTextContent("公文保存成功");
  });
});
