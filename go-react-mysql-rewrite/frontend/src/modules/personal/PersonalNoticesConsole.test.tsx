import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PersonalNoticesConsole } from "./PersonalNoticesConsole";

describe("PersonalNoticesConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("lists published notices with type filtering", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        code: 0,
        count: 1,
        data: [{ id: 3, title: "系统升级通知", content: "今晚维护", notice_type: "system", is_top: true, publish_time: "2026-07-28 18:00:00", author_name: "管理员" }],
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PersonalNoticesConsole mode="notice" />);

    expect(await screen.findByText("系统升级通知")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("公告类型"), { target: { value: "system" } });
    expect(await screen.findByText("系统升级通知")).toBeInTheDocument();
    expect(fetchMock.mock.calls.at(-1)?.[0]).toContain("notice_type=system");
  });

  it("uses the news endpoint and company news title", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }));

    render(<PersonalNoticesConsole mode="news" />);

    expect(await screen.findByRole("heading", { name: "公司新闻" })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/personal/news/?"), expect.anything());
  });
});
