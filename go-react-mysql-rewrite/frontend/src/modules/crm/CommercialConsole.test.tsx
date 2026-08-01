import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CommercialConsole } from "./CommercialConsole";
describe("CommercialConsole", () => { afterEach(() => { cleanup(); vi.unstubAllGlobals(); }); it("lists opportunities and approves a quote with its version", async () => { const fetchMock = vi.fn().mockResolvedValueOnce({ ok:true,json:async()=>({code:0,data:[{id:1,name:"年度服务",stage:"proposal",amount:"10000"}]}) }).mockResolvedValueOnce({ok:true,json:async()=>({code:0,data:[{id:9,number:"Q-1",status:"submitted",total_amount:"10000",version:3}]})}).mockResolvedValueOnce({ok:true,json:async()=>({code:0,data:{status:"approved"}})}).mockResolvedValueOnce({ ok:true,json:async()=>({code:0,data:[{id:1,name:"年度服务",stage:"proposal",amount:"10000"}]}) }).mockResolvedValueOnce({ok:true,json:async()=>({code:0,data:[{id:9,number:"Q-1",status:"approved",total_amount:"10000",version:4}]})}); vi.stubGlobal("fetch",fetchMock); render(<CommercialConsole/>); expect(await screen.findByText("年度服务")).toBeInTheDocument(); fireEvent.click(await screen.findByRole("button",{name:"批准报价 Q-1"})); await screen.findByText("报价已批准"); expect(fetchMock).toHaveBeenNthCalledWith(3,"/customer/crm/quotes/9/approve/",expect.objectContaining({method:"POST"})); }); });

describe("CommercialConsole workflow", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("creates an opportunity using the shared form submission format", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok:true, json:async()=>({code:0,data:[]}) })
      .mockResolvedValueOnce({ ok:true, json:async()=>({code:0,data:[]}) })
      .mockResolvedValueOnce({ ok:true, json:async()=>({code:0,data:{id:1}}) })
      .mockResolvedValueOnce({ ok:true, json:async()=>({code:0,data:[]}) })
      .mockResolvedValueOnce({ ok:true, json:async()=>({code:0,data:[]}) });
    vi.stubGlobal("fetch", fetchMock);
    render(<CommercialConsole/>);
    fireEvent.click(await screen.findByRole("button", { name:"新增商机" }));
    fireEvent.change(screen.getByLabelText("商机名称"), { target:{ value:"年度续约" } });
    fireEvent.change(screen.getByLabelText("客户 ID"), { target:{ value:"12" } });
    fireEvent.click(screen.getByRole("button", { name:"保存商机" }));
    await screen.findByText("商机已保存");
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/customer/crm/opportunities/create/", expect.objectContaining({ method:"POST", body:expect.any(URLSearchParams) }));
  });
});
