import { useEffect, useMemo, useState } from "react";
import { Check, Play, Plus, X } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type FlowType = "issue" | "return" | "scrap";
type FlowDocument = { id: number; code: string; production_plan_id: number; production_plan_name: string; material_issue_id: number; material_request_id: number; warehouse_id: number; warehouse_name: string; document_date: string; status: number; status_display: string; total_quantity: number; total_amount: number; reason: string; description: string };
type Warehouse = { id: number; name: string };
type Plan = { id: number; code: string; name: string };
type Item = { id: number; code: string; name: string; unit: string; standard_cost: number };
type MaterialRequestItem = { id: number; item_id: number; material_code: string; material_name: string; request_quantity: number; issued_quantity: number; unit_cost: number };
type MaterialRequest = { id: number; code: string; production_plan_id: number; status: number; items: MaterialRequestItem[] };

const config: Record<FlowType, { path: string; title: string; create: string; review: string; execute: string; reason: string }> = {
  issue: { path: "material-issue", title: "生产领料", create: "新建领料", review: "审核领料", execute: "执行领料", reason: "领料说明" },
  return: { path: "material-return", title: "生产退料", create: "新建退料", review: "审核退料", execute: "执行退料", reason: "退料原因" },
  scrap: { path: "material-scrap", title: "生产报废", create: "新建报废", review: "审核报废", execute: "执行报废", reason: "报废原因" },
};

