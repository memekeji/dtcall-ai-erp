import { useEffect, useState } from "react";
import { Check, CircleAlert } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Adjustment = { id: number; code: string; item_name: string; warehouse_name: string; batch_number?: string; before_unit_cost: number; new_unit_cost: number; quantity: number; adjustment_amount: number; status: string; status_display: string; remark?: string };

export function InventoryCostAdjustmentsConsole() {
  const [items, setItems] = useState<Adjustment[]>([]);
  const [error, setError] = useState("");
  const load = async () => {
    try {
      const response = await api<LegacyResponse<Adjustment[]>>("/inventory/api/cost-adjustment/");
      if (response.code !== 0) throw new Error(response.msg || "成本调整单加载失败");
      setItems(response.data ?? []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "成本调整单加载失败"); }
  };
  useEffect(() => { void load(); }, []);
  const approve = async (id: number) => {
    try {
      setError("");
      const response = await api<LegacyResponse<null>>(`/inventory/api/cost-adjustment/${id}/approve/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg || "审批失败");
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "审批失败"); }
  };
  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">库存核算</p><h1 className="page-title">成本调整</h1></div></div>{error ? <div className="error-state" role="alert"><CircleAlert size={17} />{error}</div> : null}<div className="data-frame"><table><thead><tr><th>调整单</th><th>物料 / 仓库</th><th>成本变动</th><th>数量</th><th>调整金额</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.code}</strong></td><td>{item.item_name}<small>{item.warehouse_name}{item.batch_number ? ` · ${item.batch_number}` : ""}</small></td><td>{item.before_unit_cost.toFixed(4)} → {item.new_unit_cost.toFixed(4)}</td><td>{item.quantity}</td><td>{item.adjustment_amount.toFixed(2)}</td><td>{item.status_display}</td><td>{item.status === "pending" ? <button type="button" className="table-icon" aria-label="审批成本调整" title="审批成本调整" onClick={() => void approve(item.id)}><Check size={16} /></button> : null}</td></tr>) : <tr><td className="empty-cell" colSpan={7}>暂无成本调整单</td></tr>}</tbody></table></div></div>;
}
