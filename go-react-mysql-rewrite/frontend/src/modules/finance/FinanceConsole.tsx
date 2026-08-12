import { useCallback, useEffect, useState } from "react";
import { CircleAlert, FileText, Plus, ReceiptText, RefreshCw, Send, Trash2, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Tab = "invoices" | "incomes" | "payments";
type Invoice = { id: number; code: string; amount: string; enter_amount: string; invoice_title: string; invoice_tax?: string; invoice_type: number; remark?: string };
type Income = { id: number; invoice_id: number; amount: string; income_date: string; remark: string };
type Payment = { id: number; amount: string; payment_date: string; remark: string; customer_id: number; expense_id: number };
type FinanceItem = Invoice | Income | Payment;

const tabs: Array<{ key: Tab; label: string; icon: typeof FileText }> = [
  { key: "invoices", label: "发票", icon: FileText },
  { key: "incomes", label: "回款", icon: ReceiptText },
  { key: "payments", label: "付款", icon: Send },
];

export function FinanceConsole() {
  const [tab, setTab] = useState<Tab>("invoices");
  const [items, setItems] = useState<FinanceItem[]>([]);
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    const path = tab === "invoices" ? "/finance/invoice/datalist/" : tab === "incomes" ? "/finance/income/datalist/" : "/finance/payment/datalist/";
    try {
      const response = await api<LegacyResponse<FinanceItem[]>>(path);
      if (response.code !== 0) throw new Error(response.msg ?? "财务单据加载失败");
      setItems(response.data ?? []);
      if (tab === "invoices") setInvoices((response.data ?? []) as Invoice[]);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "财务单据加载失败"); }
    finally { setLoading(false); }
  }, [tab]);
  useEffect(() => { void load(); }, [load]);

  async function remove(id: number) {
    const noun = tab === "invoices" ? "发票" : tab === "incomes" ? "回款" : "付款";
    if (!window.confirm(`删除该${noun}记录？`)) return;
    const path = tab === "invoices" ? `/finance/invoice/del/${id}/` : tab === "incomes" ? `/finance/income/del/${id}/` : `/finance/payment/del/${id}/`;
    try {
      const response = await api<LegacyResponse<unknown>>(path, { method: "POST" });
      if (response.code !== 0) throw new Error(response.msg ?? "删除失败");
      setNotice(response.msg ?? "删除成功"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "删除失败"); }
  }

  async function save(values: Record<string, string>) {
    const path = tab === "invoices" ? "/finance/invoice/add/" : tab === "incomes" ? "/finance/income/add/" : "/finance/payment/add/";
    try {
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      setNotice(response.msg ?? "添加成功"); setCreating(false); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "保存失败"); }
  }

  const label = tabs.find((entry) => entry.key === tab)?.label ?? "发票";
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">财务管理</p><h1 className="page-title">财务单据</h1></div><button className="primary-command" type="button" onClick={() => setCreating(true)}><Plus size={16} />新增{label}</button></div>
    <div className="tool-row" role="tablist" aria-label="财务单据类型">{tabs.map(({ key, label: tabLabel, icon: Icon }) => <button key={key} type="button" role="tab" aria-selected={tab === key} className={tab === key ? "primary-command" : "secondary-command"} onClick={() => { setTab(key); setCreating(false); }}><Icon size={16} />{tabLabel}</button>)}<button type="button" className="icon-button" title="刷新列表" aria-label="刷新列表" onClick={() => void load()}><RefreshCw size={17} /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span></div> : null}
    <FinanceTable tab={tab} items={items} loading={loading} onDelete={remove} />
    {creating ? <FinanceDialog tab={tab} invoices={invoices} onClose={() => setCreating(false)} onSave={save} /> : null}
  </div>;
}