export function ProductionMaterialFlowConsole({ type }: Readonly<{ type: FlowType }>) {
  const meta = config[type];
  const [records, setRecords] = useState<FlowDocument[]>([]);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [catalog, setCatalog] = useState<Item[]>([]);
  const [requests, setRequests] = useState<MaterialRequest[]>([]);
  const [open, setOpen] = useState(false);
  const [planID, setPlanID] = useState("");
  const [warehouseID, setWarehouseID] = useState("");
  const [requestID, setRequestID] = useState("");
  const [itemID, setItemID] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [reason, setReason] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState("");
  const endpoint = `/production/api/${meta.path}/`;
  const selectedRequest = useMemo(() => requests.find((request) => request.id === Number(requestID)), [requestID, requests]);
  const requestItems = useMemo(() => (selectedRequest?.items ?? []).filter((item) => item.request_quantity > item.issued_quantity), [selectedRequest]);

  const load = async () => {
    try {
      const response = await api<LegacyResponse<FlowDocument[]>>(endpoint);
      if (response.code !== 0) throw new Error(response.msg);
      setRecords(response.data ?? []); setError("");
    } catch { setError(`${meta.title}单加载失败`); }
  };
  useEffect(() => { void load(); }, [endpoint]);

  const begin = async () => {
    try {
      const [planResult, warehouseResult, itemResult, requestResult] = await Promise.all([
        api<LegacyResponse<Plan[]>>("/production/api/plan/"),
        api<LegacyResponse<Warehouse[]>>("/inventory/api/warehouse/"),
        api<LegacyResponse<Item[]>>("/inventory/api/item/"),
        type === "issue" ? api<LegacyResponse<MaterialRequest[]>>("/production/api/material-request/") : Promise.resolve({ data: [] as MaterialRequest[] }),
      ]);
      setPlans(planResult.data ?? []); setWarehouses(warehouseResult.data ?? []); setCatalog(itemResult.data ?? []);
      setRequests((requestResult.data ?? []).filter((request) => request.status === 2));
      setPlanID(""); setWarehouseID(""); setRequestID(""); setItemID(""); setQuantity("1"); setReason(""); setDescription(""); setOpen(true);
    } catch { setError("生产基础数据加载失败"); }
  };

  const selectRequest = (value: string) => {
    const request = requests.find((candidate) => candidate.id === Number(value));
    setRequestID(value); setItemID("");
    if (request) setPlanID(String(request.production_plan_id));
  };
  const selectItem = (value: string) => {
    setItemID(value);
    const requestItem = requestItems.find((item) => item.item_id === Number(value));
    if (requestItem) setQuantity(String(requestItem.request_quantity - requestItem.issued_quantity));
  };
  const save = async () => {
    const selected = catalog.find((item) => item.id === Number(itemID));
    const requestItem = requestItems.find((item) => item.item_id === Number(itemID));
    if (!planID || !warehouseID || !selected || Number(quantity) <= 0 || (type !== "issue" && !reason.trim()) || (requestID && !requestItem)) { setError("请完整填写单据和物料信息"); return; }
    if (requestItem && Number(quantity) > requestItem.request_quantity - requestItem.issued_quantity) { setError("领料数量超过申请可发数量"); return; }
    try {
      const body = {
        production_plan_id: Number(planID), warehouse_id: Number(warehouseID), reason: type === "issue" ? "" : reason.trim(), description: type === "issue" ? description.trim() : "",
        ...(type === "issue" && requestID ? { material_request_id: Number(requestID) } : {}),
        items: [{ item_id: selected.id, quantity: Number(quantity), unit_cost: requestItem?.unit_cost ?? selected.standard_cost ?? 0, ...(requestItem ? { material_request_item_id: requestItem.id } : {}) }],
      };
      const response = await api<LegacyResponse<unknown>>(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (response.code !== 0) throw new Error(response.msg);
      setOpen(false); await load();
    } catch { setError(`${meta.title}单保存失败`); }
  };
  const transition = async (id: number, action: "review" | "execute" | "cancel") => {
    try {
      const response = await api<LegacyResponse<null>>(`${endpoint}${id}/${action}/`, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg); await load();
    } catch { setError(`${meta.title}操作失败`); }
  };

  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">生产物料流转</p><h1 className="page-title">{meta.title}</h1></div><button type="button" className="primary-command" onClick={() => void begin()}><Plus size={16} />{meta.create}</button></div>{error ? <div className="error-state" role="alert">{error}</div> : null}<div className="data-frame"><table><thead><tr><th>单据编号</th><th>生产计划</th><th>仓库</th><th>数量</th><th>金额</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{records.length ? records.map((record) => <tr key={record.id}><td><strong>{record.code}</strong></td><td>{record.production_plan_name || record.production_plan_id}</td><td>{record.warehouse_name}</td><td>{record.total_quantity}</td><td>{record.total_amount}</td><td>{record.status_display}</td><td>{record.status === 1 ? <><button type="button" className="table-icon" aria-label={meta.review} title={meta.review} onClick={() => void transition(record.id, "review")}><Check size={16} /></button><button type="button" className="table-icon" aria-label="取消单据" title="取消单据" onClick={() => void transition(record.id, "cancel")}><X size={16} /></button></> : null}{record.status === 2 ? <><button type="button" className="table-icon" aria-label={meta.execute} title={meta.execute} onClick={() => void transition(record.id, "execute")}><Play size={16} /></button><button type="button" className="table-icon" aria-label="取消单据" title="取消单据" onClick={() => void transition(record.id, "cancel")}><X size={16} /></button></> : null}</td></tr>) : <tr><td className="empty-cell" colSpan={7}>暂无{meta.title}单</td></tr>}</tbody></table></div>{open ? <section className="form-dialog" role="dialog" aria-modal="true" aria-label={meta.create}><header><h2>{meta.create}</h2></header><div className="form-grid"><label className="form-field"><span>生产计划</span><select aria-label="生产计划" value={planID} disabled={type === "issue" && Boolean(requestID)} onChange={(event) => setPlanID(event.target.value)}><option value="">请选择</option>{plans.map((plan) => <option key={plan.id} value={plan.id}>{plan.code} - {plan.name}</option>)}</select></label>{type === "issue" ? <label className="form-field"><span>领料申请</span><select aria-label="领料申请" value={requestID} onChange={(event) => selectRequest(event.target.value)}><option value="">不关联申请</option>{requests.map((request) => <option key={request.id} value={request.id}>{request.code}</option>)}</select></label> : null}<label className="form-field"><span>仓库</span><select aria-label="仓库" value={warehouseID} onChange={(event) => setWarehouseID(event.target.value)}><option value="">请选择</option>{warehouses.map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select></label><label className="form-field"><span>物料</span><select aria-label="物料" value={itemID} onChange={(event) => selectItem(event.target.value)}><option value="">请选择</option>{(type === "issue" && requestID ? requestItems.map((item) => <option key={item.id} value={item.item_id}>{item.material_code} - {item.material_name}</option>) : catalog.map((item) => <option key={item.id} value={item.id}>{item.code} - {item.name}</option>))}</select></label><label className="form-field"><span>数量</span><input aria-label="数量" type="number" min="0.0001" step="0.0001" value={quantity} onChange={(event) => setQuantity(event.target.value)} /></label><label className="form-field"><span>{meta.reason}</span><textarea aria-label={meta.reason} value={type === "issue" ? description : reason} onChange={(event) => type === "issue" ? setDescription(event.target.value) : setReason(event.target.value)} /></label></div><footer><button type="button" className="secondary-command" onClick={() => setOpen(false)}>取消</button><button type="button" className="primary-command" onClick={() => void save()}>保存</button></footer></section> : null}</div>;
}
