import { useEffect, useState } from "react";
import { CircleAlert, ClipboardCheck, PackageMinus, Plus, Truck } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Order = {
  id: number;
  code: string;
  stock_out_type_display: string;
  warehouse_name: string;
  total_quantity: number;
  total_amount: number;
  status: number;
  status_display: string;
};
type Warehouse = { id: number; name: string };
type Item = { id: number; code: string; name: string; standard_cost: number };

export function InventoryStockOutsConsole() {
  const [items, setItems] = useState<Order[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [catalog, setCatalog] = useState<Item[]>([]);
  const [open, setOpen] = useState(false);
  const [warehouseID, setWarehouseID] = useState("");
  const [itemID, setItemID] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const response = await api<LegacyResponse<Order[]>>("/inventory/api/stockout/");
      if (response.code !== 0) throw new Error(response.msg || "出库单加载失败");
      setItems(response.data ?? []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "出库单加载失败"); }
  };
  useEffect(() => { void load(); }, []);

  const openCreate = async () => {
    setError("");
    try {
      const [warehouseResponse, itemResponse] = await Promise.all([
        api<LegacyResponse<Warehouse[]>>("/inventory/api/warehouse/"),
        api<LegacyResponse<Item[]>>("/inventory/api/item/"),
      ]);
      setWarehouses(warehouseResponse.data ?? []);
      setCatalog(itemResponse.data ?? []);
      setOpen(true);
    } catch { setError("出库基础数据加载失败"); }
  };
  const transition = async (order: Order, action: "check" | "stock") => {
    setError("");
    try {
      const response = await api<LegacyResponse<null>>(`/inventory/api/stockout/${order.id}/${action}/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg || "操作失败");
      setNotice(action === "check" ? "出库单已审核" : "物料已出库");
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "操作失败"); }
  };
  const save = async () => {
    const selected = catalog.find((entry) => entry.id === Number(itemID));
    if (!warehouseID || !selected || Number(quantity) <= 0) { setError("请完整填写仓库、物料和数量"); return; }
    setError("");
    try {
      const response = await api<LegacyResponse<{ id: number }>>("/inventory/api/stockout/", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stock_out_type: "sale", warehouse_id: Number(warehouseID), items: [{ item_id: selected.id, quantity: Number(quantity), unit_cost: selected.standard_cost ?? 0 }] }),
      });
      if (response.code !== 0) throw new Error(response.msg || "创建出库单失败");
      setOpen(false); setNotice("出库单已创建，等待审核"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "创建出库单失败"); }
  };

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">库存履约</p><h1 className="page-title">出库管理</h1><span className="resource-count">待审核、已审核与已出库单据</span></div><button className="primary-command" type="button" onClick={() => void openCreate()}><Plus size={16} aria-hidden="true" />新增出库</button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span></div> : null}
    <div className="data-frame"><table><thead><tr><th>出库单</th><th>出库类型</th><th>出库仓库</th><th>数量 / 金额</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((order) => <tr key={order.id}><td><strong>{order.code}</strong></td><td>{order.stock_out_type_display}</td><td>{order.warehouse_name}</td><td>{order.total_quantity} / {order.total_amount.toFixed(2)}</td><td><span className="status-badge is-active">{order.status_display}</span></td><td className="table-actions">{order.status === 1 ? <button type="button" className="table-icon" title="审核出库单" aria-label="审核出库单" onClick={() => void transition(order, "check")}><ClipboardCheck size={16} /></button> : null}{order.status === 2 ? <button type="button" className="table-icon" title="执行出库" aria-label="执行出库" onClick={() => void transition(order, "stock")}><Truck size={16} /></button> : null}</td></tr>) : <tr><td className="empty-cell" colSpan={6}><PackageMinus size={18} aria-hidden="true" />暂无出库单</td></tr>}</tbody></table></div>
    {open ? <section className="form-dialog" role="dialog" aria-modal="true" aria-label="新增出库"><header><div><p className="eyebrow">新增单据</p><h2>新增出库</h2></div></header><div className="form-grid"><label className="form-field"><span>出库仓库 <b>*</b></span><select aria-label="出库仓库" value={warehouseID} onChange={(event) => setWarehouseID(event.target.value)}><option value="">请选择</option>{warehouses.map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select></label><label className="form-field"><span>出库物料 <b>*</b></span><select aria-label="出库物料" value={itemID} onChange={(event) => setItemID(event.target.value)}><option value="">请选择</option>{catalog.map((item) => <option key={item.id} value={item.id}>{item.code} - {item.name}</option>)}</select></label><button type="button" className="secondary-command" onClick={() => { if (!itemID && catalog[0]) setItemID(String(catalog[0].id)); }}>添加物料</button>{itemID ? <label className="form-field"><span>出库数量 <b>*</b></span><input aria-label="出库数量" type="number" min="0.0001" step="0.0001" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label> : null}</div><footer><button type="button" className="secondary-command" onClick={() => setOpen(false)}>取消</button><button type="button" className="primary-command" onClick={() => void save()}>保存</button></footer></section> : null}
  </div>;
}
