import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppShell } from "./AppShell";

describe("AppShell", () => {
  it("offers storage configuration in the main navigation", () => {
    render(<AppShell page="home" onNavigate={() => undefined}><div>content</div></AppShell>);

    expect(screen.getByRole("button", { name: "存储配置" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "企业信息" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "个人笔记" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "定时任务" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "版本更新中心" })).toBeInTheDocument();
  });
});
