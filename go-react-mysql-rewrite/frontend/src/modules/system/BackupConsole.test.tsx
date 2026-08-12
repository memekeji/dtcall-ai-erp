import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BackupConsole } from "./BackupConsole";

describe("BackupConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("shows verified backup actions", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ code: 0, data: [{ id: 3, name: "每日备份", backup_type: "full", file_size: 1024, status: "completed", verification_status: "verified", drill_status: "" }] }) })));
    render(<BackupConsole />);
    expect(await screen.findByText("每日备份")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "校验备份" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建备份" }));
    expect(screen.getByRole("dialog", { name: "新建备份" })).toBeInTheDocument();
  });
});
