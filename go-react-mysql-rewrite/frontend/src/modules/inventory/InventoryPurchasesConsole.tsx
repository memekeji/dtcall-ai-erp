import { useEffect, useState } from "react";
import { ClipboardCheck, PackageCheck, Plus } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type PurchaseOrder = { id: number; code: string; supplier_name: string; status: number };
type Option = { id: number; name: string; code?: string; standard_cost?: number };

const statusText = (status: number) => ({ 1: "待审核", 2: "已审核", 3: "执行中", 4: "已完成", 5: "已取消", 6: "已中止" }[status] ?? "未知");

export function InventoryPurchasesConsole() {
  const [records, setRecords] = useState<PurchaseOrder[]>([]);
  const [suppliers, setSuppliers] = useState<Option[]>([]);
  const [warehouses, setWarehouses] = useState<Option[]>([]);
  const [items, setItems] = useState<Option[]>([]);
  const [open, setOpen] = useState(false);
  const [supplier, setSupplier] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [item, setItem] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [unitPrice, setUnitPrice] = useState("0");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const response = await api<LegacyResponse<PurchaseOrder[]>>("/inventory/api/purchase/");
      if (response.code !== 0) throw new Error(response.msg);
      setRecords(response.data ?? []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "采购单加载失败");
    }
  };

  useEffect(() => { void load(); }, []);

  const create = async () => {
    setError("");
    try {
      const [supplierResponse, warehouseResponse, itemResponse] = await Promise.all([
        api<LegacyResponse<Option[]>>("/contract/supplier/datalist/?page=1&limit=200"),
        api<LegacyResponse<Option[]>>("/inventory/api/warehouse/"),
        api<LegacyResponse<Option[]>>("/inventory/api/item/"),
      ]);
      if (supplierResponse.code || warehouseResponse.code || itemResponse.code) throw new Error("采购基础数据加载失败");
      setSuppliers(supplierResponse.data ?? []);
      setWarehouses(warehouseResponse.data ?? []);
      setItems(itemResponse.data ?? []);
      setSupplier(""); setWarehouse(""); setItem(""); setQuantity("1"); setUnitPrice("0");
      setOpen(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "采购基础数据加载失败");
    }
  };

  const changeItem = (value: string) => {
    setItem(value);
    const selected = items.find((candidate) => candidate.id === Number(value));
    if (selected) setUnitPrice(String(selected.standard_cost ?? 0));
  };

  const save = async () => {
    const selected = items.find((candidate) => candidate.id === Number(item));
    const parsedQuantity = Number(quantity);
    const parsedUnitPrice = Number(unitPrice);
    if (!supplier || !warehouse || !selected || !Number.isFinite(parsedQuantity) || parsedQuantity <= 0 || !Number.isFinite(parsedUnitPrice) || parsedUnitPrice < 0) {
      setError("请完整填写采购订单");
      return;
    }
    try {
      const response = await api<LegacyResponse<unknown>>("/inventory/api/purchase/", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ supplier_id: Number(supplier), warehouse_id: Number(warehouse), items: [{ item_id: selected.id, quantity: parsedQuantity, unit_price: parsedUnitPrice }] }),
      });
      if (response.code !== 0) throw new Error(response.msg);
      setOpen(false);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "创建采购单失败");
    }
  };

  const action = async (id: number, actionName: "review" | "receive") => {
    try {
      setError("");
      const response = await api<LegacyResponse<null>>(`/inventory/api/purchase/${id}/${actionName}/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "操作失败");
    }
  };

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">库存履约</p><h1 className="page-title">采购订单</h1></div><button type="button" className="primary-command" onClick={() => void create()}><Plus size={16} />新建订单</button></div>
    {error ? <div className="error-state" role="alert">{error}</div> : null}
    <div className="data-frame"><table><thead><tr><th>采购单号</th><th>供应商</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{records.length ? records.map((record) => <tr key={record.id}><td><strong>{record.code}</strong></td><td>{record.supplier_name}</td><td>{statusText(record.status)}</td><td className="table-actions">{record.status === 1 ? <button className="table-icon" type="button" title="审核采购单" aria-label="审核采购单" onClick={() => void action(record.id, "review")}><ClipboardCheck size={16} /></button> : null}{record.status === 2 || record.status === 3 ? <button className="table-icon" type="button" title="确认收货" aria-label="确认收货" onClick={() => void action(record.id, "receive")}><PackageCheck size={16} /></button> : null}</td></tr>) : <tr><td className="empty-cell" colSpan={4}>暂无采购订单</td></tr>}</tbody></table></div>
    {open ? <section className="form-dialog" role="dialog" aria-modal="true" aria-label="新建采购订单"><header><h2>新建采购订单</h2></header><div className="form-grid"><label className="form-field"><span>供应商</span><select aria-label="供应商" value={supplier} onChange={(event) => setSupplier(event.target.value)}><option value="">请选择供应商</option>{suppliers.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}</select></label><label className="form-field"><span>收货仓库</span><select aria-label="收货仓库" value={warehouse} onChange={(event) => setWarehouse(event.target.value)}><option value="">请选择仓库</option>{warehouses.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}</select></label><label className="form-field"><span>采购物料</span><select aria-label="采购物料" value={item} onChange={(event) => changeItem(event.target.value)}><option value="">请选择物料</option>{items.map((entry) => <option key={entry.id} value={entry.id}>{entry.code ? `${entry.code} - ` : ""}{entry.name}</option>)}</select></label><label className="form-field"><span>采购数量</span><input aria-label="采购数量" type="number" min="0.0001" step="0.0001" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label><label className="form-field"><span>采购单价</span><input aria-label="采购单价" type="number" min="0" step="0.01" value={unitPrice} onChange={(event) => setUnitPrice(event.target.value)} /></label></div><footer><button type="button" className="secondary-command" onClick={() => setOpen(false)}>取消</button><button type="button" className="primary-command" onClick={() => void save()}>保存</button></footer></section> : null}
  </div>;
}
