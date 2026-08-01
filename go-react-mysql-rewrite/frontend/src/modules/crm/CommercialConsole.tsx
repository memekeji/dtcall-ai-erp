import { FormEvent, useCallback, useEffect, useState } from "react";
import { Check, CircleAlert, FilePlus2, Plus, RefreshCw, Send, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Opportunity = { id:number; name:string; customer_id:number; pipeline_id:number; stage:string; amount:string; version:number; expected_close_date:string };
type Quote = { id:number; number:string; opportunity_id:number; customer_id:number; status:string; total_amount:string; version:number; reject_reason:string };
type QuoteLine = { id:number; product_name:string; specification:string; quantity:string; unit_price:string; discount_rate:string; amount:string };
type QuoteDetail = { quote:Quote; lines:QuoteLine[] };

const stages = ["qualification", "proposal", "negotiation", "won", "lost"];
const labels: Record<string, string> = { qualification:"需求确认", proposal:"方案报价", negotiation:"商务谈判", won:"赢单", lost:"输单", draft:"草稿", submitted:"待审批", approved:"已审批", rejected:"已驳回", accepted:"已接受", converted:"已转化" };
const title = (value:string) => labels[value] ?? value;

export function CommercialConsole() {
  const [opportunities, setOpportunities] = useState<Opportunity[]>([]);
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [opportunityOpen, setOpportunityOpen] = useState(false);
  const [quoteOpen, setQuoteOpen] = useState(false);
  const [detail, setDetail] = useState<QuoteDetail | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const [opportunityResponse, quoteResponse] = await Promise.all([
        api<LegacyResponse<Opportunity[]>>("/customer/crm/opportunities/data/"),
        api<LegacyResponse<Quote[]>>("/customer/crm/quotes/"),
      ]);
      if (opportunityResponse.code !== 0 || quoteResponse.code !== 0) throw new Error(opportunityResponse.msg || quoteResponse.msg || "CRM 数据加载失败");
      setOpportunities(opportunityResponse.data ?? []);
      setQuotes(quoteResponse.data ?? []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "CRM 数据加载失败"); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function post(path:string, values:Record<string, string | number>) {
    const response = await formPost(path, values);
    if (response.code !== 0) throw new Error(response.msg || "操作失败");
    return response;
  }
  async function openDetail(id:number) {
    try {
      const response = await api<LegacyResponse<QuoteDetail>>(`/customer/crm/quotes/${id}/`);
      if (response.code !== 0) throw new Error(response.msg || "报价加载失败");
      setDetail(response.data);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "报价加载失败"); }
  }
  async function moveOpportunity(item:Opportunity, stage:string) {
    try { await post(`/customer/crm/opportunities/${item.id}/stage/`, { stage, version:item.version }); setNotice("商机阶段已更新"); await load(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "商机阶段更新失败"); }
  }
  async function action(item:Quote, action:string) {
    const reason = action === "reject" ? window.prompt("请输入驳回原因") ?? "" : "";
    if (action === "reject" && !reason.trim()) return;
    try {
      const response = await post(`/customer/crm/quotes/${item.id}/${action}/`, { version:item.version, reason });
      const conversion = (response as LegacyResponse<unknown> & { conversion?: { order_number:string; contract_number:string } }).conversion;
      const actionLabel: Record<string, string> = { submit:"提交", approve:"批准", reject:"驳回", revise:"修订", accept:"接受", convert:"转化" };
      setNotice(conversion ? `报价已转化为 ${conversion.order_number} / ${conversion.contract_number}` : `报价已${actionLabel[action]}`);
      setDetail(null); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "报价操作失败"); }
  }
  const actionButtons = (item:Quote) => <div className="table-actions">
    {item.status === "draft" && <button type="button" className="table-icon" title="提交报价" aria-label={`提交报价 ${item.number}`} onClick={() => void action(item, "submit")}><Send size={15}/></button>}
    {item.status === "submitted" && <button type="button" className="table-icon" title="批准报价" aria-label={`批准报价 ${item.number}`} onClick={() => void action(item, "approve")}><Check size={15}/></button>}
    {item.status === "submitted" && <button type="button" className="table-icon danger" title="驳回报价" aria-label={`驳回报价 ${item.number}`} onClick={() => void action(item, "reject")}><X size={15}/></button>}
    {item.status === "rejected" && <button type="button" className="table-icon" title="修订报价" aria-label={`修订报价 ${item.number}`} onClick={() => void action(item, "revise")}><RefreshCw size={15}/></button>}
    {item.status === "approved" && <button type="button" className="table-icon" title="接受报价" aria-label={`接受报价 ${item.number}`} onClick={() => void action(item, "accept")}><Check size={15}/></button>}
    {item.status === "accepted" && <button type="button" className="table-icon" title="转化报价" aria-label={`转化报价 ${item.number}`} onClick={() => void action(item, "convert")}><FilePlus2 size={15}/></button>}
  </div>;
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">客户关系管理</p><h1 className="page-title">商机与报价</h1></div><div className="heading-actions"><button className="secondary-command" type="button" onClick={() => setQuoteOpen(true)}><FilePlus2 size={16}/>新增报价</button><button className="primary-command" type="button" aria-label="新增商机" onClick={() => setOpportunityOpen(true)}><Plus size={16}/>新增商机</button></div></div>
    <div className="tool-row"><button className="icon-button" type="button" title="刷新" aria-label="刷新" onClick={() => void load()}><RefreshCw size={16}/></button></div>
    {notice && <div className="notice" role="status">{notice}</div>}{error && <div className="error-state" role="alert"><CircleAlert size={18}/>{error}</div>}
    <section className="data-frame"><table><thead><tr><th>商机</th><th>客户</th><th>阶段</th><th>预计金额</th><th>操作</th></tr></thead><tbody>{opportunities.map(item => <tr key={item.id}><td><strong>{item.name}</strong></td><td>{item.customer_id}</td><td><select aria-label={`${item.name}阶段`} value={item.stage} disabled={item.stage === "won" || item.stage === "lost"} onChange={event => void moveOpportunity(item, event.target.value)}>{stages.map(stage => <option key={stage} value={stage}>{title(stage)}</option>)}</select></td><td>{item.amount}</td><td>{item.expected_close_date || "-"}</td></tr>)}{!opportunities.length && <tr><td className="empty-cell" colSpan={5}>暂无商机</td></tr>}</tbody></table></section>
    <section className="data-frame"><table><thead><tr><th>报价单</th><th>客户</th><th>状态</th><th>含税金额</th><th>操作</th></tr></thead><tbody>{quotes.map(item => <tr key={item.id}><td><button type="button" className="text-button" onClick={() => void openDetail(item.id)}>{item.number}</button></td><td>{item.customer_id}</td><td>{title(item.status)}</td><td>{item.total_amount}</td><td>{actionButtons(item)}</td></tr>)}{!quotes.length && <tr><td className="empty-cell" colSpan={5}>暂无报价单</td></tr>}</tbody></table></section>
    {opportunityOpen && <OpportunityDialog close={() => setOpportunityOpen(false)} save={async values => { await post("/customer/crm/opportunities/create/", values); setNotice("商机已保存"); setOpportunityOpen(false); await load(); }} />}
    {quoteOpen && <QuoteDialog close={() => setQuoteOpen(false)} save={async values => { await post("/customer/crm/quotes/create/", values); setNotice("报价已创建"); setQuoteOpen(false); await load(); }} />}
    {detail && <QuoteDetailDialog detail={detail} close={() => setDetail(null)} action={action} saveLine={async values => { await post(`/customer/crm/quotes/${detail.quote.id}/lines/`, values); await openDetail(detail.quote.id); await load(); }} />}
  </div>;
}

