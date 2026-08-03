package supplyforecast

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, filter ListFilter) ([]Plan, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT p.id,p.name,p.code,COALESCE(p.product_id,0),COALESCE(i.name,''),p.period_start,p.period_end,p.version,p.status,p.summary,p.source_type,COALESCE(p.source_id,0),p.source_code,COALESCE(p.created_by_id,0),p.create_time,p.update_time
		FROM supply_chain_demand_forecast_plan p LEFT JOIN inventory_item i ON i.id=p.product_id
		WHERE (?='' OR p.status=?) AND (?='' OR p.code LIKE CONCAT('%',?,'%') OR p.name LIKE CONCAT('%',?,'%') OR i.name LIKE CONCAT('%',?,'%')) ORDER BY p.create_time DESC,p.id DESC`, filter.Status, filter.Status, filter.Search, filter.Search, filter.Search, filter.Search)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	plans := []Plan{}
	for rows.Next() {
		var p Plan
		if err = rows.Scan(&p.ID, &p.Name, &p.Code, &p.ProductID, &p.ProductName, &p.PeriodStart, &p.PeriodEnd, &p.Version, &p.Status, &p.Summary, &p.SourceType, &p.SourceID, &p.SourceCode, &p.CreatedByID, &p.CreateTime, &p.UpdateTime); err != nil {
			return nil, err
		}
		plans = append(plans, p)
	}
	return plans, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Detail, error) {
	var data Detail
	err := s.db.QueryRowContext(ctx, `SELECT p.id,p.name,p.code,COALESCE(p.product_id,0),COALESCE(i.name,''),p.period_start,p.period_end,p.version,p.status,p.summary,p.source_type,COALESCE(p.source_id,0),p.source_code,COALESCE(p.created_by_id,0),p.create_time,p.update_time FROM supply_chain_demand_forecast_plan p LEFT JOIN inventory_item i ON i.id=p.product_id WHERE p.id=?`, id).Scan(&data.Plan.ID, &data.Plan.Name, &data.Plan.Code, &data.Plan.ProductID, &data.Plan.ProductName, &data.Plan.PeriodStart, &data.Plan.PeriodEnd, &data.Plan.Version, &data.Plan.Status, &data.Plan.Summary, &data.Plan.SourceType, &data.Plan.SourceID, &data.Plan.SourceCode, &data.Plan.CreatedByID, &data.Plan.CreateTime, &data.Plan.UpdateTime)
	if err != nil {
		return data, err
	}
	data.Snapshots, err = s.snapshots(ctx, id)
	if err != nil {
		return data, err
	}
	data.Results, err = s.results(ctx, id)
	if err != nil {
		return data, err
	}
	data.Reviews, err = s.reviews(ctx, id)
	return data, err
}
func (s MySQLStore) Create(ctx context.Context, input PlanInput, actor int64) (int64, error) {
	if input.Version == "" {
		input.Version = "1.0"
	}
	code := fmt.Sprintf("DFP-%s", time.Now().Format("20060102150405.000"))
	result, err := s.db.ExecContext(ctx, `INSERT INTO supply_chain_demand_forecast_plan(name,code,product_id,period_start,period_end,version,status,summary,source_type,source_id,source_code,source_snapshot,created_by_id,create_time,update_time) VALUES(?,?,NULLIF(?,0),?,?,?,?,?,?,NULLIF(?,0),?,'{}',NULLIF(?,0),NOW(6),NOW(6))`, input.Name, code, input.ProductID, input.PeriodStart, input.PeriodEnd, input.Version, PlanDraft, input.Summary, input.SourceType, input.SourceID, input.SourceCode, actor)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}
func (s MySQLStore) Update(ctx context.Context, id int64, input PlanInput) error {
	if input.Version == "" {
		input.Version = "1.0"
	}
	result, err := s.db.ExecContext(ctx, `UPDATE supply_chain_demand_forecast_plan SET name=?,product_id=NULLIF(?,0),period_start=?,period_end=?,version=?,summary=?,source_type=?,source_id=NULLIF(?,0),source_code=?,update_time=NOW(6) WHERE id=? AND status IN ('draft','rejected')`, input.Name, input.ProductID, input.PeriodStart, input.PeriodEnd, input.Version, input.Summary, input.SourceType, input.SourceID, input.SourceCode, id)
	return changed(result, err)
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM supply_chain_demand_forecast_plan WHERE id=? AND status IN ('draft','rejected')", id)
	return changed(result, err)
}
func (s MySQLStore) Run(ctx context.Context, planID int64, input RunInput, actor int64) (RunOutput, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return RunOutput{}, err
	}
	defer tx.Rollback()
	var status string
	var productID int64
	if err = tx.QueryRowContext(ctx, "SELECT status,COALESCE(product_id,0) FROM supply_chain_demand_forecast_plan WHERE id=? FOR UPDATE", planID).Scan(&status, &productID); err != nil {
		return RunOutput{}, err
	}
	if status != PlanDraft && status != PlanGenerated && status != PlanRejected {
		return RunOutput{}, errors.New("当前预测计划不能重新生成")
	}
	snapshot := Snapshot{ForecastPlanID: planID, ProductID: productID, ShippedQuantity: input.ShippedQuantity, InventoryQuantity: input.InventoryQuantity, WIPQuantity: input.WIPQuantity, InboundQuantity: input.InboundQuantity, PreparedQuantity: input.PreparedQuantity, ManualAdjustment: input.ManualAdjustment, Notes: input.Notes}
	result, err := tx.ExecContext(ctx, `INSERT INTO supply_chain_demand_forecast_snapshot(forecast_plan_id,product_id,shipped_quantity,inventory_quantity,wip_quantity,inbound_quantity,prepared_quantity,manual_adjustment,notes,create_time) VALUES(?,NULLIF(?,0),?,?,?,?,?,?,?,NOW(6))`, planID, productID, input.ShippedQuantity, input.InventoryQuantity, input.WIPQuantity, input.InboundQuantity, input.PreparedQuantity, input.ManualAdjustment, input.Notes)
	if err != nil {
		return RunOutput{}, err
	}
	snapshot.ID, _ = result.LastInsertId()
	forecast := BuildResult(snapshot, input.PredictedQuantity, input.AvgDailyDemand)
	forecast.ForecastPlanID = planID
	forecast.Confidence = confidence(input.PredictedQuantity, input.ActualQuantity)
	forecast.Summary = fmt.Sprintf("基于出货、库存、在制、在途与备料生成建议备料量 %.2f", forecast.RecommendedQuantity)
	result, err = tx.ExecContext(ctx, `INSERT INTO supply_chain_demand_forecast_result(forecast_plan_id,predicted_quantity,safety_stock,recommended_quantity,confidence,risk_level,summary,create_time) VALUES(?,?,?,?,?,?,?,NOW(6))`, planID, forecast.PredictedQuantity, forecast.SafetyStock, forecast.RecommendedQuantity, forecast.Confidence, forecast.RiskLevel, forecast.Summary)
	if err != nil {
		return RunOutput{}, err
	}
	forecast.ID, _ = result.LastInsertId()
	code := fmt.Sprintf("MPR-%s", time.Now().Format("20060102150405.000"))
	result, err = tx.ExecContext(ctx, `INSERT INTO supply_chain_material_preparation_review(forecast_result_id,code,status,comment,reviewer_id,create_time,update_time) VALUES(?,?,?,'',NULL,NOW(6),NOW(6))`, forecast.ID, code, ReviewPending)
	if err != nil {
		return RunOutput{}, err
	}
	review := Review{ForecastResultID: forecast.ID, Code: code, Status: ReviewPending}
	review.ID, _ = result.LastInsertId()
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_demand_forecast_plan SET status=?,created_by_id=COALESCE(created_by_id,NULLIF(?,0)),update_time=NOW(6) WHERE id=?", PlanReviewing, actor, planID); err != nil {
		return RunOutput{}, err
	}
	if err = tx.Commit(); err != nil {
		return RunOutput{}, err
	}
	return RunOutput{Snapshot: snapshot, Result: forecast, Review: review}, nil
}
func (s MySQLStore) Review(ctx context.Context, reviewID int64, decision Decision, comment string, actor int64) (Review, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Review{}, err
	}
	defer tx.Rollback()
	var review Review
	var planID int64
	err = tx.QueryRowContext(ctx, `SELECT r.id,r.forecast_result_id,r.code,r.status,r.comment,COALESCE(r.reviewer_id,0),x.forecast_plan_id FROM supply_chain_material_preparation_review r JOIN supply_chain_demand_forecast_result x ON x.id=r.forecast_result_id WHERE r.id=? FOR UPDATE`, reviewID).Scan(&review.ID, &review.ForecastResultID, &review.Code, &review.Status, &review.Comment, &review.ReviewerID, &planID)
	if err != nil {
		return Review{}, err
	}
	reviewed, planStatus, ok := ApplyReview(review, decision)
	if !ok {
		return Review{}, errors.New("评审单已处理或操作不支持")
	}
	result, err := tx.ExecContext(ctx, "UPDATE supply_chain_material_preparation_review SET status=?,comment=?,reviewer_id=NULLIF(?,0),update_time=NOW(6) WHERE id=? AND status=?", reviewed.Status, comment, actor, reviewID, ReviewPending)
	if err = changed(result, err); err != nil {
		return Review{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_demand_forecast_plan SET status=?,update_time=NOW(6) WHERE id=? AND status=?", planStatus, planID, PlanReviewing); err != nil {
		return Review{}, err
	}
	if err = tx.Commit(); err != nil {
		return Review{}, err
	}
	reviewed.Comment = comment
	reviewed.ReviewerID = actor
	reviewed.ForecastPlanID = planID
	return reviewed, nil
}
func (s MySQLStore) snapshots(ctx context.Context, planID int64) ([]Snapshot, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,forecast_plan_id,COALESCE(product_id,0),shipped_quantity,inventory_quantity,wip_quantity,inbound_quantity,prepared_quantity,manual_adjustment,notes,create_time FROM supply_chain_demand_forecast_snapshot WHERE forecast_plan_id=? ORDER BY create_time DESC,id DESC", planID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Snapshot{}
	for rows.Next() {
		var x Snapshot
		if err = rows.Scan(&x.ID, &x.ForecastPlanID, &x.ProductID, &x.ShippedQuantity, &x.InventoryQuantity, &x.WIPQuantity, &x.InboundQuantity, &x.PreparedQuantity, &x.ManualAdjustment, &x.Notes, &x.CreateTime); err != nil {
			return nil, err
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) results(ctx context.Context, planID int64) ([]Result, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,forecast_plan_id,predicted_quantity,safety_stock,recommended_quantity,confidence,risk_level,summary,create_time FROM supply_chain_demand_forecast_result WHERE forecast_plan_id=? ORDER BY create_time DESC,id DESC", planID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Result{}
	for rows.Next() {
		var x Result
		if err = rows.Scan(&x.ID, &x.ForecastPlanID, &x.PredictedQuantity, &x.SafetyStock, &x.RecommendedQuantity, &x.Confidence, &x.RiskLevel, &x.Summary, &x.CreateTime); err != nil {
			return nil, err
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) reviews(ctx context.Context, planID int64) ([]Review, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT r.id,r.forecast_result_id,x.forecast_plan_id,r.code,r.status,r.comment,COALESCE(r.reviewer_id,0),r.create_time,r.update_time FROM supply_chain_material_preparation_review r JOIN supply_chain_demand_forecast_result x ON x.id=r.forecast_result_id WHERE x.forecast_plan_id=? ORDER BY r.create_time DESC,r.id DESC", planID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Review{}
	for rows.Next() {
		var x Review
		if err = rows.Scan(&x.ID, &x.ForecastResultID, &x.ForecastPlanID, &x.Code, &x.Status, &x.Comment, &x.ReviewerID, &x.CreateTime, &x.UpdateTime); err != nil {
			return nil, err
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func changed(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
