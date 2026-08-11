package aicore

import (
	"context"
	"crypto/rand"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	stderrors "errors"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func jsonValue(v any) []byte {
	b, _ := json.Marshal(v)
	if len(b) == 0 {
		return []byte("{}")
	}
	return b
}
func nullableID(id int64) any {
	if id > 0 {
		return id
	}
	return nil
}
func nullableString(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}
func uuid() string {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	b[6] = (b[6] & 0x0f) | 0x40
	b[8] = (b[8] & 0x3f) | 0x80
	s := hex.EncodeToString(b)
	return s[:8] + "-" + s[8:12] + "-" + s[12:16] + "-" + s[16:20] + "-" + s[20:]
}

func (s MySQLStore) ListModelConfigs(ctx context.Context) ([]ModelConfig, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,name,api_base,model_names,embedding_model,is_default,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_model_config ORDER BY is_default DESC,updated_at DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []ModelConfig{}
	for rows.Next() {
		var v ModelConfig
		var names []byte
		if e = rows.Scan(&v.ID, &v.Name, &v.APIBase, &names, &v.EmbeddingModel, &v.IsDefault, &v.IsActive, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(names, &v.ModelNames)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) getModelConfig(ctx context.Context, id int64) (ModelConfig, error) {
	var v ModelConfig
	var names []byte
	e := s.db.QueryRowContext(ctx, `SELECT id,name,api_base,api_key,model_names,embedding_model,is_default,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_model_config WHERE id=?`, id).Scan(&v.ID, &v.Name, &v.APIBase, &v.APIKey, &names, &v.EmbeddingModel, &v.IsDefault, &v.IsActive, &v.CreatedAt, &v.UpdatedAt)
	_ = json.Unmarshal(names, &v.ModelNames)
	return v, e
}
func (s MySQLStore) CreateModelConfig(ctx context.Context, in ModelConfigInput) (ModelConfig, error) {
	if e := ValidModelConfig(in); e != nil {
		return ModelConfig{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return ModelConfig{}, e
	}
	defer tx.Rollback()
	if in.IsDefault {
		if _, e = tx.ExecContext(ctx, "UPDATE ai_model_config SET is_default=0"); e != nil {
			return ModelConfig{}, e
		}
	}
	r, e := tx.ExecContext(ctx, `INSERT INTO ai_model_config(name,api_base,api_key,model_names,embedding_model,is_default,is_active) VALUES(?,?,?,?,?,?,?)`, in.Name, strings.TrimRight(in.APIBase, "/"), in.APIKey, jsonValue(in.ModelNames), in.EmbeddingModel, in.IsDefault, active)
	if e != nil {
		return ModelConfig{}, e
	}
	id, e := r.LastInsertId()
	if e != nil {
		return ModelConfig{}, e
	}
	if e = tx.Commit(); e != nil {
		return ModelConfig{}, e
	}
	return s.getModelConfig(ctx, id)
}
func (s MySQLStore) UpdateModelConfig(ctx context.Context, id int64, in ModelConfigInput) (ModelConfig, error) {
	if e := ValidModelConfig(in); e != nil {
		return ModelConfig{}, e
	}
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return ModelConfig{}, e
	}
	defer tx.Rollback()
	if in.IsDefault {
		if _, e = tx.ExecContext(ctx, "UPDATE ai_model_config SET is_default=0 WHERE id<>?", id); e != nil {
			return ModelConfig{}, e
		}
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	q := `UPDATE ai_model_config SET name=?,api_base=?,model_names=?,embedding_model=?,is_default=?,is_active=?`
	args := []any{in.Name, strings.TrimRight(in.APIBase, "/"), jsonValue(in.ModelNames), in.EmbeddingModel, in.IsDefault, active}
	if in.APIKey != "" {
		q += ",api_key=?"
		args = append(args, in.APIKey)
	}
	q += ` WHERE id=?`
	args = append(args, id)
	r, e := tx.ExecContext(ctx, q, args...)
	if e != nil {
		return ModelConfig{}, e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return ModelConfig{}, stderrors.New("模型配置不存在")
	}
	if e = tx.Commit(); e != nil {
		return ModelConfig{}, e
	}
	return s.getModelConfig(ctx, id)
}
func (s MySQLStore) DeleteModelConfig(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM ai_model_config WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return stderrors.New("模型配置不存在")
	}
	return nil
}

func (s MySQLStore) ListWorkflows(ctx context.Context) ([]Workflow, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,name,COALESCE(description,''),status,is_public,COALESCE(owner_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_workflow ORDER BY updated_at DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Workflow{}
	for rows.Next() {
		var v Workflow
		if e = rows.Scan(&v.ID, &v.Name, &v.Description, &v.Status, &v.IsPublic, &v.OwnerID, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) GetWorkflow(ctx context.Context, id string) (Workflow, error) {
	var v Workflow
	e := s.db.QueryRowContext(ctx, `SELECT id,name,COALESCE(description,''),status,is_public,COALESCE(owner_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_workflow WHERE id=?`, id).Scan(&v.ID, &v.Name, &v.Description, &v.Status, &v.IsPublic, &v.OwnerID, &v.CreatedAt, &v.UpdatedAt)
	if e != nil {
		return v, e
	}
	v.Nodes, e = s.nodes(ctx, id)
	if e != nil {
		return v, e
	}
	v.Connections, e = s.connections(ctx, id)
	return v, e
}
func (s MySQLStore) CreateWorkflow(ctx context.Context, in WorkflowInput, actor int64) (Workflow, error) {
	if e := ValidWorkflow(in); e != nil {
		return Workflow{}, e
	}
	if in.Status == "" {
		in.Status = WorkflowDraft
	}
	id := uuid()
	_, e := s.db.ExecContext(ctx, `INSERT INTO ai_workflow(id,name,description,status,is_public,owner_id,created_by_id) VALUES(?,?,?,?,?,?,?)`, id, in.Name, in.Description, in.Status, in.IsPublic, nullableID(actor), nullableID(actor))
	if e != nil {
		return Workflow{}, e
	}
	return s.GetWorkflow(ctx, id)
}
func (s MySQLStore) UpdateWorkflow(ctx context.Context, id string, in WorkflowInput) (Workflow, error) {
	if e := ValidWorkflow(in); e != nil {
		return Workflow{}, e
	}
	if in.Status == "" {
		in.Status = WorkflowDraft
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_workflow SET name=?,description=?,status=?,is_public=? WHERE id=?`, in.Name, in.Description, in.Status, in.IsPublic, id)
	if e != nil {
		return Workflow{}, e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return Workflow{}, stderrors.New("工作流不存在")
	}
	return s.GetWorkflow(ctx, id)
}

func (s MySQLStore) ListWorkflowPermissions(ctx context.Context, workflowID string) ([]WorkflowPermission, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT p.id,p.workflow_id,p.user_id,COALESCE(a.name,a.username,''),p.role,COALESCE(p.granted_by,0),DATE_FORMAT(p.created_at,'%Y-%m-%d %H:%i:%s'),p.is_active FROM ai_workflow_permission p LEFT JOIN mimu_admin a ON a.id=p.user_id WHERE p.workflow_id=? AND p.is_active=1 ORDER BY p.created_at,p.id`, workflowID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]WorkflowPermission, 0)
	for rows.Next() {
		var item WorkflowPermission
		if err := rows.Scan(&item.ID, &item.WorkflowID, &item.UserID, &item.UserName, &item.Role, &item.GrantedBy, &item.CreatedAt, &item.IsActive); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) UpsertWorkflowPermission(ctx context.Context, workflowID string, userID int64, role string, grantedBy int64) (WorkflowPermission, error) {
	_, err := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_permission(workflow_id,user_id,role,granted_by,is_active) VALUES(?,?,?,?,1) ON DUPLICATE KEY UPDATE role=VALUES(role),granted_by=VALUES(granted_by),is_active=1,updated_at=CURRENT_TIMESTAMP(6)`, workflowID, userID, role, nullableID(grantedBy))
	if err != nil {
		return WorkflowPermission{}, err
	}
	var item WorkflowPermission
	err = s.db.QueryRowContext(ctx, `SELECT p.id,p.workflow_id,p.user_id,COALESCE(a.name,a.username,''),p.role,COALESCE(p.granted_by,0),DATE_FORMAT(p.created_at,'%Y-%m-%d %H:%i:%s'),p.is_active FROM ai_workflow_permission p LEFT JOIN mimu_admin a ON a.id=p.user_id WHERE p.workflow_id=? AND p.user_id=?`, workflowID, userID).Scan(&item.ID, &item.WorkflowID, &item.UserID, &item.UserName, &item.Role, &item.GrantedBy, &item.CreatedAt, &item.IsActive)
	return item, err
}

func (s MySQLStore) DeleteWorkflowPermission(ctx context.Context, workflowID string, userID int64) error {
	result, err := s.db.ExecContext(ctx, `UPDATE ai_workflow_permission SET is_active=0,updated_at=CURRENT_TIMESTAMP(6) WHERE workflow_id=? AND user_id=?`, workflowID, userID)
	if err != nil {
		return err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return stderrors.New("权限不存在")
	}
	return nil
}

func (s MySQLStore) ListWorkflowVariables(ctx context.Context, workflowID string) ([]WorkflowVariable, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT id,workflow_id,name,data_type,COALESCE(CAST(default_value AS CHAR),'null'),COALESCE(description,''),is_required FROM ai_workflow_variable WHERE workflow_id=? ORDER BY id`, workflowID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]WorkflowVariable, 0)
	for rows.Next() {
		var item WorkflowVariable
		var raw string
		if err := rows.Scan(&item.ID, &item.WorkflowID, &item.Name, &item.DataType, &raw, &item.Description, &item.IsRequired); err != nil {
			return nil, err
		}
		if err := json.Unmarshal([]byte(raw), &item.DefaultValue); err != nil {
			item.DefaultValue = nil
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) CreateWorkflowAuditLog(ctx context.Context, item WorkflowAuditLog) error {
	_, err := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_audit_log(user_id,operation_type,resource_type,resource_id,details,ip_address) VALUES(?,?,?,?,?,?)`, nullableID(item.UserID), item.OperationType, item.ResourceType, item.ResourceID, jsonValue(item.Details), nullableString(item.IPAddress))
	return err
}

func (s MySQLStore) ListWorkflowAuditLogs(ctx context.Context, userID int64, resourceType, resourceID string, limit int) ([]WorkflowAuditLog, error) {
	return s.QueryWorkflowAuditLogs(ctx, WorkflowAuditLogQuery{UserID: userID, ResourceType: resourceType, ResourceID: resourceID, Limit: limit})
}

func (s MySQLStore) QueryWorkflowAuditLogs(ctx context.Context, auditQuery WorkflowAuditLogQuery) ([]WorkflowAuditLog, error) {
	userID := auditQuery.UserID
	resourceType := auditQuery.ResourceType
	resourceID := auditQuery.ResourceID
	limit := auditQuery.Limit
	if limit < 1 || limit > 500 {
		limit = 100
	}
	query := `SELECT id,COALESCE(user_id,0),operation_type,resource_type,resource_id,details,COALESCE(ip_address,''),DATE_FORMAT(created_at,'%Y-%m-%dT%H:%i:%s') FROM ai_workflow_audit_log WHERE 1=1`
	args := make([]any, 0, 5)
	if userID > 0 {
		query += ` AND user_id=?`
		args = append(args, userID)
	}
	if strings.TrimSpace(resourceType) != "" {
		query += ` AND resource_type=?`
		args = append(args, resourceType)
	}
	if strings.TrimSpace(resourceID) != "" {
		query += ` AND resource_id=?`
		args = append(args, resourceID)
	}
	if auditQuery.StartTime != nil {
		query += ` AND created_at>=?`
		args = append(args, *auditQuery.StartTime)
	}
	if auditQuery.EndTime != nil {
		query += ` AND created_at<=?`
		args = append(args, *auditQuery.EndTime)
	}
	query += ` ORDER BY created_at DESC,id DESC LIMIT ?`
	args = append(args, limit)
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]WorkflowAuditLog, 0)
	for rows.Next() {
		var item WorkflowAuditLog
		var raw []byte
		if err := rows.Scan(&item.ID, &item.UserID, &item.OperationType, &item.ResourceType, &item.ResourceID, &raw, &item.IPAddress, &item.CreatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(raw, &item.Details)
		if item.Details == nil {
			item.Details = map[string]any{}
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) ListAPIKeys(ctx context.Context, userID int64) ([]APIKey, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT key_id,key_hash,user_id,workflow_ids,permissions,rate_limit,created_at,expires_at,last_used_at,is_active FROM ai_api_key WHERE user_id=? ORDER BY created_at DESC`, userID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]APIKey, 0)
	for rows.Next() {
		var item APIKey
		var workflowIDs, permissions []byte
		var expiresAt, lastUsedAt sql.NullTime
		if err := rows.Scan(&item.KeyID, &item.KeyHash, &item.UserID, &workflowIDs, &permissions, &item.RateLimit, &item.CreatedAt, &expiresAt, &lastUsedAt, &item.IsActive); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(workflowIDs, &item.WorkflowIDs)
		_ = json.Unmarshal(permissions, &item.Permissions)
		if item.WorkflowIDs == nil {
			item.WorkflowIDs = []string{}
		}
		if item.Permissions == nil {
			item.Permissions = []string{}
		}
		if expiresAt.Valid {
			value := expiresAt.Time
			item.ExpiresAt = &value
		}
		if lastUsedAt.Valid {
			value := lastUsedAt.Time
			item.LastUsedAt = &value
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) CreateAPIKey(ctx context.Context, item APIKey) (APIKey, error) {
	if item.CreatedAt.IsZero() {
		item.CreatedAt = time.Now()
	}
	_, err := s.db.ExecContext(ctx, `INSERT INTO ai_api_key(key_id,key_hash,user_id,workflow_ids,permissions,rate_limit,created_at,expires_at,is_active) VALUES(?,?,?,?,?,?,?,?,?)`, item.KeyID, item.KeyHash, item.UserID, jsonValue(item.WorkflowIDs), jsonValue(item.Permissions), item.RateLimit, item.CreatedAt, item.ExpiresAt, item.IsActive)
	if err != nil {
		return APIKey{}, err
	}
	return item, nil
}

func (s MySQLStore) RevokeAPIKey(ctx context.Context, keyID string, userID int64) error {
	result, err := s.db.ExecContext(ctx, `UPDATE ai_api_key SET is_active=FALSE,revoked_at=NOW(6) WHERE key_id=? AND user_id=? AND is_active=TRUE`, keyID, userID)
	if err != nil {
		return err
	}
	if affected, _ := result.RowsAffected(); affected == 0 {
		return stderrors.New("API密钥不存在或已撤销")
	}
	return nil
}

func (s MySQLStore) FindAPIKeyByHash(ctx context.Context, keyHash string) (APIKey, error) {
	var item APIKey
	var workflowIDs, permissions []byte
	var expiresAt sql.NullTime
	err := s.db.QueryRowContext(ctx, `SELECT key_id,key_hash,user_id,workflow_ids,permissions,rate_limit,created_at,expires_at,is_active FROM ai_api_key WHERE key_hash=? LIMIT 1`, keyHash).Scan(&item.KeyID, &item.KeyHash, &item.UserID, &workflowIDs, &permissions, &item.RateLimit, &item.CreatedAt, &expiresAt, &item.IsActive)
	if err != nil {
		return APIKey{}, err
	}
	_ = json.Unmarshal(workflowIDs, &item.WorkflowIDs)
	_ = json.Unmarshal(permissions, &item.Permissions)
	if item.WorkflowIDs == nil {
		item.WorkflowIDs = []string{}
	}
	if item.Permissions == nil {
		item.Permissions = []string{}
	}
	if expiresAt.Valid {
		value := expiresAt.Time
		item.ExpiresAt = &value
	}
	return item, nil
}

func (s MySQLStore) TouchAPIKey(ctx context.Context, keyID string, usedAt time.Time) error {
	result, err := s.db.ExecContext(ctx, `UPDATE ai_api_key SET last_used_at=? WHERE key_id=? AND is_active=TRUE`, usedAt, keyID)
	if err != nil {
		return err
	}
	if affected, _ := result.RowsAffected(); affected == 0 {
		return stderrors.New("API密钥不存在或已撤销")
	}
	return nil
}
func (s MySQLStore) DeleteWorkflow(ctx context.Context, id string) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM ai_workflow WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return stderrors.New("工作流不存在")
	}
	return nil
}
func (s MySQLStore) nodes(ctx context.Context, wid string) ([]WorkflowNode, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,workflow_id,name,node_type,config,position_x,position_y,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_workflow_node WHERE workflow_id=? ORDER BY created_at`, wid)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []WorkflowNode{}
	for rows.Next() {
		var v WorkflowNode
		var raw []byte
		if e = rows.Scan(&v.ID, &v.WorkflowID, &v.Name, &v.NodeType, &raw, &v.PositionX, &v.PositionY, &v.IsActive, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.Config)
		if v.Config == nil {
			v.Config = map[string]any{}
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) connections(ctx context.Context, wid string) ([]WorkflowConnection, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,workflow_id,source_node_id,target_node_id,COALESCE(source_handle,''),COALESCE(target_handle,''),COALESCE(config,JSON_OBJECT()) FROM ai_workflow_connection WHERE workflow_id=?`, wid)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []WorkflowConnection{}
	for rows.Next() {
		var v WorkflowConnection
		var raw []byte
		if e = rows.Scan(&v.ID, &v.WorkflowID, &v.SourceNodeID, &v.TargetNodeID, &v.SourceHandle, &v.TargetHandle, &raw); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.Config)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateNode(ctx context.Context, wid string, in NodeInput) (WorkflowNode, error) {
	if e := ValidNode(in); e != nil {
		return WorkflowNode{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	id := uuid()
	_, e := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_node(id,workflow_id,name,node_type,config,position_x,position_y,is_active) VALUES(?,?,?,?,?,?,?,?)`, id, wid, in.Name, in.NodeType, jsonValue(in.Config), in.PositionX, in.PositionY, active)
	if e != nil {
		return WorkflowNode{}, e
	}
	nodes, e := s.nodes(ctx, wid)
	if e != nil {
		return WorkflowNode{}, e
	}
	for _, v := range nodes {
		if v.ID == id {
			return v, nil
		}
	}
	return WorkflowNode{}, stderrors.New("节点创建失败")
}
func (s MySQLStore) UpdateNode(ctx context.Context, id string, in NodeInput) (WorkflowNode, error) {
	if e := ValidNode(in); e != nil {
		return WorkflowNode{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_workflow_node SET name=?,node_type=?,config=?,position_x=?,position_y=?,is_active=? WHERE id=?`, in.Name, in.NodeType, jsonValue(in.Config), in.PositionX, in.PositionY, active, id)
	if e != nil {
		return WorkflowNode{}, e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return WorkflowNode{}, stderrors.New("节点不存在")
	}
	var wid string
	e = s.db.QueryRowContext(ctx, "SELECT workflow_id FROM ai_workflow_node WHERE id=?", id).Scan(&wid)
	if e != nil {
		return WorkflowNode{}, e
	}
	nodes, e := s.nodes(ctx, wid)
	for _, v := range nodes {
		if v.ID == id {
			return v, e
		}
	}
	return WorkflowNode{}, stderrors.New("节点不存在")
}
func (s MySQLStore) DeleteNode(ctx context.Context, id string) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM ai_workflow_node WHERE id=?", id)
	if e != nil {
		return e
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return stderrors.New("节点不存在")
	}
	return nil
}

func (s MySQLStore) ListExecutions(ctx context.Context, wid string) ([]Execution, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT e.id,e.workflow_id,w.name,e.status,COALESCE(e.input_data,JSON_OBJECT()),COALESCE(e.output_data,JSON_OBJECT()),e.error_message,COALESCE(e.created_by_id,0),DATE_FORMAT(e.created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(e.started_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(e.completed_at,'%Y-%m-%d %H:%i:%s'),''),e.retry_count,e.cancel_requested FROM ai_workflow_execution e JOIN ai_workflow w ON w.id=e.workflow_id WHERE e.workflow_id=? ORDER BY e.created_at DESC`, wid)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Execution{}
	for rows.Next() {
		var v Execution
		var a, b []byte
		if e = rows.Scan(&v.ID, &v.WorkflowID, &v.WorkflowName, &v.Status, &a, &b, &v.ErrorMessage, &v.CreatedByID, &v.CreatedAt, &v.StartedAt, &v.CompletedAt, &v.RetryCount, &v.CancelRequested); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(a, &v.InputData)
		_ = json.Unmarshal(b, &v.OutputData)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateExecution(ctx context.Context, wid string, in ExecutionInput, actor int64) (Execution, error) {
	id := uuid()
	_, e := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_execution(id,workflow_id,status,input_data,created_by_id,started_at) VALUES(?,?,?,?,?,NOW(6))`, id, wid, ExecutionPending, jsonValue(in.InputData), nullableID(actor))
	if e != nil {
		return Execution{}, e
	}
	items, e := s.ListExecutions(ctx, wid)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return Execution{}, stderrors.New("执行记录创建失败")
}
func (s MySQLStore) ActionExecution(ctx context.Context, id, action string) (Execution, error) {
	var wid, status string
	e := s.db.QueryRowContext(ctx, "SELECT workflow_id,status FROM ai_workflow_execution WHERE id=? FOR UPDATE", id).Scan(&wid, &status)
	if e != nil {
		return Execution{}, e
	}
	q := ""
	switch action {
	case "start":
		if status != ExecutionPending {
			return Execution{}, stderrors.New("当前执行不能启动")
		}
		q = "UPDATE ai_workflow_execution SET status='running',started_at=NOW(6) WHERE id=?"
	case "complete":
		if status != ExecutionRunning {
			return Execution{}, stderrors.New("当前执行不能完成")
		}
		q = "UPDATE ai_workflow_execution SET status='completed',completed_at=NOW(6) WHERE id=?"
	case "cancel":
		if status == ExecutionCompleted || status == ExecutionFailed || status == ExecutionCancelled {
			return Execution{}, stderrors.New("当前执行不能取消")
		}
		q = "UPDATE ai_workflow_execution SET status='cancelled',cancel_requested=1,completed_at=NOW(6) WHERE id=?"
	default:
		return Execution{}, stderrors.New("执行操作无效")
	}
	if _, e = s.db.ExecContext(ctx, q, id); e != nil {
		return Execution{}, e
	}
	items, e := s.ListExecutions(ctx, wid)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return Execution{}, stderrors.New("执行记录不存在")
}

func (s MySQLStore) ListKnowledgeBases(ctx context.Context) ([]KnowledgeBase, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT b.id,b.name,b.description,b.status,b.visibility,b.department_ids,COALESCE(b.creator_id,0),DATE_FORMAT(b.created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(b.updated_at,'%Y-%m-%d %H:%i:%s'),COUNT(i.id) FROM ai_knowledge_base b LEFT JOIN ai_knowledge_item i ON i.knowledge_base_id=b.id GROUP BY b.id ORDER BY b.updated_at DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []KnowledgeBase{}
	for rows.Next() {
		var v KnowledgeBase
		var raw []byte
		if e = rows.Scan(&v.ID, &v.Name, &v.Description, &v.Status, &v.Visibility, &raw, &v.CreatorID, &v.CreatedAt, &v.UpdatedAt, &v.ItemCount); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.DepartmentIDs)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateKnowledgeBase(ctx context.Context, in KnowledgeBaseInput, actor int64) (KnowledgeBase, error) {
	if e := ValidKnowledgeBase(in); e != nil {
		return KnowledgeBase{}, e
	}
	if in.Status == "" {
		in.Status = "draft"
	}
	if in.Visibility == "" {
		in.Visibility = "private"
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_knowledge_base(name,description,status,visibility,department_ids,creator_id) VALUES(?,?,?,?,?,?)`, in.Name, in.Description, in.Status, in.Visibility, jsonValue(in.DepartmentIDs), nullableID(actor))
	if e != nil {
		return KnowledgeBase{}, e
	}
	id, _ := r.LastInsertId()
	items, e := s.ListKnowledgeBases(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return KnowledgeBase{}, stderrors.New("知识库创建失败")
}
func (s MySQLStore) ListKnowledgeItems(ctx context.Context, bid int64) ([]KnowledgeItem, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,knowledge_base_id,title,content,knowledge_type,metadata,status,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_knowledge_item WHERE knowledge_base_id=? ORDER BY updated_at DESC`, bid)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []KnowledgeItem{}
	for rows.Next() {
		var v KnowledgeItem
		var raw []byte
		if e = rows.Scan(&v.ID, &v.KnowledgeBaseID, &v.Title, &v.Content, &v.KnowledgeType, &raw, &v.Status, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.Metadata)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateKnowledgeItem(ctx context.Context, bid int64, in KnowledgeItemInput) (KnowledgeItem, error) {
	if e := ValidKnowledgeItem(in); e != nil {
		return KnowledgeItem{}, e
	}
	if in.KnowledgeType == "" {
		in.KnowledgeType = "document"
	}
	if in.Status == "" {
		in.Status = "draft"
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_knowledge_item(knowledge_base_id,title,content,knowledge_type,metadata,status) VALUES(?,?,?,?,?,?)`, bid, in.Title, in.Content, in.KnowledgeType, jsonValue(in.Metadata), in.Status)
	if e != nil {
		return KnowledgeItem{}, e
	}
	id, _ := r.LastInsertId()
	items, e := s.ListKnowledgeItems(ctx, bid)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return KnowledgeItem{}, stderrors.New("知识条目创建失败")
}
func (s MySQLStore) SearchKnowledge(ctx context.Context, in KnowledgeSearchInput) ([]KnowledgeSearchResult, error) {
	query := strings.TrimSpace(in.Query)
	if query == "" {
		return []KnowledgeSearchResult{}, nil
	}
	limit := in.Limit
	if limit <= 0 || limit > 50 {
		limit = 20
	}
	pattern := "%" + query + "%"
	statement := `SELECT id,knowledge_base_id,title,content,knowledge_type,metadata,status,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s'),(CASE WHEN title LIKE ? THEN 2 ELSE 0 END + CASE WHEN content LIKE ? THEN 1 ELSE 0 END) AS relevance FROM ai_knowledge_item WHERE status='published' AND (title LIKE ? OR content LIKE ?)`
	args := []any{pattern, pattern, pattern, pattern}
	if in.KnowledgeBaseID > 0 {
		statement += " AND knowledge_base_id=?"
		args = append(args, in.KnowledgeBaseID)
	}
	statement += " ORDER BY relevance DESC, updated_at DESC LIMIT ?"
	args = append(args, limit)
	rows, err := s.db.QueryContext(ctx, statement, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	results := []KnowledgeSearchResult{}
	for rows.Next() {
		var item KnowledgeItem
		var raw []byte
		var score float64
		if err = rows.Scan(&item.ID, &item.KnowledgeBaseID, &item.Title, &item.Content, &item.KnowledgeType, &raw, &item.Status, &item.CreatedAt, &item.UpdatedAt, &score); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(raw, &item.Metadata)
		results = append(results, KnowledgeSearchResult{Item: item, Score: score, Highlights: knowledgeHighlights(item, query)})
	}
	return results, rows.Err()
}
func knowledgeHighlights(item KnowledgeItem, query string) []string {
	value := item.Title + "\n" + item.Content
	index := strings.Index(strings.ToLower(value), strings.ToLower(query))
	if index < 0 {
		return []string{}
	}
	start := index - 36
	if start < 0 {
		start = 0
	}
	end := index + len(query) + 72
	if end > len(value) {
		end = len(value)
	}
	return []string{value[start:end]}
}
func (s MySQLStore) ListChats(ctx context.Context, user int64) ([]Chat, error) {
	q := `SELECT id,session_id,title,COALESCE(user_id,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_chat`
	args := []any{}
	if user > 0 {
		q += " WHERE user_id=?"
		args = append(args, user)
	}
	q += " ORDER BY updated_at DESC"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Chat{}
	for rows.Next() {
		var v Chat
		if e = rows.Scan(&v.ID, &v.SessionID, &v.Title, &v.UserID, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateChat(ctx context.Context, in ChatInput, user int64) (Chat, error) {
	if strings.TrimSpace(in.SessionID) == "" {
		in.SessionID = uuid()
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO ai_chat(user_id,session_id,title) VALUES(?,?,?)", nullableID(user), in.SessionID, in.Title)
	if e != nil {
		return Chat{}, e
	}
	id, _ := r.LastInsertId()
	items, e := s.ListChats(ctx, user)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return Chat{}, stderrors.New("会话创建失败")
}
func (s MySQLStore) ListMessages(ctx context.Context, cid int64) ([]ChatMessage, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,chat_id,role,content,runtime_payload,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM ai_chat_message WHERE chat_id=? ORDER BY created_at`, cid)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []ChatMessage{}
	for rows.Next() {
		var v ChatMessage
		var raw []byte
		if e = rows.Scan(&v.ID, &v.ChatID, &v.Role, &v.Content, &raw, &v.CreatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.RuntimePayload)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateMessage(ctx context.Context, cid int64, in ChatMessageInput) (ChatMessage, error) {
	if e := ValidMessage(in); e != nil {
		return ChatMessage{}, e
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO ai_chat_message(chat_id,role,content,runtime_payload) VALUES(?,?,?,?)", cid, in.Role, in.Content, jsonValue(in.RuntimePayload))
	if e != nil {
		return ChatMessage{}, e
	}
	_, _ = s.db.ExecContext(ctx, "UPDATE ai_chat SET updated_at=NOW(6) WHERE id=?", cid)
	id, _ := r.LastInsertId()
	items, e := s.ListMessages(ctx, cid)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return ChatMessage{}, stderrors.New("消息创建失败")
}

func (s MySQLStore) ListOperationConfirmations(ctx context.Context, userID int64) ([]OperationConfirmation, error) {
	query := `SELECT id,session_id,intent,action,payload,status,COALESCE(user_id,0),COALESCE(confirmed_by,0),DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_operation_confirmation`
	args := []any{}
	if userID > 0 {
		query += " WHERE user_id=?"
		args = append(args, userID)
	}
	query += " ORDER BY status='pending' DESC,created_at DESC"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []OperationConfirmation{}
	for rows.Next() {
		var value OperationConfirmation
		var payload []byte
		if err = rows.Scan(&value.ID, &value.SessionID, &value.Intent, &value.Action, &payload, &value.Status, &value.UserID, &value.ConfirmedBy, &value.CreatedAt, &value.UpdatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(payload, &value.Payload)
		if value.Payload == nil {
			value.Payload = map[string]any{}
		}
		out = append(out, value)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateOperationConfirmation(ctx context.Context, in OperationConfirmationInput, userID int64) (OperationConfirmation, error) {
	if err := ValidOperationConfirmation(in); err != nil {
		return OperationConfirmation{}, err
	}
	result, err := s.db.ExecContext(ctx, `INSERT INTO ai_operation_confirmation(session_id,intent,action,payload,status,user_id) VALUES(?,?,?,?, 'pending', ?)`, in.SessionID, strings.TrimSpace(in.Intent), strings.TrimSpace(in.Action), jsonValue(in.Payload), nullableID(userID))
	if err != nil {
		return OperationConfirmation{}, err
	}
	id, _ := result.LastInsertId()
	items, err := s.ListOperationConfirmations(ctx, 0)
	for _, value := range items {
		if value.ID == id {
			return value, err
		}
	}
	return OperationConfirmation{}, stderrors.New("待确认操作创建失败")
}
func (s MySQLStore) ActionOperationConfirmation(ctx context.Context, id int64, action string, userID int64) (OperationConfirmation, error) {
	var current string
	if err := s.db.QueryRowContext(ctx, "SELECT status FROM ai_operation_confirmation WHERE id=?", id).Scan(&current); err != nil {
		return OperationConfirmation{}, err
	}
	if err := OperationConfirmationAction(current, action); err != nil {
		return OperationConfirmation{}, err
	}
	status := "confirmed"
	if action == "cancel" {
		status = "cancelled"
	}
	result, err := s.db.ExecContext(ctx, "UPDATE ai_operation_confirmation SET status=?,confirmed_by=? WHERE id=? AND status='pending'", status, nullableID(userID), id)
	if err != nil {
		return OperationConfirmation{}, err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return OperationConfirmation{}, stderrors.New("操作确认状态无效")
	}
	items, err := s.ListOperationConfirmations(ctx, 0)
	for _, value := range items {
		if value.ID == id {
			return value, err
		}
	}
	return OperationConfirmation{}, stderrors.New("操作确认不存在")
}

var _ Store = MySQLStore{}

func interactionFromRow(scan func(...any) error) (WorkflowInteraction, error) {
	var v WorkflowInteraction
	var inputSchema, inputData, result []byte
	var requester, handler sql.NullInt64
	var nodeExecution sql.NullString
	if err := scan(&v.ID, &v.WorkflowExecutionID, &nodeExecution, &v.InteractionType, &v.Title, &v.Description, &v.Status, &v.Priority, &inputSchema, &inputData, &result, &v.Comment, &requester, &handler, &v.Timeout, &v.CreatedAt, &v.RespondedAt, &v.IsExpired); err != nil {
		return v, err
	}
	_ = json.Unmarshal(inputSchema, &v.InputSchema)
	_ = json.Unmarshal(inputData, &v.InputData)
	_ = json.Unmarshal(result, &v.Result)
	if v.InputSchema == nil {
		v.InputSchema = map[string]any{}
	}
	if v.InputData == nil {
		v.InputData = map[string]any{}
	}
	if v.Result == nil {
		v.Result = map[string]any{}
	}
	if requester.Valid {
		v.RequesterID = requester.Int64
	}
	if handler.Valid {
		v.HandlerID = handler.Int64
	}
	if nodeExecution.Valid {
		v.NodeExecutionID = nodeExecution.String
	}
	return v, nil
}

const interactionColumns = `id,workflow_execution_id,node_execution_id,interaction_type,title,COALESCE(description,''),status,CAST(priority AS CHAR),COALESCE(input_schema,JSON_OBJECT()),COALESCE(input_data,JSON_OBJECT()),COALESCE(result,JSON_OBJECT()),COALESCE(comment,''),requester_id,handler_id,timeout,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(responded_at,'%Y-%m-%d %H:%i:%s'),''), (timeout > 0 AND TIMESTAMPDIFF(SECOND,created_at,NOW()) > timeout)`

func (s MySQLStore) ListWorkflowInteractions(ctx context.Context, filter WorkflowInteractionFilter) ([]WorkflowInteraction, error) {
	query := `SELECT ` + interactionColumns + ` FROM ai_workflow_interaction WHERE 1=1`
	args := []any{}
	if strings.TrimSpace(filter.Status) != "" {
		if filter.Status == "pending_or_in_progress" {
			query += " AND status IN ('pending','in_progress')"
		} else {
			query += " AND status=?"
			args = append(args, filter.Status)
		}
	}
	if strings.TrimSpace(filter.InteractionType) != "" {
		query += " AND interaction_type=?"
		args = append(args, filter.InteractionType)
	}
	if strings.TrimSpace(filter.WorkflowExecutionID) != "" {
		query += " AND workflow_execution_id=?"
		args = append(args, filter.WorkflowExecutionID)
	}
	query += " ORDER BY created_at DESC LIMIT 100"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []WorkflowInteraction{}
	for rows.Next() {
		v, err := interactionFromRow(rows.Scan)
		if err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}

func (s MySQLStore) GetWorkflowInteraction(ctx context.Context, id string) (WorkflowInteraction, error) {
	row := s.db.QueryRowContext(ctx, `SELECT `+interactionColumns+` FROM ai_workflow_interaction WHERE id=?`, id)
	v, err := interactionFromRow(row.Scan)
	if err != nil {
		return WorkflowInteraction{}, err
	}
	return v, nil
}

func (s MySQLStore) CompleteWorkflowInteraction(ctx context.Context, id string, in WorkflowInteractionCompleteInput, actor int64) (WorkflowInteraction, error) {
	query := `UPDATE ai_workflow_interaction SET status='completed',input_data=?,result=?,comment=?,handler_id=?,responded_at=NOW(6) WHERE id=? AND status IN ('pending','in_progress')`
	args := []any{jsonValue(in.InputData), jsonValue(in.Result), in.Comment, nullableID(actor), id}
	if actor > 0 {
		query += ` AND (requester_id=? OR handler_id=?)`
		args = append(args, actor, actor)
	}
	result, err := s.db.ExecContext(ctx, query, args...)
	if err != nil {
		return WorkflowInteraction{}, err
	}
	if affected, _ := result.RowsAffected(); affected == 0 {
		return WorkflowInteraction{}, stderrors.New("交互不存在或无权完成")
	}
	return s.GetWorkflowInteraction(ctx, id)
}

func (s MySQLStore) CancelWorkflowInteraction(ctx context.Context, id, reason string, actor int64) (WorkflowInteraction, error) {
	query := `UPDATE ai_workflow_interaction SET status='cancelled',comment=?,handler_id=?,responded_at=NOW(6) WHERE id=? AND status IN ('pending','in_progress')`
	args := []any{reason, nullableID(actor), id}
	if actor > 0 {
		query += ` AND requester_id=?`
		args = append(args, actor)
	}
	result, err := s.db.ExecContext(ctx, query, args...)
	if err != nil {
		return WorkflowInteraction{}, err
	}
	if affected, _ := result.RowsAffected(); affected == 0 {
		return WorkflowInteraction{}, stderrors.New("交互不存在或无权取消")
	}
	return s.GetWorkflowInteraction(ctx, id)
}

func (s MySQLStore) ListPendingWorkflowInteractions(ctx context.Context, actor int64, executionID string) ([]WorkflowInteraction, error) {
	filter := WorkflowInteractionFilter{Status: "pending_or_in_progress", WorkflowExecutionID: executionID}
	items, err := s.ListWorkflowInteractions(ctx, filter)
	if err != nil || actor <= 0 {
		return items, err
	}
	out := make([]WorkflowInteraction, 0, len(items))
	for _, item := range items {
		if item.RequesterID == 0 || item.RequesterID == actor || item.HandlerID == 0 || item.HandlerID == actor {
			out = append(out, item)
		}
	}
	return out, nil
}

func (s MySQLStore) ListWorkflowInteractionTemplates(ctx context.Context) ([]WorkflowInteractionTemplate, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT id,name,COALESCE(description,''),interaction_type,input_schema,default_title,default_timeout FROM ai_workflow_interaction_template WHERE is_active=1 ORDER BY name`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []WorkflowInteractionTemplate{}
	for rows.Next() {
		var v WorkflowInteractionTemplate
		var schema []byte
		if err := rows.Scan(&v.ID, &v.Name, &v.Description, &v.InteractionType, &schema, &v.DefaultTitle, &v.DefaultTimeout); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(schema, &v.InputSchema)
		if v.InputSchema == nil {
			v.InputSchema = map[string]any{}
		}
		out = append(out, v)
	}
	return out, rows.Err()
}

func (s MySQLStore) CreateWorkflowInteractionFromTemplate(ctx context.Context, in WorkflowInteractionTemplateApplyInput, actor int64) (WorkflowInteraction, error) {
	var template WorkflowInteractionTemplate
	var schema []byte
	if err := s.db.QueryRowContext(ctx, `SELECT id,name,COALESCE(description,''),interaction_type,input_schema,default_title,COALESCE(default_description,''),default_timeout FROM ai_workflow_interaction_template WHERE id=? AND is_active=1`, in.TemplateID).Scan(&template.ID, &template.Name, &template.Description, &template.InteractionType, &schema, &template.DefaultTitle, &template.DefaultDescription, &template.DefaultTimeout); err != nil {
		return WorkflowInteraction{}, err
	}
	_ = json.Unmarshal(schema, &template.InputSchema)
	title := strings.TrimSpace(in.Title)
	if title == "" {
		title = template.DefaultTitle
	}
	description := in.Description
	if description == "" {
		description = template.DefaultDescription
		if description == "" {
			description = template.Description
		}
	}
	id := uuid()
	_, err := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_interaction(id,workflow_execution_id,node_execution_id,interaction_type,title,description,status,priority,input_schema,input_data,result,comment,requester_id,timeout) VALUES(?,?,?,?,?,?,?,?,?,JSON_OBJECT(),JSON_OBJECT(),'',?,?)`, id, in.WorkflowExecutionID, nullableString(in.NodeExecutionID), template.InteractionType, title, description, "pending", "normal", jsonValue(template.InputSchema), nullableID(actor), template.DefaultTimeout)
	if err != nil {
		return WorkflowInteraction{}, err
	}
	return s.GetWorkflowInteraction(ctx, id)
}

func (s MySQLStore) ListWorkflowCheckpoints(ctx context.Context, executionID string) ([]WorkflowCheckpoint, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT id,workflow_execution_id,checkpoint_type,name,COALESCE(description,''),context_data,node_states,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM ai_workflow_checkpoint WHERE workflow_execution_id=? ORDER BY created_at DESC`, executionID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []WorkflowCheckpoint{}
	for rows.Next() {
		var v WorkflowCheckpoint
		var contextData, states []byte
		if err := rows.Scan(&v.ID, &v.WorkflowExecutionID, &v.CheckpointType, &v.Name, &v.Description, &contextData, &states, &v.CreatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(contextData, &v.ContextData)
		_ = json.Unmarshal(states, &v.NodeStates)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateWorkflowCheckpoint(ctx context.Context, executionID string, in WorkflowCheckpointInput) (WorkflowCheckpoint, error) {
	if in.CheckpointType == "" {
		in.CheckpointType = "manual"
	}
	if in.ContextData == nil {
		in.ContextData = map[string]any{}
	}
	if in.NodeStates == nil {
		in.NodeStates = map[string]any{}
	}
	id := uuid()
	_, err := s.db.ExecContext(ctx, `INSERT INTO ai_workflow_checkpoint(id,workflow_execution_id,checkpoint_type,name,description,context_data,node_states) VALUES(?,?,?,?,?,?,?)`, id, executionID, in.CheckpointType, in.Name, in.Description, jsonValue(in.ContextData), jsonValue(in.NodeStates))
	if err != nil {
		return WorkflowCheckpoint{}, err
	}
	items, err := s.ListWorkflowCheckpoints(ctx, executionID)
	for _, item := range items {
		if item.ID == id {
			return item, err
		}
	}
	return WorkflowCheckpoint{}, stderrors.New("检查点创建失败")
}
func (s MySQLStore) RestoreWorkflowCheckpoint(ctx context.Context, id string) (WorkflowCheckpointRestore, error) {
	var contextData, states []byte
	if err := s.db.QueryRowContext(ctx, `SELECT context_data,node_states FROM ai_workflow_checkpoint WHERE id=?`, id).Scan(&contextData, &states); err != nil {
		return WorkflowCheckpointRestore{}, err
	}
	value := WorkflowCheckpointRestore{}
	_ = json.Unmarshal(contextData, &value.ContextData)
	_ = json.Unmarshal(states, &value.NodeStates)
	if value.ContextData == nil {
		value.ContextData = map[string]any{}
	}
	if value.NodeStates == nil {
		value.NodeStates = map[string]any{}
	}
	return value, nil
}
