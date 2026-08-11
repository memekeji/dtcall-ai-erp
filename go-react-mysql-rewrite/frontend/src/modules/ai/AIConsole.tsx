import { useEffect, useState } from "react";
import { Bot, BookOpen, Brain, CheckCircle2, FileSearch, KeyRound, ListChecks, MessageSquare, Play, Plus, RefreshCw, RotateCcw, ScrollText, ShieldCheck, Workflow } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Model = { id: number; name: string; api_base: string; model_names: string[]; embedding_model: string; is_default: boolean; is_active: boolean };
type Flow = { id: string; name: string; description: string; status: string; is_public: boolean; nodes?: Node[] };
type Node = { id: string; name: string; node_type: string };
type Execution = { id: string; status: string };
type WorkflowInteraction = { id: string; type: string; title: string; description?: string; status: string; priority?: string; result?: Record<string, unknown> };
type WorkflowCheckpoint = { id: string; type: string; name: string; description?: string; created_at?: string };
type KnowledgeBase = { id: number; name: string; description: string; status: string; visibility: string; item_count: number };
type KnowledgeSearchResult = { item: { id: number; title: string; content: string }; score: number; highlights: string[] };
type Chat = { id: number; session_id: string; title: string; updated_at: string };
type Operation = { id: number; intent: string; action: string; payload: Record<string, unknown>; status: string };
type IntentRule = { id: number; intent_type: string; keywords: string[]; confidence_threshold: number; is_active: boolean };
type EmotionRule = { id: number; emotion_type: string; keywords: string[]; description: string; is_active: boolean };
type ComplianceRule = { id: number; rule_type: string; content: string; severity: number; action: string; is_active: boolean };
type SalesStrategy = { id: number; name: string; strategy_type: string; description: string; config: Record<string, unknown>; is_active: boolean };
type ActionTrigger = { id: number; name: string; action_type: string; conditions: Record<string, unknown>; config: Record<string, unknown>; is_active: boolean };
type AgentAction = { id: string; label: string; description: string; risk_level: string };
type Agent = { id: string; name: string; module: string; description: string; status: string; actions: AgentAction[] };
type AgentCenter = { enterprise_agents: Agent[] };
type APIKey = { key_id: string; workflow_ids: string[]; permissions: string[]; rate_limit: number; created_at: string; expires_at?: string; is_active: boolean };
type AuditLog = { id: number; operation_type: string; resource_type: string; resource_id: string; created_at: string };
type Task = { id: string; workflow_name?: string; status: string; created_at?: string };
type SecurityResult = { is_safe: boolean; violations: { rule_id: number; rule_type: string; action: string; content: string }[]; warnings: { rule_id: number; rule_type: string; action: string; content: string }[] };
type Tab = "models" | "workflows" | "knowledge" | "chats" | "operations" | "intents" | "emotions" | "compliance" | "strategies" | "triggers" | "agents" | "apiKeys" | "security" | "audit" | "tasks";
type CreatableTab = Exclude<Tab, "operations" | "agents" | "apiKeys" | "security" | "audit" | "tasks">;

const titles: Record<Tab, string> = { models: "模型配置", workflows: "工作流", knowledge: "知识库", chats: "AI会话", operations: "操作确认", intents: "意图规则", emotions: "情绪规则", compliance: "合规规则", strategies: "销售策略", triggers: "行动触发", agents: "智能体中心", apiKeys: "API密钥", security: "内容安全", audit: "审计日志", tasks: "任务中心" };

