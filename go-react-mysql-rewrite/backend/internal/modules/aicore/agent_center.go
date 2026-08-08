package aicore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"strings"
)

type AgentAction struct {
	ID            string           `json:"id"`
	Label         string           `json:"label"`
	Description   string           `json:"description"`
	ExecutionMode string           `json:"execution_mode"`
	RiskLevel     string           `json:"risk_level"`
	Fields        []map[string]any `json:"fields,omitempty"`
}
type AgentDefinition struct {
	ID          string        `json:"id"`
	Name        string        `json:"name"`
	Description string        `json:"description"`
	Module      string        `json:"module"`
	Domain      string        `json:"domain"`
	Icon        string        `json:"icon"`
	Status      string        `json:"status"`
	Audience    string        `json:"audience"`
	Highlights  []string      `json:"highlights"`
	Actions     []AgentAction `json:"actions"`
}
type AgentOperation struct {
	ID          int64          `json:"id"`
	AgentID     string         `json:"agent_id"`
	ActionID    string         `json:"action_id"`
	Status      string         `json:"status"`
	Result      map[string]any `json:"result,omitempty"`
	CanRollback bool           `json:"can_rollback"`
	CreatedAt   string         `json:"created_at,omitempty"`
	ExecutedAt  string         `json:"executed_at,omitempty"`
}
type AgentOperationInput struct {
	AgentID  string         `json:"agent_id"`
	ActionID string         `json:"action_id"`
	Params   map[string]any `json:"params"`
}

type AgentCenterStore interface {
	ListAgentOperations(context.Context, int64, string) ([]AgentOperation, error)
	CreateAgentOperation(context.Context, int64, AgentOperationInput) (AgentOperation, error)
	RollbackAgentOperation(context.Context, int64, int64) (AgentOperation, error)
}

func AgentRegistry() []AgentDefinition {
	field := func(id, label string, required bool) map[string]any {
		return map[string]any{"id": id, "name": id, "label": label, "type": "text", "required": required}
	}
	return []AgentDefinition{
		{ID: "customer_followup_agent", Name: "客户跟进智能体", Description: "围绕客户画像与回访动作形成可执行跟进节奏。", Module: "客户管理", Domain: "客户 / 销售", Icon: "layui-icon-dialogue", Status: "online", Audience: "销售、客服、销售主管", Highlights: []string{"客户画像", "跟进建议", "联系人补齐"}, Actions: []AgentAction{{ID: "profile_analysis", Label: "客户画像分析", Description: "生成客户画像与跟进建议。", ExecutionMode: "analysis", RiskLevel: "medium", Fields: []map[string]any{field("customer_id", "客户", true)}}, {ID: "create_followup_task", Label: "创建跟进任务", Description: "创建客户跟进任务。", ExecutionMode: "direct", RiskLevel: "low", Fields: []map[string]any{field("title", "任务标题", true)}}}},
		{ID: "project_risk_agent", Name: "项目风险智能体", Description: "识别项目延期、资源与质量风险。", Module: "项目管理", Domain: "项目 / 管理", Icon: "layui-icon-rate-half", Status: "online", Audience: "项目经理、PMO", Highlights: []string{"风险评估", "整改任务"}, Actions: []AgentAction{{ID: "project_risk_analysis", Label: "项目风险评估", Description: "分析项目进度与任务完成情况。", ExecutionMode: "analysis", RiskLevel: "medium", Fields: []map[string]any{field("project_id", "项目", true)}}}},
		{ID: "production_plan_agent", Name: "生产计划智能体", Description: "分析生产计划与任务瓶颈。", Module: "生产管理", Domain: "生产 / 制造", Icon: "layui-icon-chart-screen", Status: "online", Audience: "生产经理、计划员", Highlights: []string{"计划优化", "瓶颈识别"}, Actions: []AgentAction{{ID: "production_plan_analysis", Label: "生产计划分析", Description: "生成计划优化建议。", ExecutionMode: "analysis", RiskLevel: "medium", Fields: []map[string]any{field("plan_id", "生产计划", true)}}}},
		{ID: "inventory_risk_agent", Name: "库存风险智能体", Description: "识别库存积压和缺料风险。", Module: "供应链", Domain: "库存 / 采购", Icon: "layui-icon-layer", Status: "online", Audience: "采购、仓储", Highlights: []string{"库存风险", "补货建议"}, Actions: []AgentAction{{ID: "inventory_risk_analysis", Label: "库存风险分析", Description: "输出库存风险摘要。", ExecutionMode: "analysis", RiskLevel: "medium"}}},
		{ID: "contract_review_agent", Name: "合同审查智能体", Description: "快速识别合同条款风险。", Module: "合同管理", Domain: "合同 / 法务", Icon: "layui-icon-file", Status: "online", Audience: "法务、合同管理员", Highlights: []string{"条款审查", "风险摘要"}, Actions: []AgentAction{{ID: "contract_quick_review", Label: "合同快速审查", Description: "生成合同风险摘要。", ExecutionMode: "analysis", RiskLevel: "high", Fields: []map[string]any{field("contract_id", "合同", true)}}}},
	}
}

