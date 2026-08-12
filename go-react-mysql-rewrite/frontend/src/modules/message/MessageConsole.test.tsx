import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MessageConsole } from "./MessageConsole";

describe("MessageConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("loads the current user's messages and marks an unread item as read", async () => {
    const fetchMock = vi.fn((path: string) => {
      if (path.startsWith("/message/unread-count/")) return Promise.resolve({ ok: true, json: async () => ({ unread_count: 2 }) });
      if (path.startsWith("/message/messages/12/read/")) return Promise.resolve({ ok: true, json: async () => ({ status: "success" }) });
      return Promise.resolve({ ok: true, json: async () => ({ count: 1, results: [{ id: 12, title: "审批已通过", content: "您的采购申请已通过", priority: 3, category: { id: 4, name: "审批通知", code: "approval", type: "approval", icon: "layui-icon-notice" }, sender: { id: 2, username: "manager", name: "管理员", avatar: "" }, is_read: false, is_starred: false, created_at: "2026-07-29 09:30:00" }] }) });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<MessageConsole />);

    expect(await screen.findByText("审批已通过")).toBeInTheDocument();
    expect(screen.getByText("未读 2 条")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("标为已读"));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/message/messages/12/read/", expect.objectContaining({ method: "POST" })));
    expect(screen.getAllByText("已读").length).toBeGreaterThan(1);
  });

  it("uses message API filters for search, category and unread state", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ count: 0, results: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<MessageConsole />);

    await screen.findByText("暂无消息");
    fireEvent.change(screen.getByPlaceholderText("搜索标题或内容"), { target: { value: "采购" } });
    fireEvent.change(screen.getByLabelText("消息分类"), { target: { value: "approval" } });
    fireEvent.change(screen.getByLabelText("阅读状态"), { target: { value: "false" } });
    await waitFor(() => expect(fetchMock.mock.calls.some(([path]) => String(path).includes("search=%E9%87%87%E8%B4%AD") && String(path).includes("category_type=approval") && String(path).includes("is_read=false"))).toBe(true));
  });

  it("loads a conversation, marks it read and sends a collaboration message", async () => {
    const fetchMock = vi.fn((path: string, options?: RequestInit) => {
      if (path === "/message/conversations/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, conversation_type: "direct", name: "采购沟通", member_count: 2, unread_count: 1 }] }) });
      if (path === "/message/conversations/7/messages/") {
        if (options?.method === "POST") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { id: 11, conversation: 7, content: "今天发货", message_type: "text", sender: { id: 9, name: "我" } } }) });
        return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [{ id: 10, conversation: 7, content: "请确认交期", message_type: "text", sender: { id: 2, name: "采购员" } }] }) });
      }
      if (path === "/message/conversations/7/read/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { read_count: 1 } }) });
      if (path.startsWith("/message/unread-count/")) return Promise.resolve({ ok: true, json: async () => ({ unread_count: 0 }) });
      return Promise.resolve({ ok: true, json: async () => ({ count: 0, results: [] }) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<MessageConsole />);
    const conversationButton = await screen.findByRole("button", { name: "采购沟通 (1)" });
    fireEvent.click(conversationButton);
    expect(await screen.findByText("请确认交期")).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/message/conversations/7/read/", expect.objectContaining({ method: "POST" })));
    fireEvent.change(screen.getByLabelText("会话消息"), { target: { value: "今天发货" } });
    fireEvent.click(screen.getByRole("button", { name: "发送会话消息" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/message/conversations/7/messages/", expect.objectContaining({ method: "POST" })));
    expect(screen.getByText("今天发货")).toBeInTheDocument();
  });

  it("uploads an attachment to the active conversation and renders its download link", async () => {
    const fetchMock = vi.fn((path: string, options?: RequestInit) => {
      if (path === "/message/conversations/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, conversation_type: "direct", name: "采购沟通", member_count: 2, unread_count: 0 }] }) });
      if (path === "/message/conversations/7/messages/upload/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { id: 12, conversation: 7, content: "报价单.pdf", message_type: "file", metadata: { file_name: "报价单.pdf", file_url: "/message/conversations/7/attachments/quotation.pdf/" }, sender: { id: 9, name: "我" } } }) });
      if (path === "/message/conversations/7/messages/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [] }) });
      if (path === "/message/conversations/7/read/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { read_count: 0 } }) });
      if (path.startsWith("/message/unread-count/")) return Promise.resolve({ ok: true, json: async () => ({ unread_count: 0 }) });
      return Promise.resolve({ ok: true, json: async () => ({ count: 0, results: [] }) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<MessageConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "采购沟通" }));
    const input = await screen.findByLabelText("发送会话附件");
    fireEvent.change(input, { target: { files: [new File(["quotation"], "报价单.pdf", { type: "application/pdf" })] } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/message/conversations/7/messages/upload/", expect.objectContaining({ method: "POST", body: expect.any(FormData) })));
    expect(await screen.findByRole("link", { name: "报价单.pdf" })).toHaveAttribute("href", "/message/conversations/7/attachments/quotation.pdf/");
  });

  it("receives a new collaboration message from the conversation stream", async () => {
    class MockEventSource {
      static instances: MockEventSource[] = [];
      private listeners = new Map<string, EventListener>();
      constructor(readonly url: string) { MockEventSource.instances.push(this); }
      addEventListener(type: string, listener: EventListener) { this.listeners.set(type, listener); }
      close() {}
      emit(type: string, data: string) { this.listeners.get(type)?.(new MessageEvent(type, { data })); }
    }
    vi.stubGlobal("EventSource", MockEventSource as unknown as typeof EventSource);
    const fetchMock = vi.fn((path: string) => {
      if (path === "/message/conversations/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, conversation_type: "direct", name: "采购沟通", member_count: 2, unread_count: 0 }] }) });
      if (path === "/message/conversations/7/messages/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [] }) });
      if (path === "/message/conversations/7/read/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { read_count: 0 } }) });
      if (path.startsWith("/message/unread-count/")) return Promise.resolve({ ok: true, json: async () => ({ unread_count: 0 }) });
      return Promise.resolve({ ok: true, json: async () => ({ count: 0, results: [] }) });
    });
    vi.stubGlobal("fetch", fetchMock);
    render(<MessageConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "采购沟通" }));
    await waitFor(() => expect(MockEventSource.instances[0]?.url).toBe("/message/conversations/7/stream/"));
    MockEventSource.instances[0]?.emit("conversation.message", JSON.stringify({ id: 18, conversation: 7, content: "交期已确认", message_type: "text", sender: { id: 2, name: "采购员" } }));
    expect(await screen.findByText("交期已确认")).toBeInTheDocument();
  });
});
