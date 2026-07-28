import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkReportsConsole } from "./WorkReportsConsole";

describe("WorkReportsConsole", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });
  it("creates a submitted report with recipients through the legacy path", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          code: 0,
          count: 1,
          data: [
            {
              id: 3,
              title: "项目周报",
              report_type: "weekly",
              report_date: "2026-07-28",
              summary: "进展",
              completed_work: "联调",
              next_work: "上线",
              problems: "",
              suggestions: "",
              is_submitted: false,
              recipient_count: 0,
              recipient_ids: [],
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          code: 0,
          data: [{ id: 2, name: "王丽", username: "wang" }],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          code: 0,
          msg: "工作汇报保存成功！",
          data: { id: 4 },
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ code: 0, count: 2, data: [] }),
      });
    vi.stubGlobal("fetch", fetchMock);
    render(<WorkReportsConsole />);
    expect(await screen.findByText("项目周报")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增汇报" }));
    expect(await screen.findByLabelText("王丽")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/汇报标题/), {
      target: { value: "迭代周报" },
    });
    fireEvent.change(screen.getByLabelText(/汇报日期/), {
      target: { value: "2026-07-28" },
    });
    fireEvent.change(screen.getByLabelText(/工作总结/), {
      target: { value: "进展顺利" },
    });
    fireEvent.change(screen.getByLabelText(/已完成工作/), {
      target: { value: "完成联调" },
    });
    fireEvent.change(screen.getByLabelText(/下期工作计划/), {
      target: { value: "准备上线" },
    });
    fireEvent.click(screen.getByLabelText("王丽"));
    fireEvent.click(screen.getByRole("button", { name: "提交汇报" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/personal/report/add/",
      expect.objectContaining({ method: "POST" }),
    );
    const body = fetchMock.mock.calls[2][1].body as URLSearchParams;
    expect(body.get("submit")).toBe("1");
    expect(body.getAll("recipient_users")).toEqual(["2"]);
  });
});
