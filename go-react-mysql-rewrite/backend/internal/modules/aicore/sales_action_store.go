package aicore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
)

func (s MySQLStore) ListSalesStrategies(ctx context.Context) ([]SalesStrategy, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,name,strategy_type,description,config,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_sales_strategy ORDER BY updated_at DESC,id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []SalesStrategy{}
	for rows.Next() {
		var v SalesStrategy
		var raw []byte
		if e = rows.Scan(&v.ID, &v.Name, &v.StrategyType, &v.Description, &raw, &v.IsActive, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(raw, &v.Config)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateSalesStrategy(ctx context.Context, in SalesStrategyInput) (SalesStrategy, error) {
	if e := ValidSalesStrategy(in); e != nil {
		return SalesStrategy{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_sales_strategy(name,strategy_type,description,config,is_active)VALUES(?,?,?,?,?)`, in.Name, in.StrategyType, in.Description, jsonValue(in.Config), active)
	if e != nil {
		return SalesStrategy{}, e
	}
	return s.salesStrategy(ctx, lastID(r))
}
func (s MySQLStore) UpdateSalesStrategy(ctx context.Context, id int64, in SalesStrategyInput) (SalesStrategy, error) {
	if e := ValidSalesStrategy(in); e != nil {
		return SalesStrategy{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_sales_strategy SET name=?,strategy_type=?,description=?,config=?,is_active=? WHERE id=?`, in.Name, in.StrategyType, in.Description, jsonValue(in.Config), active, id)
	if e != nil {
		return SalesStrategy{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return SalesStrategy{}, errors.New("销售策略不存在")
	}
	return s.salesStrategy(ctx, id)
}
func (s MySQLStore) DeleteSalesStrategy(ctx context.Context, id int64) error {
	return deleteRule(ctx, s.db, "ai_sales_strategy", id, "销售策略")
}
func (s MySQLStore) salesStrategy(ctx context.Context, id int64) (SalesStrategy, error) {
	items, e := s.ListSalesStrategies(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return SalesStrategy{}, sql.ErrNoRows
}

func (s MySQLStore) ListActionTriggers(ctx context.Context) ([]ActionTrigger, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,name,action_type,conditions,config,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_action_trigger ORDER BY updated_at DESC,id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []ActionTrigger{}
	for rows.Next() {
		var v ActionTrigger
		var conditions, config []byte
		if e = rows.Scan(&v.ID, &v.Name, &v.ActionType, &conditions, &config, &v.IsActive, &v.CreatedAt, &v.UpdatedAt); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(conditions, &v.Conditions)
		_ = json.Unmarshal(config, &v.Config)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateActionTrigger(ctx context.Context, in ActionTriggerInput) (ActionTrigger, error) {
	if e := ValidActionTrigger(in); e != nil {
		return ActionTrigger{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_action_trigger(name,action_type,conditions,config,is_active)VALUES(?,?,?,?,?)`, in.Name, in.ActionType, jsonValue(in.Conditions), jsonValue(in.Config), active)
	if e != nil {
		return ActionTrigger{}, e
	}
	return s.actionTrigger(ctx, lastID(r))
}
func (s MySQLStore) UpdateActionTrigger(ctx context.Context, id int64, in ActionTriggerInput) (ActionTrigger, error) {
	if e := ValidActionTrigger(in); e != nil {
		return ActionTrigger{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_action_trigger SET name=?,action_type=?,conditions=?,config=?,is_active=? WHERE id=?`, in.Name, in.ActionType, jsonValue(in.Conditions), jsonValue(in.Config), active, id)
	if e != nil {
		return ActionTrigger{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return ActionTrigger{}, errors.New("行动触发不存在")
	}
	return s.actionTrigger(ctx, id)
}
func (s MySQLStore) DeleteActionTrigger(ctx context.Context, id int64) error {
	return deleteRule(ctx, s.db, "ai_action_trigger", id, "行动触发")
}
func (s MySQLStore) actionTrigger(ctx context.Context, id int64) (ActionTrigger, error) {
	items, e := s.ListActionTriggers(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return ActionTrigger{}, sql.ErrNoRows
}
