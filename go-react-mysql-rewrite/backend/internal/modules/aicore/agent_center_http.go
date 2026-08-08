package aicore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) agentCenterData(w http.ResponseWriter, r *http.Request) {
	items := AgentRegistry()
	ops, err := h.store.ListAgentOperations(r.Context(), h.actor(r), "")
	reply(w, err, "获取智能体中心失败", map[string]any{"summary": map[string]any{"total_agents": len(items), "online_agents": len(items)}, "enterprise_agents": items, "recent_operations": ops})
}
func (h Handler) agentCenterGet(w http.ResponseWriter, r *http.Request) {
	if r.URL.Path == "/ai/agent-center/data/" || r.URL.Path == "/ai/agent-center/data" {
		h.agentCenterData(w, r)
		return
	}
	const prefix = "/ai/agent-center/"
	value := strings.TrimPrefix(strings.TrimSuffix(r.URL.Path, "/"), prefix)
	if strings.HasSuffix(value, "/detail") {
		r.SetPathValue("agent_id", strings.TrimSuffix(value, "/detail"))
		h.agentCenterDetail(w, r)
		return
	}
	reply(w, reqError("智能体路径无效"), "", nil)
}
func (h Handler) agentCenterDetail(w http.ResponseWriter, r *http.Request) {
	agent, ok := findAgent(r.PathValue("agent_id"))
	if !ok {
		reply(w, reqError("智能体不存在"), "", nil)
		return
	}
	ops, err := h.store.ListAgentOperations(r.Context(), h.actor(r), agent.ID)
	reply(w, err, "获取智能体详情失败", map[string]any{"agent": map[string]any{"id": agent.ID, "name": agent.Name, "description": agent.Description, "module": agent.Module, "domain": agent.Domain, "icon": agent.Icon, "status": agent.Status, "audience": agent.Audience, "highlights": agent.Highlights, "actions": agent.Actions, "recent_operations": ops}})
}
func (h Handler) agentCenterExecute(w http.ResponseWriter, r *http.Request) {
	var in AgentOperationInput
	if !decode(w, r, &in) || in.AgentID == "" || in.ActionID == "" {
		reply(w, reqError("智能体执行参数无效"), "", nil)
		return
	}
	if _, ok := findAgent(in.AgentID); !ok {
		reply(w, reqError("智能体不存在"), "", nil)
		return
	}
	v, err := h.store.CreateAgentOperation(r.Context(), h.actor(r), in)
	status := "executed"
	if err != nil {
		status = "failed"
	}
	if status == "failed" {
		w.WriteHeader(http.StatusBadRequest)
	}
	reply(w, err, "智能体执行失败", map[string]any{"success": err == nil, "result_type": "operation", "operation": v})
}
func (h Handler) agentCenterRollback(w http.ResponseWriter, r *http.Request) {
	var body struct {
		OperationID json.Number `json:"operation_id"`
	}
	if !decode(w, r, &body) {
		reply(w, reqError("回滚参数无效"), "", nil)
		return
	}
	id, err := strconv.ParseInt(body.OperationID.String(), 10, 64)
	if err != nil || id < 1 {
		reply(w, reqError("缺少 operation_id"), "", nil)
		return
	}
	v, err := h.store.RollbackAgentOperation(r.Context(), h.actor(r), id)
	if err != nil {
		w.WriteHeader(http.StatusBadRequest)
	}
	reply(w, err, "智能体回滚失败", map[string]any{"success": err == nil, "operation": v})
}
