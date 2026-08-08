package aicore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
)

func (s MySQLStore) ListIntentRules(ctx context.Context) ([]IntentRule, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,intent_type,keywords,examples,description,confidence_threshold,is_active,training_count,accuracy_rate FROM ai_intent_recognition ORDER BY id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []IntentRule{}
	for rows.Next() {
		var v IntentRule
		var a, b []byte
		if e = rows.Scan(&v.ID, &v.IntentType, &a, &b, &v.Description, &v.ConfidenceThreshold, &v.IsActive, &v.TrainingCount, &v.AccuracyRate); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(a, &v.Keywords)
		_ = json.Unmarshal(b, &v.Examples)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateIntentRule(ctx context.Context, in IntentRuleInput) (IntentRule, error) {
	if e := ValidIntentRule(in); e != nil {
		return IntentRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	if in.ConfidenceThreshold == 0 {
		in.ConfidenceThreshold = .65
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_intent_recognition(intent_type,keywords,examples,description,confidence_threshold,is_active)VALUES(?,?,?,?,?,?)`, in.IntentType, jsonValue(in.Keywords), jsonValue(in.Examples), in.Description, in.ConfidenceThreshold, active)
	if e != nil {
		return IntentRule{}, e
	}
	return s.intentRule(ctx, lastID(r))
}
func (s MySQLStore) UpdateIntentRule(ctx context.Context, id int64, in IntentRuleInput) (IntentRule, error) {
	if e := ValidIntentRule(in); e != nil {
		return IntentRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	if in.ConfidenceThreshold == 0 {
		in.ConfidenceThreshold = .65
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_intent_recognition SET intent_type=?,keywords=?,examples=?,description=?,confidence_threshold=?,is_active=? WHERE id=?`, in.IntentType, jsonValue(in.Keywords), jsonValue(in.Examples), in.Description, in.ConfidenceThreshold, active, id)
	if e != nil {
		return IntentRule{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return IntentRule{}, errors.New("意图规则不存在")
	}
	return s.intentRule(ctx, id)
}
func (s MySQLStore) DeleteIntentRule(ctx context.Context, id int64) error {
	return deleteRule(ctx, s.db, "ai_intent_recognition", id, "意图规则")
}
func (s MySQLStore) intentRule(ctx context.Context, id int64) (IntentRule, error) {
	items, e := s.ListIntentRules(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return IntentRule{}, sql.ErrNoRows
}

func (s MySQLStore) ListEmotionRules(ctx context.Context) ([]EmotionRule, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,emotion_type,keywords,description,is_active FROM ai_emotion_analysis ORDER BY id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []EmotionRule{}
	for rows.Next() {
		var v EmotionRule
		var a []byte
		if e = rows.Scan(&v.ID, &v.EmotionType, &a, &v.Description, &v.IsActive); e != nil {
			return nil, e
		}
		_ = json.Unmarshal(a, &v.Keywords)
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateEmotionRule(ctx context.Context, in EmotionRuleInput) (EmotionRule, error) {
	if e := ValidEmotionRule(in); e != nil {
		return EmotionRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_emotion_analysis(emotion_type,keywords,description,is_active)VALUES(?,?,?,?)`, in.EmotionType, jsonValue(in.Keywords), in.Description, active)
	if e != nil {
		return EmotionRule{}, e
	}
	return s.emotionRule(ctx, lastID(r))
}
func (s MySQLStore) UpdateEmotionRule(ctx context.Context, id int64, in EmotionRuleInput) (EmotionRule, error) {
	if e := ValidEmotionRule(in); e != nil {
		return EmotionRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_emotion_analysis SET emotion_type=?,keywords=?,description=?,is_active=? WHERE id=?`, in.EmotionType, jsonValue(in.Keywords), in.Description, active, id)
	if e != nil {
		return EmotionRule{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return EmotionRule{}, errors.New("情绪规则不存在")
	}
	return s.emotionRule(ctx, id)
}
func (s MySQLStore) DeleteEmotionRule(ctx context.Context, id int64) error {
	return deleteRule(ctx, s.db, "ai_emotion_analysis", id, "情绪规则")
}
func (s MySQLStore) emotionRule(ctx context.Context, id int64) (EmotionRule, error) {
	items, e := s.ListEmotionRules(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return EmotionRule{}, sql.ErrNoRows
}

func (s MySQLStore) ListComplianceRules(ctx context.Context) ([]ComplianceRule, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,rule_type,content,description,severity,action,is_active FROM ai_compliance_rule ORDER BY severity DESC,id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []ComplianceRule{}
	for rows.Next() {
		var v ComplianceRule
		if e = rows.Scan(&v.ID, &v.RuleType, &v.Content, &v.Description, &v.Severity, &v.Action, &v.IsActive); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateComplianceRule(ctx context.Context, in ComplianceRuleInput) (ComplianceRule, error) {
	if e := ValidComplianceRule(in); e != nil {
		return ComplianceRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	if in.Action == "" {
		in.Action = "block"
	}
	if in.Severity == 0 {
		in.Severity = 1
	}
	r, e := s.db.ExecContext(ctx, `INSERT INTO ai_compliance_rule(rule_type,content,description,severity,action,is_active)VALUES(?,?,?,?,?,?)`, in.RuleType, in.Content, in.Description, in.Severity, in.Action, active)
	if e != nil {
		return ComplianceRule{}, e
	}
	return s.complianceRule(ctx, lastID(r))
}
func (s MySQLStore) UpdateComplianceRule(ctx context.Context, id int64, in ComplianceRuleInput) (ComplianceRule, error) {
	if e := ValidComplianceRule(in); e != nil {
		return ComplianceRule{}, e
	}
	active := true
	if in.IsActive != nil {
		active = *in.IsActive
	}
	if in.Action == "" {
		in.Action = "block"
	}
	if in.Severity == 0 {
		in.Severity = 1
	}
	r, e := s.db.ExecContext(ctx, `UPDATE ai_compliance_rule SET rule_type=?,content=?,description=?,severity=?,action=?,is_active=? WHERE id=?`, in.RuleType, in.Content, in.Description, in.Severity, in.Action, active, id)
	if e != nil {
		return ComplianceRule{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return ComplianceRule{}, errors.New("合规规则不存在")
	}
	return s.complianceRule(ctx, id)
}
func (s MySQLStore) DeleteComplianceRule(ctx context.Context, id int64) error {
	return deleteRule(ctx, s.db, "ai_compliance_rule", id, "合规规则")
}
func (s MySQLStore) complianceRule(ctx context.Context, id int64) (ComplianceRule, error) {
	items, e := s.ListComplianceRules(ctx)
	for _, v := range items {
		if v.ID == id {
			return v, e
		}
	}
	return ComplianceRule{}, sql.ErrNoRows
}
func lastID(r sql.Result) int64 { id, _ := r.LastInsertId(); return id }
func deleteRule(ctx context.Context, db *sql.DB, table string, id int64, name string) error {
	r, e := db.ExecContext(ctx, "DELETE FROM "+table+" WHERE id=?", id)
	if e != nil {
		return e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return errors.New(name + "不存在")
	}
	return nil
}