function OpportunityDialog({ close, save }:{ close:()=>void; save:(values:Record<string, string | number>)=>Promise<void> }) { const submit = async (event:FormEvent<HTMLFormElement>) => { event.preventDefault(); const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string,string>; await save(values); }; return <div className="modal-backdrop" role="dialog" aria-label="新增商机"><form className="form-dialog" onSubmit={event => void submit(event)}><h2>新增商机</h2><label>商机名称<input name="name" aria-label="商机名称" required /></label><label>客户 ID<input name="customer_id" aria-label="客户 ID" type="number" min="1" required /></label><label>销售管道 ID<input name="pipeline_id" type="number" defaultValue="0" /></label><label>阶段<select name="stage" defaultValue="qualification">{stages.slice(0,3).map(stage => <option key={stage} value={stage}>{title(stage)}</option>)}</select></label><label>预计金额<input name="amount" type="number" min="0" step="0.01" defaultValue="0" /></label><label>预计成交日期<input name="expected_close_date" type="date" /></label><div className="dialog-actions"><button type="button" className="secondary-command" onClick={close}>取消</button><button className="primary-command" type="submit">保存商机</button></div></form></div>; }
function QuoteDialog({ close, save }:{ close:()=>void; save:(values:Record<string, string | number>)=>Promise<void> }) { const submit = async (event:FormEvent<HTMLFormElement>) => { event.preventDefault(); await save(Object.fromEntries(new FormData(event.currentTarget)) as Record<string,string>); }; return <div className="modal-backdrop" role="dialog" aria-label="新增报价"><form className="form-dialog" onSubmit={event => void submit(event)}><h2>新增报价</h2><label>报价标题<input name="title" required /></label><label>商机 ID<input name="opportunity_id" type="number" min="1" required /></label><label>客户 ID<input name="customer_id" type="number" min="1" required /></label><label>有效期<input name="valid_until" type="date" /></label><div className="dialog-actions"><button type="button" className="secondary-command" onClick={close}>取消</button><button className="primary-command" type="submit">保存报价</button></div></form></div>; }
function QuoteDetailDialog({ detail, close, action, saveLine }:{ detail:QuoteDetail; close:()=>void; action:(quote:Quote, action:string)=>Promise<void>; saveLine:(values:Record<string,string | number>)=>Promise<void> }) { const submit = async (event:FormEvent<HTMLFormElement>) => { event.preventDefault(); await saveLine(Object.fromEntries(new FormData(event.currentTarget)) as Record<string,string>); event.currentTarget.reset(); }; return <div className="modal-backdrop" role="dialog" aria-label="报价明细"><div className="form-dialog"><div className="dialog-heading"><h2>{detail.quote.number} 明细</h2><button type="button" className="table-icon" aria-label="关闭" onClick={close}><X size={16}/></button></div><p>状态：{title(detail.quote.status)}，金额：{detail.quote.total_amount}</p><table><thead><tr><th>产品</th><th>规格</th><th>数量</th><th>单价</th><th>折扣</th><th>金额</th></tr></thead><tbody>{detail.lines.map(line => <tr key={line.id}><td>{line.product_name}</td><td>{line.specification}</td><td>{line.quantity}</td><td>{line.unit_price}</td><td>{line.discount_rate}</td><td>{line.amount}</td></tr>)}</tbody></table>{detail.quote.status === "draft" && <form onSubmit={event => void submit(event)}><h3>新增明细</h3><label>产品<input name="product_name" required /></label><label>规格<input name="specification" /></label><label>数量<input name="quantity" type="number" step="0.0001" min="0.0001" required /></label><label>单价<input name="unit_price" type="number" step="0.0001" min="0.0001" required /></label><label>折扣<input name="discount_rate" type="number" step="0.0001" min="0" max="1" defaultValue="1" /></label><button className="primary-command" type="submit">保存明细</button></form>}<div className="dialog-actions"><button className="secondary-command" type="button" onClick={close}>关闭</button>{detail.quote.status !== "converted" && <button className="primary-command" type="button" onClick={() => void action(detail.quote, detail.quote.status === "draft" ? "submit" : detail.quote.status === "submitted" ? "approve" : detail.quote.status === "approved" ? "accept" : detail.quote.status === "accepted" ? "convert" : "revise")}>{detail.quote.status === "draft" ? "提交报价" : detail.quote.status === "submitted" ? "批准报价" : detail.quote.status === "approved" ? "接受报价" : detail.quote.status === "accepted" ? "转化报价" : "修订报价"}</button>}</div></div></div>; }