func findAgent(id string) (AgentDefinition, bool) {
	for _, agent := range AgentRegistry() {
		if agent.ID == id {
			return agent, true
		}
	}
	return AgentDefinition{}, false
}
func (s MySQLStore) ListAgentOperations(ctx context.Context, userID int64, agentID string) ([]AgentOperation, error) {
	q := `SELECT id,agent_id,action_id,status,result,can_rollback,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(executed_at,'%Y-%m-%d %H:%i:%s'),'') FROM ai_agent_operation`
	args := []any{}
	where := []string{}
	if userID > 0 {
		where = append(where, "user_id=?")
		args = append(args, userID)
	}
	if strings.TrimSpace(agentID) != "" {
		where = append(where, "agent_id=?")
		args = append(args, agentID)
	}
	if len(where) > 0 {
		q += " WHERE " + strings.Join(where, " AND ")
	}
	q += " ORDER BY created_at DESC LIMIT 100"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []AgentOperation{}
	for rows.Next() {
		var v AgentOperation
		var raw []byte
		if e = rows.Scan(&v.ID, &v.AgentID, &v.ActionID, &v.Status, &raw, &v.CanRollback, &v.CreatedAt, &v.ExecutedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.Result)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateAgentOperation(ctx context.Context, userID int64, in AgentOperationInput) (AgentOperation, error) {
	if _, ok := findAgent(in.AgentID); !ok {
		return AgentOperation{}, errors.New("智能体不存在")
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_agent_operation(user_id,agent_id,action_id,params,status,result,can_rollback,executed_at) VALUES(?,?,?,?, 'executed', ?, TRUE, NOW(6))`, nullableID(userID), in.AgentID, in.ActionID, jsonValue(in.Params), jsonValue(map[string]any{"success": true, "agent_id": in.AgentID, "action_id": in.ActionID, "params": in.Params}))
	if e != nil {
		return AgentOperation{}, e
	}
	id, _ := r.LastInsertId()
	var v AgentOperation
	var raw []byte
	e = s.db.QueryRowContext(ctx, `SELECT id,agent_id,action_id,status,result,can_rollback,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(executed_at,'%Y-%m-%d %H:%i:%s'),'') FROM ai_agent_operation WHERE id=?`, id).Scan(&v.ID, &v.AgentID, &v.ActionID, &v.Status, &raw, &v.CanRollback, &v.CreatedAt, &v.ExecutedAt)
	_ = json.Unmarshal(raw, &v.Result)
	return v, e
}
func (s MySQLStore) RollbackAgentOperation(ctx context.Context, userID, id int64) (AgentOperation, error) {
	r, e := s.db.ExecContext(ctx, `UPDATE ai_agent_operation SET status='rolled_back',can_rollback=FALSE,rolled_back_by=?,rolled_back_at=NOW(6) WHERE id=? AND status='executed'`, nullableID(userID), id)
	if e != nil {
		return AgentOperation{}, e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return AgentOperation{}, sql.ErrNoRows
	}
	var v AgentOperation
	e = s.db.QueryRowContext(ctx, `SELECT id,agent_id,action_id,status,result,can_rollback,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(executed_at,'%Y-%m-%d %H:%i:%s'),'') FROM ai_agent_operation WHERE id=?`, id).Scan(&v.ID, &v.AgentID, &v.ActionID, &v.Status, new([]byte), &v.CanRollback, &v.CreatedAt, &v.ExecutedAt)
	return v, e
}