function FinanceTable({ tab, items, loading, onDelete }: { tab: Tab; items: FinanceItem[]; loading: boolean; onDelete: (id: number) => void }) {
  if (tab === "invoices") return <div className="data-frame"><table><thead><tr><th>发票号码</th><th>开票抬头</th><th>开票金额</th><th>已回款</th><th>操作</th></tr></thead><tbody>{items.length ? (items as Invoice[]).map((item) => <tr key={item.id}><td><code>{item.code}</code></td><td>{item.invoice_title}</td><td>{item.amount}</td><td>{item.enter_amount}</td><td><DeleteButton id={item.id} onDelete={onDelete} /></td></tr>) : <Empty loading={loading} columns={5} />}</tbody></table></div>;
  if (tab === "incomes") return <div className="data-frame"><table><thead><tr><th>关联发票</th><th>回款金额</th><th>回款日期</th><th>备注</th><th>操作</th></tr></thead><tbody>{items.length ? (items as Income[]).map((item) => <tr key={item.id}><td>#{item.invoice_id}</td><td>{item.amount}</td><td>{item.income_date}</td><td>{item.remark || "-"}</td><td><DeleteButton id={item.id} onDelete={onDelete} /></td></tr>) : <Empty loading={loading} columns={5} />}</tbody></table></div>;
  return <div className="data-frame"><table><thead><tr><th>付款金额</th><th>付款日期</th><th>关联客户</th><th>备注</th><th>操作</th></tr></thead><tbody>{items.length ? (items as Payment[]).map((item) => <tr key={item.id}><td>{item.amount}</td><td>{item.payment_date}</td><td>{item.customer_id ? `#${item.customer_id}` : "-"}</td><td>{item.remark || "-"}</td><td><DeleteButton id={item.id} onDelete={onDelete} /></td></tr>) : <Empty loading={loading} columns={5} />}</tbody></table></div>;
}

function Empty({ loading, columns }: { loading: boolean; columns: number }) { return <tr><td colSpan={columns} className="empty-cell">{loading ? "正在加载..." : "暂无记录"}</td></tr>; }
function DeleteButton({ id, onDelete }: { id: number; onDelete: (id: number) => void }) { return <button type="button" className="table-icon danger" title="删除记录" aria-label="删除记录" onClick={() => void onDelete(id)}><Trash2 size={15} /></button>; }

function FinanceDialog({ tab, invoices, onClose, onSave }: { tab: Tab; invoices: Invoice[]; onClose: () => void; onSave: (values: Record<string, string>) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  const title = tab === "invoices" ? "新增发票" : tab === "incomes" ? "新增回款" : "新增付款";
  async function submit(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Record<string, string>); } finally { setSaving(false); } }
  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-label={title}><header><h2>{title}</h2><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header><form onSubmit={submit}>{tab === "invoices" ? <InvoiceFields /> : tab === "incomes" ? <IncomeFields invoices={invoices} /> : <PaymentFields />}<footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : `保存${title.slice(2)}`}</button></footer></form></section></div>;
}

function InvoiceFields() { return <div className="form-grid"><Field label="发票号码" name="code" required /><Field label="开票抬头" name="invoice_title" required /><Field label="发票金额" name="amount" type="number" required /><Field label="税号" name="invoice_tax" /><label className="form-field"><span>发票类型 <b>*</b></span><select name="invoice_type" aria-label="发票类型" defaultValue="1"><option value="1">普通发票</option><option value="2">专用发票</option><option value="3">电子发票</option></select></label><Field label="客户ID" name="customer_id" type="number" /><Field label="合同ID" name="contract_id" type="number" /><Field label="项目ID" name="project_id" type="number" /><TextArea label="备注" name="remark" /></div>; }
function IncomeFields({ invoices }: { invoices: Invoice[] }) { return <div className="form-grid"><label className="form-field"><span>关联发票 <b>*</b></span><select name="invoice_id" aria-label="关联发票" required><option value="">请选择</option>{invoices.map((invoice) => <option key={invoice.id} value={invoice.id}>{invoice.code} - {invoice.invoice_title}</option>)}</select></label><Field label="回款金额" name="amount" type="number" required /><Field label="回款日期" name="income_date" type="date" required /><TextArea label="备注" name="remark" /></div>; }
function PaymentFields() { return <div className="form-grid"><Field label="付款金额" name="amount" type="number" required /><Field label="付款日期" name="payment_date" type="date" required /><Field label="关联客户ID" name="customer_id" type="number" /><Field label="关联报销ID" name="expense_id" type="number" /><Field label="采购订单ID" name="purchase_order_id" type="number" /><Field label="采购合同ID" name="purchase_contract_id" type="number" /><Field label="项目ID" name="project_id" type="number" /><TextArea label="备注" name="remark" /></div>; }
function Field({ label, name, type = "text", required = false }: { label: string; name: string; type?: string; required?: boolean }) { return <label className="form-field"><span>{label} {required ? <b>*</b> : null}</span><input name={name} aria-label={label} type={type} min={type === "number" ? "0.01" : undefined} step={type === "number" ? "0.01" : undefined} required={required} /></label>; }
function TextArea({ label, name }: { label: string; name: string }) { return <label className="form-field"><span>{label}</span><textarea name={name} aria-label={label} rows={2} /></label>; }