export function AIConsole() {
  const [tab, setTab] = useState<Tab>("models");
  const [models, setModels] = useState<Model[]>([]);
  const [flows, setFlows] = useState<Flow[]>([]);
  const [bases, setBases] = useState<KnowledgeBase[]>([]);
  const [chats, setChats] = useState<Chat[]>([]);
  const [operations, setOperations] = useState<Operation[]>([]);
  const [intents, setIntents] = useState<IntentRule[]>([]);
  const [emotions, setEmotions] = useState<EmotionRule[]>([]);
  const [compliance, setCompliance] = useState<ComplianceRule[]>([]);
  const [strategies, setStrategies] = useState<SalesStrategy[]>([]);
  const [triggers, setTriggers] = useState<ActionTrigger[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [apiKeys, setAPIKeys] = useState<APIKey[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [createdAPIKey, setCreatedAPIKey] = useState("");
  const [error, setError] = useState("");
  const [createTab, setCreateTab] = useState<CreatableTab | null>(null);

  const load = async () => {
    try {
      if (tab === "security") return;
      const path: Record<Exclude<Tab, "security">, string> = { models: "/ai/api/model-configs/", workflows: "/ai/api/workflows/", knowledge: "/ai/api/knowledge-bases/", chats: "/ai/api/chats/", operations: "/ai/api/operations/", intents: "/ai/api/intents/", emotions: "/ai/api/emotions/", compliance: "/ai/api/compliance-rules/", strategies: "/ai/api/sales-strategies/", triggers: "/ai/api/action-triggers/", agents: "/ai/agent-center/data/", apiKeys: "/ai/api-keys/", audit: "/ai/audit-logs/", tasks: "/ai/tasks/" };
      const response = await api<LegacyResponse<Model[] | Flow[] | KnowledgeBase[] | Chat[] | Operation[] | IntentRule[] | EmotionRule[] | ComplianceRule[] | SalesStrategy[] | ActionTrigger[] | AgentCenter | { api_keys: APIKey[] } | { logs: AuditLog[] } | { data: Task[] }>>(path[tab]);
      if (response.code) throw new Error(response.msg);
      if (tab === "models") setModels(response.data as Model[]);
      if (tab === "workflows") setFlows(response.data as Flow[]);
      if (tab === "knowledge") setBases(response.data as KnowledgeBase[]);
      if (tab === "chats") setChats(response.data as Chat[]);
      if (tab === "operations") setOperations(response.data as Operation[]);
      if (tab === "intents") setIntents(response.data as IntentRule[]);
      if (tab === "emotions") setEmotions(response.data as EmotionRule[]);
      if (tab === "compliance") setCompliance(response.data as ComplianceRule[]);
      if (tab === "strategies") setStrategies(response.data as SalesStrategy[]);
      if (tab === "triggers") setTriggers(response.data as ActionTrigger[]);
      if (tab === "agents") setAgents((response.data as AgentCenter).enterprise_agents ?? []);
      if (tab === "apiKeys") setAPIKeys((response.data as { api_keys: APIKey[] }).api_keys ?? []);
      if (tab === "audit") setAuditLogs((response.data as { logs: AuditLog[] }).logs ?? []);
      if (tab === "tasks") setTasks((response.data as { data: Task[] }).data ?? []);
      setError("");
    } catch { setError("AI 工作台加载失败"); }
  };
  useEffect(() => { void load(); }, [tab]);

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">AI 中心</p><h1 className="page-title">智能工作台</h1></div><div className="command-cluster"><button className="secondary-command" type="button" aria-label="刷新" onClick={() => void load()}><RefreshCw size={16} /></button>{tab === "apiKeys" ? <button className="primary-command" type="button" onClick={() => void createAPIKey()}><Plus size={16} />创建API密钥</button> : null}{tab !== "operations" && tab !== "agents" && tab !== "apiKeys" && tab !== "security" && tab !== "audit" && tab !== "tasks" ? <button className="primary-command" type="button" onClick={() => setCreateTab(tab)}><Plus size={16} />新建{titles[tab]}</button> : null}</div></div>
    {error ? <div className="error-state" role="alert">{error}</div> : null}
    {createdAPIKey ? <div className="success-state" role="status">{createdAPIKey}</div> : null}
    <nav className="tab-strip" aria-label="AI功能">{(["models", "workflows", "knowledge", "chats", "operations", "tasks", "intents", "emotions", "compliance", "security", "apiKeys", "audit", "strategies", "triggers", "agents"] as Tab[]).map((value) => <button key={value} type="button" className={tab === value ? "active" : ""} onClick={() => setTab(value)}>{tabIcon(value)}{titles[value]}</button>)}</nav>
    {tab === "models" ? <Models rows={models} /> : null}
    {tab === "workflows" ? <Workflows rows={flows} /> : null}
    {tab === "knowledge" ? <Knowledge rows={bases} /> : null}
    {tab === "chats" ? <Chats rows={chats} /> : null}
    {tab === "operations" ? <Operations rows={operations} refresh={load} /> : null}
    {tab === "intents" ? <Intents rows={intents} /> : null}
    {tab === "emotions" ? <Emotions rows={emotions} /> : null}
    {tab === "compliance" ? <Compliance rows={compliance} /> : null}
    {tab === "strategies" ? <Strategies rows={strategies} /> : null}
    {tab === "triggers" ? <Triggers rows={triggers} /> : null}
    {tab === "agents" ? <Agents rows={agents} error={setError} /> : null}
    {tab === "apiKeys" ? <APIKeys rows={apiKeys} refresh={load} error={setError} /> : null}
    {tab === "security" ? <ContentSecurity error={setError} /> : null}
    {tab === "audit" ? <AuditLogs rows={auditLogs} /> : null}
    {tab === "tasks" ? <Tasks rows={tasks} /> : null}
    {createTab ? <Create tab={createTab} close={() => setCreateTab(null)} saved={load} error={setError} /> : null}
  </div>;

  async function createAPIKey() {
    try {
      const response = await api<LegacyResponse<{ key_id?: string; key_value?: string }>>("/ai/api-keys/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ workflow_ids: [], permissions: ["execute"], rate_limit: 100 }) });
      if (response.code) throw new Error(response.msg);
      setCreatedAPIKey(response.data.key_value || response.data.key_id || "");
      await load();
    } catch { setError("创建API密钥失败"); }
  }
}

function Models({ rows }: { rows: Model[] }) { return <Table columns={["名称", "接口地址", "模型", "嵌入模型", "状态"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.name}</strong>{row.is_default ? <span className="status-tag">默认</span> : null}</td><td>{row.api_base}</td><td>{row.model_names.join(", ") || "-"}</td><td>{row.embedding_model || "-"}</td><td>{row.is_active ? "启用" : "停用"}</td></tr>)}<Empty cols={5} show={!rows.length} label="模型配置" /></Table>; }
function Workflows({ rows }: { rows: Flow[] }) {
  const [selected, setSelected] = useState<Flow | null>(null);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [interactions, setInteractions] = useState<WorkflowInteraction[]>([]);
  const [pendingInteractions, setPendingInteractions] = useState<WorkflowInteraction[]>([]);
  const [checkpoints, setCheckpoints] = useState<WorkflowCheckpoint[]>([]);
  const [activityError, setActivityError] = useState("");
  const [notification, setNotification] = useState("");
  const executionID = executions[0]?.id;
  const listData = <T,>(data: T[] | { items?: T[] } | undefined): T[] => Array.isArray(data) ? data : data?.items ?? [];
  const loadActivity = async (id: string) => {
    try {
      const [all, pending, points] = await Promise.all([
        api<LegacyResponse<WorkflowInteraction[] | { items?: WorkflowInteraction[] }>>(`/ai/workflow/interaction/list/?execution_id=${id}`),
        api<LegacyResponse<WorkflowInteraction[] | { items?: WorkflowInteraction[] }>>(`/ai/workflow/interaction/pending/?execution_id=${id}`),
        api<LegacyResponse<WorkflowCheckpoint[]>>(`/ai/workflow/execution/${id}/checkpoint/`),
      ]);
      if (all.code || pending.code || points.code) throw new Error(all.msg || pending.msg || points.msg || "工作流活动加载失败");
      setInteractions(listData(all.data)); setPendingInteractions(listData(pending.data)); setCheckpoints(points.data ?? []); setActivityError("");
    } catch (cause) { setActivityError(cause instanceof Error ? cause.message : "工作流活动加载失败"); }
  };
  const view = async (row: Flow) => {
    setSelected(row); setActivityError("");
    const [detail, history] = await Promise.all([api<LegacyResponse<Flow>>(`/ai/api/workflows/${row.id}/`), api<LegacyResponse<Execution[]>>(`/ai/api/workflows/${row.id}/executions/`)]);
    if (!detail.code) setSelected(detail.data);
    if (!history.code) { setExecutions(history.data ?? []); if (history.data?.[0]?.id) await loadActivity(history.data[0].id); }
  };
  const run = async () => { if (!selected) return; await api(`/ai/api/workflows/${selected.id}/executions/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); await view(selected); };
  const complete = async (item: WorkflowInteraction) => { if (!executionID) return; await api(`/ai/workflow/interaction/${item.id}/complete/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ input_data: {}, result: {}, comment: "" }) }); await loadActivity(executionID); };
  const restore = async (point: WorkflowCheckpoint) => { await api(`/ai/workflow/checkpoint/${point.id}/restore/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); setNotification(`已恢复检查点：${point.name}`); };
  useEffect(() => {
    if (!selected || !executionID || typeof EventSource === "undefined") return;
    const source = new EventSource("/ai/workflow/interaction/notifications/");
    source.onmessage = (event) => { try { const payload = JSON.parse(event.data) as { type?: string; count?: number }; if (payload.type === "new_interaction") setNotification(`待处理交互 ${payload.count ?? 0} 条`); } catch { /* ignore malformed SSE events */ } };
    return () => source.close();
  }, [selected, executionID]);
  return <section className="section-block"><Table columns={["名称", "描述", "状态", "操作"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.description || "-"}</td><td>{statusLabel(row.status)}</td><td><button className="text-command" type="button" onClick={() => void view(row)}><Workflow size={15} />设计</button></td></tr>)}<Empty cols={4} show={!rows.length} label="工作流" /></Table>{selected ? <div className="detail-panel"><header><h2>{selected.name}</h2><button className="primary-command" type="button" onClick={() => void run()}><Play size={15} />创建执行</button></header><p>节点 {selected.nodes?.length ?? 0} 个，执行记录 {executions.length} 条</p><ul className="plain-list">{selected.nodes?.map((node) => <li key={node.id}>{node.name} <span>{node.node_type}</span></li>)}</ul><section className="section-block"><header><h3>交互与检查点</h3>{notification ? <span role="status">{notification}</span> : null}</header>{activityError ? <div className="error-state" role="alert">{activityError}</div> : null}<div className="split-data-grid"><div><h4>工作流交互</h4><ul className="plain-list">{interactions.length ? interactions.map((item) => <li key={item.id}><strong>{item.title}</strong><span>{statusLabel(item.status)} · {item.priority || "normal"}</span>{item.status === "pending" ? <button className="text-command" type="button" aria-label={`完成 ${item.title}`} onClick={() => void complete(item)}><CheckCircle2 size={15} />完成</button> : null}</li>) : <li>暂无交互</li>}</ul><small>待处理 {pendingInteractions.length} 条</small></div><div><h4>执行检查点</h4><ul className="plain-list">{checkpoints.length ? checkpoints.map((point) => <li key={point.id}><strong>{point.name}</strong><span>{point.type} · {point.created_at || "-"}</span><button className="text-command" type="button" aria-label={`恢复 ${point.name}`} onClick={() => void restore(point)}><RotateCcw size={15} />恢复</button></li>) : <li>暂无检查点</li>}</ul></div></div></section></div> : null}</section>;
}
function Knowledge({ rows }: { rows: KnowledgeBase[] }) { const [query,setQuery]=useState("");const [results,setResults]=useState<KnowledgeSearchResult[]>([]);const [error,setError]=useState("");const search=async()=>{try{const response=await api<LegacyResponse<KnowledgeSearchResult[]>>("/ai/knowledge/search/",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({query})});if(response.code)throw new Error();setResults(response.data);setError("")}catch{setError("知识检索失败")}};return <><section className="section-block"><div className="command-cluster"><input aria-label="知识检索" value={query} onChange={(event)=>setQuery(event.target.value)} placeholder="检索已发布知识"/><button type="button" className="secondary-command" onClick={()=>void search()}><FileSearch size={16}/>检索</button></div>{error?<div className="error-state" role="alert">{error}</div>:null}{results.length?<ul className="plain-list">{results.map((result)=><li key={result.item.id}><strong>{result.item.title}</strong><span>{result.highlights[0]||result.item.content}</span></li>)}</ul>:null}</section><Table columns={["名称", "描述", "条目", "可见范围", "状态"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.description || "-"}</td><td>{row.item_count}</td><td>{row.visibility}</td><td>{statusLabel(row.status)}</td></tr>)}<Empty cols={5} show={!rows.length} label="知识库" /></Table></>; }
function Chats({ rows }: { rows: Chat[] }) { return <Table columns={["标题", "会话标识", "更新时间"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.title || "未命名会话"}</strong></td><td>{row.session_id}</td><td>{row.updated_at || "-"}</td></tr>)}<Empty cols={3} show={!rows.length} label="会话" /></Table>; }
function Operations({ rows, refresh }: { rows: Operation[]; refresh: () => Promise<void> }) { const action = async (id: number, value: "confirm" | "cancel") => { await api(`/ai/api/operations/${id}/action/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action: value }) }); await refresh(); }; return <Table columns={["意图", "操作", "参数", "状态", "处理"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.intent}</strong></td><td>{row.action}</td><td className="truncate-cell">{JSON.stringify(row.payload)}</td><td>{statusLabel(row.status)}</td><td>{row.status === "pending" ? <span className="command-cluster"><button type="button" className="text-command" onClick={() => void action(row.id, "confirm")}>确认</button><button type="button" className="text-command" onClick={() => void action(row.id, "cancel")}>取消</button></span> : "-"}</td></tr>)}<Empty cols={5} show={!rows.length} label="待确认操作" /></Table>; }
function APIKeys({ rows, refresh, error }: { rows: APIKey[]; refresh: () => Promise<void>; error: (value: string) => void }) { const revoke = async (keyID: string) => { try { const response = await api<LegacyResponse<unknown>>(`/ai/api-keys/${keyID}/revoke/`, { method: "POST" }); if (response.code) throw new Error(response.msg); await refresh(); } catch { error("撤销API密钥失败"); } }; return <Table columns={["密钥标识", "授权工作流", "权限", "频率", "状态", "处理"]}>{rows.map((row) => <tr key={row.key_id}><td><strong>{row.key_id}</strong></td><td>{row.workflow_ids.join("、") || "全部"}</td><td>{row.permissions.join("、") || "-"}</td><td>{row.rate_limit}/分钟</td><td>{row.is_active ? "有效" : "已撤销"}</td><td>{row.is_active ? <button className="text-command" type="button" aria-label={`撤销 ${row.key_id}`} onClick={() => void revoke(row.key_id)}>撤销</button> : "-"}</td></tr>)}<Empty cols={6} show={!rows.length} label="API密钥" /></Table>; }
function ContentSecurity({ error }: { error: (value: string) => void }) { const [content, setContent] = useState(""); const [result, setResult] = useState<SecurityResult | null>(null); const check = async () => { try { const response = await api<LegacyResponse<{ check_result: SecurityResult }>>("/ai/content-security/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content }) }); if (response.code) throw new Error(response.msg); setResult(response.data.check_result); } catch { error("内容安全检查失败"); } }; return <section className="section-block"><div className="command-cluster"><input aria-label="待检测内容" value={content} onChange={(event) => setContent(event.target.value)} placeholder="输入需要安全检查的内容"/><button className="primary-command" type="button" onClick={() => void check()}><ShieldCheck size={16}/>检测</button></div>{result ? <div className={result.is_safe ? "success-state" : "error-state"} role="status">{result.is_safe ? "内容安全" : `发现 ${result.violations.length} 条阻断违规`}{result.violations.map((item) => <p key={item.rule_id}>{item.rule_type}: {item.content}</p>)}</div> : null}</section>; }
function AuditLogs({ rows }: { rows: AuditLog[] }) { return <Table columns={["操作", "资源类型", "资源标识", "时间"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.operation_type}</strong></td><td>{row.resource_type}</td><td>{row.resource_id}</td><td>{row.created_at}</td></tr>)}<Empty cols={4} show={!rows.length} label="审计日志" /></Table>; }
function Tasks({ rows }: { rows: Task[] }) { return <Table columns={["执行标识", "工作流", "状态", "创建时间"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.id}</strong></td><td>{row.workflow_name || "-"}</td><td>{statusLabel(row.status)}</td><td>{row.created_at || "-"}</td></tr>)}<Empty cols={4} show={!rows.length} label="工作流任务" /></Table>; }
function Intents({ rows }: { rows: IntentRule[] }) { return <Table columns={["意图", "关键词", "阈值", "状态"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.intent_type}</strong></td><td>{row.keywords.join("、") || "-"}</td><td>{row.confidence_threshold}</td><td>{row.is_active ? "启用" : "停用"}</td></tr>)}<Empty cols={4} show={!rows.length} label="意图规则" /></Table>; }
function Emotions({ rows }: { rows: EmotionRule[] }) { return <Table columns={["情绪", "关键词", "描述", "状态"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.emotion_type}</strong></td><td>{row.keywords.join("、") || "-"}</td><td>{row.description || "-"}</td><td>{row.is_active ? "启用" : "停用"}</td></tr>)}<Empty cols={4} show={!rows.length} label="情绪规则" /></Table>; }
function Compliance({ rows }: { rows: ComplianceRule[] }) { return <Table columns={["类型", "规则内容", "等级", "动作", "状态"]}>{rows.map((row) => <tr key={row.id}><td><strong>{row.rule_type}</strong></td><td>{row.content}</td><td>{row.severity}</td><td>{row.action}</td><td>{row.is_active ? "启用" : "停用"}</td></tr>)}<Empty cols={5} show={!rows.length} label="合规规则" /></Table>; }
function Strategies({ rows }: { rows: SalesStrategy[] }) { return <Table columns={["名称", "策略类型", "描述", "状态"]}>{rows.map((row)=><tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.strategy_type}</td><td>{row.description||"-"}</td><td>{row.is_active?"启用":"停用"}</td></tr>)}<Empty cols={4} show={!rows.length} label="销售策略"/></Table>; }
function Triggers({ rows }: { rows: ActionTrigger[] }) { return <Table columns={["名称", "动作类型", "条件", "状态"]}>{rows.map((row)=><tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.action_type}</td><td className="truncate-cell">{JSON.stringify(row.conditions)}</td><td>{row.is_active?"启用":"停用"}</td></tr>)}<Empty cols={4} show={!rows.length} label="行动触发"/></Table>; }
function Agents({ rows, error }: { rows: Agent[]; error: (value: string) => void }) { const [selected, setSelected] = useState<Agent | null>(null); const execute = async (action: AgentAction) => { if (!selected) return; try { const response = await api<LegacyResponse<unknown>>("/ai/agent-center/execute/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ agent_id: selected.id, action_id: action.id, params: {} }) }); if (response.code) throw new Error(); } catch { error("智能体执行失败"); } }; return <section className="section-block"><Table columns={["智能体", "模块", "说明", "状态", "操作"]}>{rows.map((row)=><tr key={row.id}><td><strong>{row.name}</strong></td><td>{row.module}</td><td>{row.description}</td><td>{row.status === "online" ? "在线" : row.status}</td><td><button type="button" className="text-command" onClick={() => setSelected(row)}>查看动作</button></td></tr>)}<Empty cols={5} show={!rows.length} label="智能体" /></Table>{selected ? <div className="detail-panel"><header><h2>{selected.name}</h2></header><ul className="plain-list">{selected.actions.map((action)=><li key={action.id}><strong>{action.label}</strong><span>{action.description}</span><button type="button" className="text-command" onClick={() => void execute(action)}>执行</button></li>)}</ul></div> : null}</section>; }
function Create({ tab, close, saved, error }: { tab: CreatableTab; close: () => void; saved: () => Promise<void>; error: (value: string) => void }) { const [name, setName] = useState(""); const [detail, setDetail] = useState(""); const save = async () => { try { const paths: Record<CreatableTab, string> = { models: "/ai/api/model-configs/", workflows: "/ai/api/workflows/", knowledge: "/ai/api/knowledge-bases/", chats: "/ai/api/chats/", intents: "/ai/api/intents/", emotions: "/ai/api/emotions/", compliance: "/ai/api/compliance-rules/", strategies: "/ai/api/sales-strategies/", triggers: "/ai/api/action-triggers/" }; const body = tab === "models" ? { name, api_base: detail, model_names: [], is_active: true } : tab === "workflows" ? { name, description: detail, status: "draft" } : tab === "knowledge" ? { name, description: detail, status: "draft", visibility: "private" } : tab === "chats" ? { title: name, session_id: detail } : tab === "intents" ? { intent_type: name, keywords: detail ? detail.split(/[，,]/) : [], is_active: true } : tab === "emotions" ? { emotion_type: name, keywords: detail ? detail.split(/[，,]/) : [], is_active: true } : tab === "compliance" ? { rule_type: name, content: detail, severity: 1, action: "block", is_active: true } : tab === "strategies" ? { name, strategy_type: detail, config: {}, is_active: true } : { name, action_type: detail, conditions: {}, config: {}, is_active: true }; const response = await api<LegacyResponse<unknown>>(paths[tab], { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }); if (response.code) throw new Error(); await saved(); close(); } catch { error("创建失败，请检查必填内容"); } }; return <section className="form-dialog" role="dialog" aria-modal="true" aria-label={`新建${titles[tab]}`}><header><h2>新建{titles[tab]}</h2></header><div className="form-grid"><label className="form-field"><span>{tab === "intents" ? "意图类型" : tab === "emotions" ? "情绪类型" : tab === "compliance" ? "规则类型" : tab === "strategies" ? "策略名称" : tab === "triggers" ? "触发名称" : "名称"}</span><input aria-label="名称" value={name} onChange={(event) => setName(event.target.value)} /></label><label className="form-field"><span>{tab === "models" ? "接口地址" : tab === "chats" ? "会话标识" : tab === "intents" || tab === "emotions" ? "关键词（逗号分隔）" : tab === "compliance" ? "规则内容" : tab === "strategies" ? "策略类型" : tab === "triggers" ? "动作类型" : "描述"}</span><input aria-label="详情" value={detail} onChange={(event) => setDetail(event.target.value)} /></label></div><footer><button className="secondary-command" type="button" onClick={close}>取消</button><button className="primary-command" type="button" onClick={() => void save()}><Plus size={16} />创建</button></footer></section>; }
function Table({ columns, children }: { columns: string[]; children: React.ReactNode }) { return <section className="section-block"><div className="data-frame"><table><thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>{children}</tbody></table></div></section>; }
function Empty({ cols, show, label }: { cols: number; show: boolean; label: string }) { return show ? <tr><td colSpan={cols} className="empty-cell">暂无{label}</td></tr> : null; }
function statusLabel(value: string) { return ({ draft: "草稿", published: "已发布", pending: "待确认", running: "运行中", completed: "已完成", confirmed: "已确认", cancelled: "已取消" } as Record<string, string>)[value] ?? value; }
function tabIcon(value: Tab) { return value === "models" ? <Bot size={15} /> : value === "agents" ? <Bot size={15} /> : value === "workflows" ? <Workflow size={15} /> : value === "knowledge" ? <BookOpen size={15} /> : value === "operations" ? <Play size={15} /> : value === "tasks" ? <ListChecks size={15} /> : value === "apiKeys" ? <KeyRound size={15} /> : value === "audit" ? <ScrollText size={15} /> : value === "security" || value === "compliance" ? <ShieldCheck size={15} /> : value === "intents" || value === "emotions" ? <Brain size={15} /> : value === "strategies" || value === "triggers" ? <Workflow size={15} /> : <MessageSquare size={15} />; }
