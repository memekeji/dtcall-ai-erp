import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CircleAlert, RefreshCw } from "lucide-react";
import { api } from "../../shared/api/client";

type Balance = { id: number; item_code: string; item_name: string; item_unit: string; category_name: string; warehouse_name: string; location_name: string; batch_number: string; quantity: number; locked_quantity: number; available_quantity: number; unit_cost: number; total_cost: number; status: string; status_display: string; expiry_date: string };
type Warehouse = { id: number; name: string };
type BalanceResponse = { code: number; msg?: string; data: Balance[]; total?: { total_quantity: number; total_value: number } };

export function InventoryBalancesConsole() {
  const [items, setItems] = useState<Balance[]>([]); const [warehouses, setWarehouses] = useState<Warehouse[]>([]); const [total, setTotal] = useState({ total_quantity: 0, total_value: 0 }); const [loading, setLoading] = useState(true); const [error, setError] = useState(""); const [filters, setFilters] = useState({ item_code: "", item_name: "", warehouse_id: "", status: "" });
  const load = useCallback(async (nextFilters = filters) => {
    setLoading(true); setError("");
    try {
      const params = new URLSearchParams(Object.entries(nextFilters).filter(([, value]) => value) as [string, string][]);
      const response = await api<BalanceResponse>(`/inventory/api/${params.size ? `?${params}` : ""}`);
      if (response.code !== 0) throw new Error(response.msg ?? "库存数据加载失败");
      setItems(response.data ?? []); setTotal(response.total ?? { total_quantity: 0, total_value: 0 });
    } catch (cause) { setError(cause instanceof Error ? cause.message : "库存数据加载失败"); } finally { setLoading(false); }
  }, [filters]);
  useEffect(() => { void load(); void api<{ code: number; data: Warehouse[] }>("/inventory/api/warehouse/").then((response) => setWarehouses(response.data ?? [])).catch(() => setWarehouses([])); }, [load]);
  function search(event: FormEvent) { event.preventDefault(); void load(); }
  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">库存管理</p><h1 className="page-title">库存查询</h1><span className="resource-count">当前 {items.length} 条</span></div><div className="summary-strip"><span>库存数量 {total.total_quantity}</span><span>库存价值 {currency(total.total_value)}</span></div></div><form className="enterprise-toolbar" onSubmit={search}><input aria-label="物料编码" placeholder="物料编码" value={filters.item_code} onChange={(event) => setFilters((value) => ({ ...value, item_code: event.target.value }))} /><input aria-label="物料名称" placeholder="物料名称" value={filters.item_name} onChange={(event) => setFilters((value) => ({ ...value, item_name: event.target.value }))} /><select aria-label="仓库" value={filters.warehouse_id} onChange={(event) => setFilters((value) => ({ ...value, warehouse_id: event.target.value }))}><option value="">全部仓库</option>{warehouses.map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select><select aria-label="库存状态" value={filters.status} onChange={(event) => setFilters((value) => ({ ...value, status: event.target.value }))}><option value="">全部状态</option><option value="normal">正常</option><option value="locked">锁定</option><option value="quarantine">隔离</option></select><button type="submit" className="secondary-command">查询</button><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></form>{error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}<div className="data-frame enterprise-table"><table><thead><tr><th>物料编码</th><th>物料名称</th><th>分类</th><th>仓库</th><th>库位</th><th>批次号</th><th>库存数量</th><th>锁定数量</th><th>可用数量</th><th>单位成本</th><th>总成本</th><th>状态</th><th>过期日期</th></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td>{item.item_code}</td><td><strong>{item.item_name}</strong><small>{item.item_unit}</small></td><td>{item.category_name || "未分类"}</td><td>{item.warehouse_name}</td><td>{item.location_name || "-"}</td><td>{item.batch_number || "-"}</td><td>{item.quantity}</td><td>{item.locked_quantity}</td><td>{item.available_quantity}</td><td>{Number(item.unit_cost).toFixed(4)}</td><td>{currency(item.total_cost)}</td><td><span className={`status-badge ${item.status === "normal" ? "is-active" : "is-inactive"}`}>{item.status_display || item.status}</span></td><td>{item.expiry_date || "-"}</td></tr>) : <tr><td className="empty-cell" colSpan={13}>{loading ? "正在加载..." : "暂无库存数据"}</td></tr>}</tbody></table></div></div>;
}

function currency(value: number) { return Number(value || 0).toFixed(2); }
