package supplychaincore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Dashboard(ctx context.Context) (Dashboard, error) {
	d := Dashboard{}
	queries := []struct {
		q string
		p *int
	}{{"SELECT COUNT(*) FROM supply_chain_outsource_issue_order WHERE status='shortage'", &d.OutsourceShortageCount}, {"SELECT COUNT(*) FROM supply_chain_pr_review_task WHERE status='manual_review'", &d.PRManualReviewCount}, {"SELECT COUNT(*) FROM supply_chain_price_review_order WHERE status='exception'", &d.PriceExceptionCount}, {"SELECT COUNT(*) FROM supply_chain_sample_request WHERE status='pickup_pending'", &d.SamplePickupPendingCount}}
	for _, item := range queries {
		if err := s.db.QueryRowContext(ctx, item.q).Scan(item.p); err != nil {
			return Dashboard{}, err
		}
	}
	return d, nil
}

// SyncSources imports the same live business sources as the Django source service.
// Every source table has a unique (source_type, source_id) key, so INSERT IGNORE
// makes repeated calls idempotent while preserving existing workflow state.
func (s MySQLStore) SyncSources(ctx context.Context, actor int64) (SourceSyncResult, error) {
	result := SourceSyncResult{Skipped: []string{}}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return result, err
	}
	defer tx.Rollback()
	if err := ensureSupplyChainPRRules(ctx, tx); err != nil {
		return result, err
	}

	plans, err := tx.QueryContext(ctx, `SELECT p.id,p.code,p.name,p.quantity,COALESCE(p.product_id,0),COALESCE(i.code,''),COALESCE(p.bom_id,0),COALESCE(b.code,''),COALESCE(DATE_FORMAT(p.plan_start_date,'%Y-%m-%d'),DATE_FORMAT(CURDATE(),'%Y-%m-%d')),COALESCE(DATE_FORMAT(p.plan_end_date,'%Y-%m-%d'),DATE_FORMAT(CURDATE(),'%Y-%m-%d')) FROM production_plan p LEFT JOIN inventory_item i ON i.id=p.product_id LEFT JOIN production_bom b ON b.id=p.bom_id WHERE p.status IN (1,2,3) AND p.product_id IS NOT NULL`)
	if err != nil {
		return result, err
	}
	type sourcePlan struct {
		id, productID, bomID                                 int64
		code, name, productCode, bomCode, startDate, endDate string
		quantity                                             float64
	}
	planRows := []sourcePlan{}
	for plans.Next() {
		var id, productID, bomID int64
		var code, name, productCode, bomCode, startDate, endDate string
		var quantity float64
		if err := plans.Scan(&id, &code, &name, &quantity, &productID, &productCode, &bomID, &bomCode, &startDate, &endDate); err != nil {
			plans.Close()
			return result, err
		}
		planRows = append(planRows, sourcePlan{id: id, productID: productID, bomID: bomID, code: code, name: name, productCode: productCode, bomCode: bomCode, startDate: startDate, endDate: endDate, quantity: quantity})
	}
	if err := plans.Err(); err != nil {
		plans.Close()
		return result, err
	}
	plans.Close()
	for _, plan := range planRows {
		id, productID, bomID := plan.id, plan.productID, plan.bomID
		code, name, productCode, bomCode, startDate, endDate, quantity := plan.code, plan.name, plan.productCode, plan.bomCode, plan.startDate, plan.endDate, plan.quantity
		snapshot, _ := json.Marshal(map[string]any{"plan_code": code, "plan_quantity": quantity, "plan_start_date": startDate, "plan_end_date": endDate, "product_code": productCode, "bom_code": bomCode})
		res, err := tx.ExecContext(ctx, `INSERT IGNORE INTO supply_chain_demand_forecast_plan(name,code,product_id,period_start,period_end,status,summary,source_type,source_id,source_code,source_snapshot,created_by_id,create_time,update_time) VALUES(?,?,NULLIF(?,0),?,?, 'draft','由生产计划同步，待基于实时业务数据运行预测','production_plan',?,?,?,NULLIF(?,0),NOW(6),NOW(6))`, name+"需求预测", serial("DFP"), productID, startDate, endDate, id, code, snapshot, actor)
		if err != nil {
			plans.Close()
			return result, err
		}
		if n, _ := res.RowsAffected(); n > 0 {
			result.ForecastCreated++
		}
		if bomID == 0 {
			result.Skipped = append(result.Skipped, fmt.Sprintf("生产计划 %s 未绑定BOM，未生成委外发料单", code))
			continue
		}
		res, err = tx.ExecContext(ctx, `INSERT IGNORE INTO supply_chain_outsource_issue_order(code,product_id,production_plan_id,quantity,status,source_type,source_id,source_code,created_by_id,create_time,update_time) VALUES(?,NULLIF(?,0),NULLIF(?,0),?,'draft','production_plan',?,?,NULLIF(?,0),NOW(6),NOW(6))`, serial("OIO"), productID, id, quantity, id, code, actor)
		if err != nil {
			plans.Close()
			return result, err
		}
		if n, _ := res.RowsAffected(); n > 0 {
			result.OutsourceCreated++
			orderID, _ := res.LastInsertId()
			_, err = tx.ExecContext(ctx, `INSERT INTO supply_chain_outsource_issue_status_log(issue_order_id,from_status,to_status,message,operator_id,create_time) VALUES(?,'','draft',?,NULLIF(?,0),NOW(6))`, orderID, "从生产计划 "+code+" 同步", actor)
			if err != nil {
				plans.Close()
				return result, err
			}
			bomItems, e := tx.QueryContext(ctx, `SELECT material_name,material_code,specification,quantity FROM production_bom_item WHERE bom_id=? ORDER BY id`, bomID)
			if e != nil {
				plans.Close()
				return result, e
			}
			type bomSourceItem struct {
				name, code, specification string
				quantity                  float64
			}
			bomRows := []bomSourceItem{}
			for bomItems.Next() {
				var materialName, materialCode, specification string
				var perUnit float64
				if e = bomItems.Scan(&materialName, &materialCode, &specification, &perUnit); e != nil {
					bomItems.Close()
					plans.Close()
					return result, e
				}
				bomRows = append(bomRows, bomSourceItem{name: materialName, code: materialCode, specification: specification, quantity: perUnit})
			}
			if e = bomItems.Err(); e != nil {
				bomItems.Close()
				return result, e
			}
			bomItems.Close()
			for _, item := range bomRows {
				if _, e = tx.ExecContext(ctx, `INSERT INTO supply_chain_outsource_issue_item(issue_order_id,material_name,material_code,specification,required_quantity,available_quantity,issued_quantity,status,remark) VALUES(?,?,?,?,?,0,0,'pending','由生产计划BOM同步')`, orderID, item.name, item.code, item.specification, item.quantity*quantity); e != nil {
					return result, e
				}
			}
		}
	}
	requests, err := tx.QueryContext(ctx, `SELECT mr.id,mr.code,DATE_FORMAT(mr.request_date,'%Y-%m-%d'),mr.total_amount,COALESCE(pp.code,'') FROM production_material_request mr LEFT JOIN production_plan pp ON pp.id=mr.production_plan_id WHERE mr.status=1`)
	if err != nil {
		return result, err
	}
	type sourceRequest struct {
		id                          int64
		code, requestDate, planCode string
		total                       float64
	}
	requestRows := []sourceRequest{}
	for requests.Next() {
		var id int64
		var code, requestDate, planCode string
		var total float64
		if err := requests.Scan(&id, &code, &requestDate, &total, &planCode); err != nil {
			requests.Close()
			return result, err
		}
		requestRows = append(requestRows, sourceRequest{id: id, code: code, requestDate: requestDate, planCode: planCode, total: total})
	}
	if err := requests.Err(); err != nil {
		requests.Close()
		return result, err
	}
	requests.Close()
	for _, request := range requestRows {
		id, code, requestDate, planCode, total := request.id, request.code, request.requestDate, request.planCode, request.total
		items := []map[string]any{}
		rows, e := tx.QueryContext(ctx, `SELECT material_code,material_name,request_quantity,issued_quantity FROM production_material_request_item WHERE material_request_id=? ORDER BY id`, id)
		if e != nil {
			requests.Close()
			return result, e
		}
		for rows.Next() {
			var materialCode, materialName string
			var requested, issued float64
			if e = rows.Scan(&materialCode, &materialName, &requested, &issued); e != nil {
				rows.Close()
				requests.Close()
				return result, e
			}
			items = append(items, map[string]any{"material_code": materialCode, "material_name": materialName, "request_quantity": requested, "issued_quantity": issued})
		}
		rows.Close()
		evidence, _ := json.Marshal(map[string]any{"request_date": requestDate, "production_plan": planCode, "total_amount": total, "items": items})
		res, e := tx.ExecContext(ctx, `INSERT IGNORE INTO supply_chain_pr_review_task(code,title,source_type,source_code,source_id,is_abnormal,recommended_action,evidence,status,created_by_id,create_time,update_time) VALUES(?,?, 'material_request',?, ?,0,'',?,'pending',NULLIF(?,0),NOW(6),NOW(6))`, serial("PRR"), "领料申请审核 - "+code, code, id, evidence, actor)
		if e != nil {
			requests.Close()
			return result, e
		}
		if n, _ := res.RowsAffected(); n > 0 {
			result.PRCreated++
		}
	}
	purchaseItems, err := tx.QueryContext(ctx, `SELECT poi.id,po.id,po.code,poi.item_id,COALESCE(ii.code,''),poi.quantity,poi.unit_price,po.supplier_id,COALESCE(bs.code,''),DATE_FORMAT(po.order_date,'%Y-%m-%d') FROM inventory_purchase_order_item poi JOIN inventory_purchase_order po ON po.id=poi.purchase_order_id LEFT JOIN inventory_item ii ON ii.id=poi.item_id LEFT JOIN basedata_supplier bs ON bs.id=po.supplier_id WHERE po.status IN (1,2,3,4)`)
	if err != nil {
		return result, err
	}
	type sourcePurchaseItem struct {
		itemID, orderID, inventoryItemID, supplierID int64
		orderCode, itemCode, supplierCode, orderDate string
		quantity, unitPrice                          float64
	}
	purchaseRows := []sourcePurchaseItem{}
	for purchaseItems.Next() {
		var itemID, orderID, inventoryItemID, supplierID int64
		var orderCode, itemCode, supplierCode, orderDate string
		var quantity, unitPrice float64
		if err := purchaseItems.Scan(&itemID, &orderID, &orderCode, &inventoryItemID, &itemCode, &quantity, &unitPrice, &supplierID, &supplierCode, &orderDate); err != nil {
			purchaseItems.Close()
			return result, err
		}
		purchaseRows = append(purchaseRows, sourcePurchaseItem{itemID: itemID, orderID: orderID, inventoryItemID: inventoryItemID, supplierID: supplierID, orderCode: orderCode, itemCode: itemCode, supplierCode: supplierCode, orderDate: orderDate, quantity: quantity, unitPrice: unitPrice})
	}
	if err := purchaseItems.Err(); err != nil {
		purchaseItems.Close()
		return result, err
	}
	purchaseItems.Close()
	for _, purchase := range purchaseRows {
		itemID, orderID, inventoryItemID, supplierID := purchase.itemID, purchase.orderID, purchase.inventoryItemID, purchase.supplierID
		orderCode, itemCode, supplierCode, orderDate := purchase.orderCode, purchase.itemCode, purchase.supplierCode, purchase.orderDate
		quantity, unitPrice := purchase.quantity, purchase.unitPrice
		snapshot, _ := json.Marshal(map[string]any{"purchase_order_code": orderCode, "item_code": itemCode, "quantity": quantity, "unit_price": unitPrice, "supplier_code": supplierCode, "order_date": orderDate})
		res, err := tx.ExecContext(ctx, `INSERT IGNORE INTO supply_chain_price_review_order(code,purchase_order_id,inventory_item_id,supplier_id,quoted_price,status,ai_summary,source_type,source_id,source_code,created_by_id,create_time,update_time) VALUES(?,NULLIF(?,0),NULLIF(?,0),NULLIF(?,0),?,'draft',?, 'purchase_order_item',?,?,NULLIF(?,0),NOW(6),NOW(6))`, serial("PRC"), orderID, inventoryItemID, supplierID, unitPrice, string(snapshot), itemID, fmt.Sprintf("%s/%s", orderCode, itemCode), actor)
		if err != nil {
			purchaseItems.Close()
			return result, err
		}
		if n, _ := res.RowsAffected(); n > 0 {
			result.PriceReviewCreated++
		}
	}
	if err := tx.Commit(); err != nil {
		return result, err
	}
	return result, nil
}

func ensureSupplyChainPRRules(ctx context.Context, tx *sql.Tx) error {
	rules := []struct {
		code, name, scenario, action string
		conditions                   map[string]any
		priority                     int
	}{
		{"PR-FILTER-INTERCO-TAIL", "公司间尾数订单", "intercompany_tail_order", PRActionFilter, map[string]any{"intercompany_tail_order": true}, 10},
		{"PR-FILTER-OUTSOURCE-TAIL", "委外尾数订单", "outsource_tail_order", PRActionFilter, map[string]any{"outsource_tail_order": true}, 20},
		{"PR-FILTER-REWORK", "异常工单 / 返工单", "rework_order", PRActionFilter, map[string]any{"rework_order": true}, 30},
		{"PR-URGENT-SHORTAGE", "紧急缺料订单", "urgent_shortage", PRActionUrgent, map[string]any{"is_urgent": true, "lt_shortage": true}, 40},
		{"PR-NPI-TRIAL", "NPI试产工单", "npi_trial", PRActionUrgent, map[string]any{"npi_trial": true}, 50},
		{"PR-APPROVE-STANDARD", "常规需求审批", "normal", PRActionApprove, map[string]any{"is_urgent": false, "lt_shortage": false, "tail_order": false, "intercompany_tail_order": false, "outsource_tail_order": false, "rework_order": false, "npi_trial": false}, 90},
	}
	for _, rule := range rules {
		condition, _ := json.Marshal(rule.conditions)
		if _, err := tx.ExecContext(ctx, `INSERT INTO supply_chain_pr_review_rule(name,code,scenario,condition_json,recommended_action,priority,is_active,create_time) VALUES(?,?,?,?,?,?,1,NOW(6)) ON DUPLICATE KEY UPDATE name=VALUES(name),scenario=VALUES(scenario),condition_json=VALUES(condition_json),recommended_action=VALUES(recommended_action),priority=VALUES(priority),is_active=1`, rule.name, rule.code, rule.scenario, condition, rule.action, rule.priority); err != nil {
			return err
		}
	}
	return nil
}
func (s MySQLStore) ListOutsource(ctx context.Context, f ListFilter) ([]OutsourceOrder, error) {
	q := `SELECT o.id,o.code,COALESCE(o.product_id,0),COALESCE(p.name,''),COALESCE(o.supplier_id,0),COALESCE(sp.name,''),COALESCE(o.production_plan_id,0),o.quantity,o.status,o.source_type,COALESCE(o.source_id,0),o.source_code,COALESCE(o.created_by_id,0),o.create_time,o.update_time FROM supply_chain_outsource_issue_order o LEFT JOIN inventory_item p ON p.id=o.product_id LEFT JOIN basedata_supplier sp ON sp.id=o.supplier_id WHERE (?='' OR o.status=?) AND (?='' OR o.code LIKE CONCAT('%',?,'%') OR p.name LIKE CONCAT('%',?,'%') OR sp.name LIKE CONCAT('%',?,'%')) ORDER BY o.update_time DESC,o.id DESC`
	rows, err := s.db.QueryContext(ctx, q, f.Status, f.Status, f.Search, f.Search, f.Search, f.Search)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []OutsourceOrder{}
	for rows.Next() {
		var v OutsourceOrder
		if err = rows.Scan(&v.ID, &v.Code, &v.ProductID, &v.ProductName, &v.SupplierID, &v.SupplierName, &v.ProductionPlanID, &v.Quantity, &v.Status, &v.SourceType, &v.SourceID, &v.SourceCode, &v.CreatedByID, &v.CreateTime, &v.UpdateTime); err != nil {
			return nil, err
		}
		items = append(items, v)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetOutsource(ctx context.Context, id int64) (OutsourceDetail, error) {
	var d OutsourceDetail
	q := `SELECT o.id,o.code,COALESCE(o.product_id,0),COALESCE(p.name,''),COALESCE(o.supplier_id,0),COALESCE(sp.name,''),COALESCE(o.production_plan_id,0),o.quantity,o.status,o.source_type,COALESCE(o.source_id,0),o.source_code,COALESCE(o.created_by_id,0),o.create_time,o.update_time FROM supply_chain_outsource_issue_order o LEFT JOIN inventory_item p ON p.id=o.product_id LEFT JOIN basedata_supplier sp ON sp.id=o.supplier_id WHERE o.id=?`
	if err := s.db.QueryRowContext(ctx, q, id).Scan(&d.Order.ID, &d.Order.Code, &d.Order.ProductID, &d.Order.ProductName, &d.Order.SupplierID, &d.Order.SupplierName, &d.Order.ProductionPlanID, &d.Order.Quantity, &d.Order.Status, &d.Order.SourceType, &d.Order.SourceID, &d.Order.SourceCode, &d.Order.CreatedByID, &d.Order.CreateTime, &d.Order.UpdateTime); err != nil {
		return d, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,issue_order_id,material_name,material_code,specification,required_quantity,available_quantity,issued_quantity,status,remark FROM supply_chain_outsource_issue_item WHERE issue_order_id=? ORDER BY id", id)
	if err != nil {
		return d, err
	}
	defer rows.Close()
	d.Items = []OutsourceItem{}
	for rows.Next() {
		var v OutsourceItem
		if err = rows.Scan(&v.ID, &v.IssueOrderID, &v.MaterialName, &v.MaterialCode, &v.Specification, &v.RequiredQuantity, &v.AvailableQuantity, &v.IssuedQuantity, &v.Status, &v.Remark); err != nil {
			return d, err
		}
		d.Items = append(d.Items, v)
	}
	logs, err := s.db.QueryContext(ctx, "SELECT id,from_status,to_status,message,COALESCE(operator_id,0),create_time FROM supply_chain_outsource_issue_status_log WHERE issue_order_id=? ORDER BY id DESC", id)
	if err != nil {
		return d, err
	}
	defer logs.Close()
	d.Logs = []OutsourceLog{}
	for logs.Next() {
		var v OutsourceLog
		if err = logs.Scan(&v.ID, &v.FromStatus, &v.ToStatus, &v.Message, &v.OperatorID, &v.CreateTime); err != nil {
			return d, err
		}
		d.Logs = append(d.Logs, v)
	}
	d.Summary = outsourceSummary(d.Items)
	return d, logs.Err()
}
func (s MySQLStore) CreateOutsource(ctx context.Context, in OutsourceInput, actor int64) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	code := serial("OIO")
	r, err := tx.ExecContext(ctx, "INSERT INTO supply_chain_outsource_issue_order(code,product_id,supplier_id,production_plan_id,quantity,status,source_type,source_id,source_code,created_by_id,create_time,update_time) VALUES(?,NULLIF(?,0),NULLIF(?,0),NULLIF(?,0),?,'draft',?,NULLIF(?,0),?,NULLIF(?,0),NOW(6),NOW(6))", code, in.ProductID, in.SupplierID, in.ProductionPlanID, in.Quantity, in.SourceType, in.SourceID, in.SourceCode, actor)
	if err != nil {
		return 0, err
	}
	id, _ := r.LastInsertId()
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_outsource_issue_status_log(issue_order_id,from_status,to_status,message,operator_id,create_time) VALUES(?,'','draft','委外发料单已创建',NULLIF(?,0),NOW(6))", id, actor); err != nil {
		return 0, err
	}
	for _, item := range in.Items {
		if err = s.insertOutsourceItem(ctx, tx, id, item); err != nil {
			return 0, err
		}
	}
	return id, tx.Commit()
}
func (s MySQLStore) CheckOutsource(ctx context.Context, id int64, items []OutsourceItem, actor int64) (OutsourceDetail, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return OutsourceDetail{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_outsource_issue_order WHERE id=? FOR UPDATE", id).Scan(&status); err != nil {
		return OutsourceDetail{}, errors.New("委外发料单不存在")
	}
	if status != OutsourceDraft && status != OutsourceShortage && status != OutsourceReady {
		return OutsourceDetail{}, errors.New("当前状态不允许重新执行齐套校验")
	}
	if len(items) == 0 {
		rows, e := tx.QueryContext(ctx, "SELECT material_name,material_code,specification,required_quantity,available_quantity,issued_quantity,status,remark FROM supply_chain_outsource_issue_item WHERE issue_order_id=?", id)
		if e != nil {
			return OutsourceDetail{}, e
		}
		for rows.Next() {
			var v OutsourceItem
			if e = rows.Scan(&v.MaterialName, &v.MaterialCode, &v.Specification, &v.RequiredQuantity, &v.AvailableQuantity, &v.IssuedQuantity, &v.Status, &v.Remark); e != nil {
				rows.Close()
				return OutsourceDetail{}, e
			}
			items = append(items, v)
		}
		rows.Close()
	}
	if len(items) == 0 {
		return OutsourceDetail{}, errors.New("缺少待校验物料")
	}
	if _, err = tx.ExecContext(ctx, "DELETE FROM supply_chain_outsource_issue_item WHERE issue_order_id=?", id); err != nil {
		return OutsourceDetail{}, err
	}
	next := OutsourceReady
	for _, item := range items {
		if item.RequiredQuantity < 0 || item.AvailableQuantity < 0 {
			return OutsourceDetail{}, errors.New("物料数量不能为负")
		}
		if item.AvailableQuantity < item.RequiredQuantity {
			item.Status = "shortage"
			next = OutsourceShortage
		} else if item.Status == "spec_mismatch" {
			next = OutsourceShortage
		} else {
			item.Status = "ready"
		}
		if err = s.insertOutsourceItem(ctx, tx, id, item); err != nil {
			return OutsourceDetail{}, err
		}
	}
	message := "物料齐套，可推进仓库备料"
	if next == OutsourceShortage {
		message = "存在缺料，请采购提前跟进"
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_outsource_issue_order SET status=?,update_time=NOW(6) WHERE id=?", next, id); err != nil {
		return OutsourceDetail{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_outsource_issue_status_log(issue_order_id,from_status,to_status,message,operator_id,create_time) VALUES(?,?,?,?,NULLIF(?,0),NOW(6))", id, status, next, message, actor); err != nil {
		return OutsourceDetail{}, err
	}
	if err = tx.Commit(); err != nil {
		return OutsourceDetail{}, err
	}
	return s.GetOutsource(ctx, id)
}
func (s MySQLStore) UpdateOutsourceStatus(ctx context.Context, id int64, action, message string, actor int64) (OutsourceOrder, error) {
	if alias, ok := map[string]string{"mark_issued": "issue", "notify_pickup": "notify", "close_order": "close"}[action]; ok {
		action = alias
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return OutsourceOrder{}, err
	}
	defer tx.Rollback()
	var old string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_outsource_issue_order WHERE id=? FOR UPDATE", id).Scan(&old); err != nil {
		return OutsourceOrder{}, errors.New("委外发料单不存在")
	}
	next, ok := NextOutsourceStatus(old, action)
	if !ok {
		return OutsourceOrder{}, fmt.Errorf("当前状态 %s 不允许执行该动作", old)
	}
	if strings.TrimSpace(message) == "" {
		message = map[string]string{"start_picking": "开始仓库备料", "issue": "委外物料已发出", "notify": "已通知供应商", "close": "委外发料单已关闭"}[action]
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_outsource_issue_order SET status=?,update_time=NOW(6) WHERE id=?", next, id); err != nil {
		return OutsourceOrder{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_outsource_issue_status_log(issue_order_id,from_status,to_status,message,operator_id,create_time) VALUES(?,?,?,?,NULLIF(?,0),NOW(6))", id, old, next, message, actor); err != nil {
		return OutsourceOrder{}, err
	}
	if err = tx.Commit(); err != nil {
		return OutsourceOrder{}, err
	}
	d, err := s.GetOutsource(ctx, id)
	return d.Order, err
}
func (s MySQLStore) insertOutsourceItem(ctx context.Context, tx *sql.Tx, id int64, v OutsourceItem) error {
	_, err := tx.ExecContext(ctx, "INSERT INTO supply_chain_outsource_issue_item(issue_order_id,material_name,material_code,specification,required_quantity,available_quantity,issued_quantity,status,remark) VALUES(?,?,?,?,?,?,?,?,?)", id, v.MaterialName, v.MaterialCode, v.Specification, v.RequiredQuantity, v.AvailableQuantity, v.IssuedQuantity, v.Status, v.Remark)
	return err
}

func (s MySQLStore) ListPR(ctx context.Context, f ListFilter) ([]PRTask, error) {
	q := `SELECT id,code,title,source_type,source_code,COALESCE(source_id,0),is_abnormal,recommended_action,evidence,status,COALESCE(created_by_id,0),COALESCE(reviewer_id,0),create_time,update_time FROM supply_chain_pr_review_task WHERE (?='' OR status=?) AND (?='' OR code LIKE CONCAT('%',?,'%') OR title LIKE CONCAT('%',?,'%') OR source_code LIKE CONCAT('%',?,'%')) AND (?<> '1' OR is_abnormal=1) AND (?<> '0' OR is_abnormal=0) ORDER BY update_time DESC,id DESC`
	rows, err := s.db.QueryContext(ctx, q, f.Status, f.Status, f.Search, f.Search, f.Search, f.Search, f.Abnormal, f.Abnormal)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []PRTask{}
	for rows.Next() {
		v, err := scanPR(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, v)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetPR(ctx context.Context, id int64) (PRDetail, error) {
	d := PRDetail{Rules: []PRRule{}, Evidence: []PREvidence{}}
	v, err := scanPR(s.db.QueryRowContext(ctx, "SELECT id,code,title,source_type,source_code,COALESCE(source_id,0),is_abnormal,recommended_action,evidence,status,COALESCE(created_by_id,0),COALESCE(reviewer_id,0),create_time,update_time FROM supply_chain_pr_review_task WHERE id=?", id))
	if err != nil {
		return d, err
	}
	d.Task = v
	rows, err := s.db.QueryContext(ctx, "SELECT r.id,r.name,r.code,r.condition_json,r.recommended_action,r.priority,r.is_active FROM supply_chain_pr_review_task_rule tr JOIN supply_chain_pr_review_rule r ON r.id=tr.rule_id WHERE tr.task_id=? ORDER BY r.priority,r.code", id)
	if err != nil {
		return d, err
	}
	defer rows.Close()
	for rows.Next() {
		var r PRRule
		var raw []byte
		if err = rows.Scan(&r.ID, &r.Name, &r.Code, &raw, &r.RecommendedAction, &r.Priority, &r.Active); err != nil {
			return d, err
		}
		_ = json.Unmarshal(raw, &r.Condition)
		d.Rules = append(d.Rules, r)
	}
	evidence, err := s.db.QueryContext(ctx, "SELECT id,label,value,COALESCE(rule_id,0) FROM supply_chain_pr_review_evidence WHERE review_task_id=? ORDER BY id", id)
	if err != nil {
		return d, err
	}
	defer evidence.Close()
	for evidence.Next() {
		var e PREvidence
		if err = evidence.Scan(&e.ID, &e.Label, &e.Value, &e.RuleID); err != nil {
			return d, err
		}
		d.Evidence = append(d.Evidence, e)
	}
	return d, evidence.Err()
}
func (s MySQLStore) CreatePR(ctx context.Context, in PRInput, actor int64) (int64, error) {
	r, err := s.db.ExecContext(ctx, "INSERT INTO supply_chain_pr_review_task(code,title,source_type,source_code,source_id,is_abnormal,recommended_action,evidence,status,created_by_id,create_time,update_time) VALUES(?,?,?,?,NULLIF(?,0),0,'',JSON_OBJECT(),'pending',NULLIF(?,0),NOW(6),NOW(6))", serial("PRR"), in.Title, in.SourceType, in.SourceCode, in.SourceID, actor)
	if err != nil {
		return 0, err
	}
	return r.LastInsertId()
}
func (s MySQLStore) EvaluatePR(ctx context.Context, id int64, in PRPayload, actor int64) (PRTask, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return PRTask{}, err
	}
	defer tx.Rollback()
	var old string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_pr_review_task WHERE id=? FOR UPDATE", id).Scan(&old); err != nil {
		return PRTask{}, errors.New("PR审核任务不存在")
	}
	if old == PRDone || old == PRRejected {
		return PRTask{}, errors.New("当前任务已处理，不能重复识别")
	}
	rules, err := s.activeRules(ctx, tx)
	if err != nil {
		return PRTask{}, err
	}
	result := EvaluatePRPayload(in.Payload, rules)
	raw, _ := json.Marshal(result.Evidence)
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_pr_review_task SET is_abnormal=?,recommended_action=?,evidence=?,status=?,update_time=NOW(6) WHERE id=?", result.IsAbnormal, result.RecommendedAction, raw, result.Status, id); err != nil {
		return PRTask{}, err
	}
	if _, err = tx.ExecContext(ctx, "DELETE FROM supply_chain_pr_review_task_rule WHERE task_id=?", id); err != nil {
		return PRTask{}, err
	}
	if _, err = tx.ExecContext(ctx, "DELETE FROM supply_chain_pr_review_evidence WHERE review_task_id=?", id); err != nil {
		return PRTask{}, err
	}
	for _, rule := range result.MatchedRules {
		if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_pr_review_task_rule(task_id,rule_id) VALUES(?,?)", id, rule.ID); err != nil {
			return PRTask{}, err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_pr_review_evidence(review_task_id,rule_id,label,value,create_time) VALUES(?,?,?, ?,NOW(6))", id, rule.ID, "命中规则 "+rule.Code, rule.Name); err != nil {
			return PRTask{}, err
		}
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_pr_review_evidence(review_task_id,rule_id,label,value,create_time) VALUES(?,NULL,'建议动作',?,NOW(6))", id, result.RecommendedAction); err != nil {
		return PRTask{}, err
	}
	if err = tx.Commit(); err != nil {
		return PRTask{}, err
	}
	d, err := s.GetPR(ctx, id)
	return d.Task, err
}
func (s MySQLStore) ApprovePR(ctx context.Context, id int64, note string, actor int64) (PRTask, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return PRTask{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_pr_review_task WHERE id=? FOR UPDATE", id).Scan(&status); err != nil {
		return PRTask{}, errors.New("PR审核任务不存在")
	}
	if status == PRDone || status == PRRejected {
		return PRTask{}, errors.New("当前任务已处理，不能重复审批")
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_pr_review_task SET status='done',reviewer_id=NULLIF(?,0),recommended_action=IF(recommended_action='', 'approve',recommended_action),update_time=NOW(6) WHERE id=?", actor, id); err != nil {
		return PRTask{}, err
	}
	if strings.TrimSpace(note) != "" {
		if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_pr_review_evidence(review_task_id,label,value,create_time) VALUES(?, '审批备注', ?,NOW(6))", id, note); err != nil {
			return PRTask{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return PRTask{}, err
	}
	d, err := s.GetPR(ctx, id)
	return d.Task, err
}
func (s MySQLStore) BatchApprovePR(ctx context.Context, ids []int64, note string, actor int64) ([]PRTask, error) {
	result := make([]PRTask, 0, len(ids))
	for _, id := range ids {
		item, err := s.ApprovePR(ctx, id, note, actor)
		if err != nil {
			return nil, err
		}
		result = append(result, item)
	}
	return result, nil
}

func (s MySQLStore) ListPrice(ctx context.Context, f ListFilter) ([]PriceReviewOrder, error) {
	q := `SELECT o.id,o.code,COALESCE(o.purchase_order_id,0),COALESCE(o.inventory_item_id,0),COALESCE(i.name,''),COALESCE(o.supplier_id,0),COALESCE(sp.name,''),o.quoted_price,o.status,o.ai_summary,o.source_type,COALESCE(o.source_id,0),o.source_code,o.create_time,o.update_time FROM supply_chain_price_review_order o LEFT JOIN inventory_item i ON i.id=o.inventory_item_id LEFT JOIN basedata_supplier sp ON sp.id=o.supplier_id WHERE (?='' OR o.status=?) AND (?='' OR o.code LIKE CONCAT('%',?,'%')) ORDER BY o.update_time DESC,o.id DESC`
	rows, err := s.db.QueryContext(ctx, q, f.Status, f.Status, f.Search, f.Search)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []PriceReviewOrder{}
	for rows.Next() {
		v, err := scanPrice(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, v)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetPrice(ctx context.Context, id int64) (PriceReviewDetail, error) {
	d := PriceReviewDetail{Documents: []PriceDocument{}, Components: []PriceComponent{}, Conclusion: PriceConclusion{Result: "pending", RiskLevel: RiskUnknown}}
	v, err := scanPrice(s.db.QueryRowContext(ctx, "SELECT o.id,o.code,COALESCE(o.purchase_order_id,0),COALESCE(o.inventory_item_id,0),COALESCE(i.name,''),COALESCE(o.supplier_id,0),COALESCE(sp.name,''),o.quoted_price,o.status,o.ai_summary,o.source_type,COALESCE(o.source_id,0),o.source_code,o.create_time,o.update_time FROM supply_chain_price_review_order o LEFT JOIN inventory_item i ON i.id=o.inventory_item_id LEFT JOIN basedata_supplier sp ON sp.id=o.supplier_id WHERE o.id=?", id))
	if err != nil {
		return d, err
	}
	d.Order = v
	docs, err := s.db.QueryContext(ctx, "SELECT id,file_name,file_path,raw_text,parsed_payload FROM supply_chain_price_review_document WHERE review_order_id=? ORDER BY id DESC", id)
	if err != nil {
		return d, err
	}
	defer docs.Close()
	for docs.Next() {
		var x PriceDocument
		var raw []byte
		if err = docs.Scan(&x.ID, &x.FileName, &x.FilePath, &x.RawText, &raw); err != nil {
			return d, err
		}
		_ = json.Unmarshal(raw, &x.ParsedPayload)
		if x.ParsedPayload == nil {
			x.ParsedPayload = map[string]float64{}
		}
		d.Documents = append(d.Documents, x)
	}
	components, err := s.db.QueryContext(ctx, "SELECT id,component_type,component_name,amount,reference_amount,is_abnormal,remark FROM supply_chain_price_review_component WHERE review_order_id=? ORDER BY id", id)
	if err != nil {
		return d, err
	}
	defer components.Close()
	for components.Next() {
		var x PriceComponent
		if err = components.Scan(&x.ID, &x.ComponentType, &x.ComponentName, &x.Amount, &x.ReferenceAmount, &x.IsAbnormal, &x.Remark); err != nil {
			return d, err
		}
		d.Components = append(d.Components, x)
	}
	var abnormal, neg []byte
	err = s.db.QueryRowContext(ctx, "SELECT result,risk_level,summary,abnormal_items,negotiation_points FROM supply_chain_price_review_conclusion WHERE review_order_id=?", id).Scan(&d.Conclusion.Result, &d.Conclusion.RiskLevel, &d.Conclusion.Summary, &abnormal, &neg)
	if err == nil {
		_ = json.Unmarshal(abnormal, &d.Conclusion.AbnormalItems)
		_ = json.Unmarshal(neg, &d.Conclusion.NegotiationPoints)
	} else if err != sql.ErrNoRows {
		return d, err
	}
	return d, nil
}
func (s MySQLStore) CreatePrice(ctx context.Context, in PriceReviewInput, actor int64) (int64, error) {
	r, err := s.db.ExecContext(ctx, "INSERT INTO supply_chain_price_review_order(code,purchase_order_id,inventory_item_id,supplier_id,quoted_price,status,ai_summary,source_type,source_id,source_code,created_by_id,create_time,update_time) VALUES(?,NULLIF(?,0),NULLIF(?,0),NULLIF(?,0),?,'draft','',?,NULLIF(?,0),?,NULLIF(?,0),NOW(6),NOW(6))", serial("PRC"), in.PurchaseOrderID, in.InventoryItemID, in.SupplierID, in.QuotedPrice, in.SourceType, in.SourceID, in.SourceCode, actor)
	if err != nil {
		return 0, err
	}
	return r.LastInsertId()
}
func (s MySQLStore) ParsePriceDocument(ctx context.Context, id int64, in PriceDocumentInput, actor int64) (PriceReviewDetail, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return PriceReviewDetail{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_price_review_order WHERE id=? FOR UPDATE", id).Scan(&status); err != nil {
		return PriceReviewDetail{}, errors.New("单价复核单不存在")
	}
	if status == PriceApproved {
		return PriceReviewDetail{}, errors.New("已通过的复核单不可重新解析")
	}
	parsed := ParsePriceText(in.RawText)
	raw, _ := json.Marshal(parsed)
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_price_review_document(review_order_id,file_name,file_path,raw_text,parsed_payload,create_time) VALUES(?,?,?,?,?,NOW(6))", id, in.FileName, in.FilePath, in.RawText, raw); err != nil {
		return PriceReviewDetail{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_price_review_order SET status='reviewing',ai_summary='规则解析已完成，等待单价复核',update_time=NOW(6) WHERE id=?", id); err != nil {
		return PriceReviewDetail{}, err
	}
	if err = tx.Commit(); err != nil {
		return PriceReviewDetail{}, err
	}
	return s.GetPrice(ctx, id)
}
func (s MySQLStore) AnalyzePrice(ctx context.Context, id int64, in PriceAnalysisInput, actor int64) (PriceReviewDetail, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return PriceReviewDetail{}, err
	}
	defer tx.Rollback()
	var quoted float64
	if err = tx.QueryRowContext(ctx, "SELECT quoted_price FROM supply_chain_price_review_order WHERE id=? FOR UPDATE", id).Scan(&quoted); err != nil {
		return PriceReviewDetail{}, errors.New("单价复核单不存在")
	}
	if len(in.Components) == 0 {
		rows, e := tx.QueryContext(ctx, "SELECT component_type,component_name,amount,reference_amount,is_abnormal,remark FROM supply_chain_price_review_component WHERE review_order_id=?", id)
		if e != nil {
			return PriceReviewDetail{}, e
		}
		for rows.Next() {
			var c PriceComponent
			if e = rows.Scan(&c.ComponentType, &c.ComponentName, &c.Amount, &c.ReferenceAmount, &c.IsAbnormal, &c.Remark); e != nil {
				rows.Close()
				return PriceReviewDetail{}, e
			}
			in.Components = append(in.Components, c)
		}
		rows.Close()
	} else {
		if _, err = tx.ExecContext(ctx, "DELETE FROM supply_chain_price_review_component WHERE review_order_id=?", id); err != nil {
			return PriceReviewDetail{}, err
		}
		for _, c := range in.Components {
			c.IsAbnormal = c.ReferenceAmount > 0 && c.Amount > c.ReferenceAmount*(1+in.ToleranceRate)
			if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_price_review_component(review_order_id,component_type,component_name,amount,reference_amount,is_abnormal,remark) VALUES(?,?,?,?,?,?,?)", id, c.ComponentType, c.ComponentName, c.Amount, c.ReferenceAmount, c.IsAbnormal, c.Remark); err != nil {
				return PriceReviewDetail{}, err
			}
		}
	}
	conclusion := BuildPriceConclusion(quoted, in.Components, in.HistoricalPrices, in.MarketPrice, in.TargetPrice, in.ToleranceRate)
	a, _ := json.Marshal(conclusion.AbnormalItems)
	n, _ := json.Marshal(conclusion.NegotiationPoints)
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_price_review_conclusion(review_order_id,result,risk_level,summary,abnormal_items,negotiation_points,reviewer_id,create_time,update_time) VALUES(?,?,?,?,?,?,NULLIF(?,0),NOW(6),NOW(6)) ON DUPLICATE KEY UPDATE result=VALUES(result),risk_level=VALUES(risk_level),summary=VALUES(summary),abnormal_items=VALUES(abnormal_items),negotiation_points=VALUES(negotiation_points),reviewer_id=VALUES(reviewer_id),update_time=NOW(6)", id, conclusion.Result, conclusion.RiskLevel, conclusion.Summary, a, n, actor); err != nil {
		return PriceReviewDetail{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_price_review_order SET status=?,ai_summary=?,update_time=NOW(6) WHERE id=?", conclusion.Result, conclusion.Summary, id); err != nil {
		return PriceReviewDetail{}, err
	}
	if err = tx.Commit(); err != nil {
		return PriceReviewDetail{}, err
	}
	return s.GetPrice(ctx, id)
}

func (s MySQLStore) ListSamples(ctx context.Context, f ListFilter) ([]SampleRequest, error) {
	q := `SELECT id,code,material_name,specification,COALESCE(supplier_id,0),COALESCE(engineer_id,0),required_date,quantity,status,remark,source_type,COALESCE(source_id,0),source_code,create_time,update_time FROM supply_chain_sample_request WHERE (?='' OR status=?) AND (?='' OR code LIKE CONCAT('%',?,'%') OR material_name LIKE CONCAT('%',?,'%')) ORDER BY update_time DESC,id DESC`
	rows, err := s.db.QueryContext(ctx, q, f.Status, f.Status, f.Search, f.Search, f.Search)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []SampleRequest{}
	for rows.Next() {
		v, err := scanSample(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, v)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetSample(ctx context.Context, id int64) (SampleDetail, error) {
	d := SampleDetail{}
	v, err := scanSample(s.db.QueryRowContext(ctx, "SELECT id,code,material_name,specification,COALESCE(supplier_id,0),COALESCE(engineer_id,0),required_date,quantity,status,remark,source_type,COALESCE(source_id,0),source_code,create_time,update_time FROM supply_chain_sample_request WHERE id=?", id))
	if err != nil {
		return d, err
	}
	d.Request = v
	var r SampleReceipt
	var reminded sql.NullTime
	err = s.db.QueryRowContext(ctx, "SELECT id,received_quantity,received_at,location,photo_path,COALESCE(receiver_id,0),reminder_count,pickup_reminded_at FROM supply_chain_sample_receipt WHERE sample_request_id=?", id).Scan(&r.ID, &r.ReceivedQuantity, &r.ReceivedAt, &r.Location, &r.PhotoPath, &r.ReceiverID, &r.ReminderCount, &reminded)
	if err == nil {
		if reminded.Valid {
			r.PickupRemindedAt = &reminded.Time
		}
		d.Receipt = &r
	} else if err != sql.ErrNoRows {
		return d, err
	}
	var p SamplePickup
	var picked sql.NullTime
	err = s.db.QueryRowContext(ctx, "SELECT id,COALESCE(picked_by_id,0),picked_at,is_overdue,note FROM supply_chain_sample_pickup_record WHERE sample_request_id=?", id).Scan(&p.ID, &p.PickedByID, &picked, &p.IsOverdue, &p.Note)
	if err == nil {
		if picked.Valid {
			p.PickedAt = &picked.Time
		}
		d.Pickup = &p
	} else if err != sql.ErrNoRows {
		return d, err
	}
	return d, nil
}
func (s MySQLStore) CreateSample(ctx context.Context, in SampleInput, actor int64) (int64, error) {
	r, err := s.db.ExecContext(ctx, "INSERT INTO supply_chain_sample_request(code,material_name,specification,supplier_id,engineer_id,requested_by_id,required_date,quantity,status,remark,source_type,source_id,source_code,create_time,update_time) VALUES(?,?,?,NULLIF(?,0),NULLIF(?,0),NULLIF(?,0),?,?,'ordered',?,?,NULLIF(?,0),?,NOW(6),NOW(6))", serial("SMP"), in.MaterialName, in.Specification, in.SupplierID, in.EngineerID, actor, in.RequiredDate, in.Quantity, in.Remark, in.SourceType, in.SourceID, in.SourceCode)
	if err != nil {
		return 0, err
	}
	return r.LastInsertId()
}
func (s MySQLStore) ReceiveSample(ctx context.Context, id int64, in SampleReceiptInput, actor int64) (SampleDetail, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return SampleDetail{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM supply_chain_sample_request WHERE id=? FOR UPDATE", id).Scan(&status); err != nil {
		return SampleDetail{}, errors.New("打样申请不存在")
	}
	if status != SampleDraft && status != SampleOrdered {
		return SampleDetail{}, errors.New("当前状态不允许登记到货")
	}
	at := time.Now()
	if in.ReceivedAt != nil {
		at = *in.ReceivedAt
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_sample_receipt(sample_request_id,received_quantity,received_at,location,photo_path,receiver_id,reminder_count,create_time) VALUES(?,?,?,?,?,NULLIF(?,0),0,NOW(6)) ON DUPLICATE KEY UPDATE received_quantity=VALUES(received_quantity),received_at=VALUES(received_at),location=VALUES(location),photo_path=VALUES(photo_path),receiver_id=VALUES(receiver_id)", id, in.ReceivedQuantity, at, in.Location, in.PhotoPath, actor); err != nil {
		return SampleDetail{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_sample_request SET status='pickup_pending',update_time=NOW(6) WHERE id=?", id); err != nil {
		return SampleDetail{}, err
	}
	if err = tx.Commit(); err != nil {
		return SampleDetail{}, err
	}
	return s.GetSample(ctx, id)
}
func (s MySQLStore) PickupSample(ctx context.Context, id int64, in SamplePickupInput, actor int64) (SampleDetail, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return SampleDetail{}, err
	}
	defer tx.Rollback()
	var status string
	var received time.Time
	if err = tx.QueryRowContext(ctx, "SELECT r.status,COALESCE(x.received_at,NOW(6)) FROM supply_chain_sample_request r LEFT JOIN supply_chain_sample_receipt x ON x.sample_request_id=r.id WHERE r.id=? FOR UPDATE", id).Scan(&status, &received); err != nil {
		return SampleDetail{}, errors.New("打样申请不存在")
	}
	if status != SamplePickupPending {
		return SampleDetail{}, errors.New("当前状态不允许领样")
	}
	at := time.Now()
	if in.PickedAt != nil {
		at = *in.PickedAt
	}
	overdue := at.Sub(received) > 24*time.Hour
	if _, err = tx.ExecContext(ctx, "INSERT INTO supply_chain_sample_pickup_record(sample_request_id,picked_by_id,picked_at,is_overdue,note,create_time) VALUES(?,NULLIF(?,0),?,?,?,NOW(6)) ON DUPLICATE KEY UPDATE picked_by_id=VALUES(picked_by_id),picked_at=VALUES(picked_at),is_overdue=VALUES(is_overdue),note=VALUES(note)", id, actor, at, overdue, in.Note); err != nil {
		return SampleDetail{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE supply_chain_sample_request SET status='picked_up',update_time=NOW(6) WHERE id=?", id); err != nil {
		return SampleDetail{}, err
	}
	if err = tx.Commit(); err != nil {
		return SampleDetail{}, err
	}
	return s.GetSample(ctx, id)
}
func (s MySQLStore) RemindSample(ctx context.Context, id int64, actor int64) (SampleDetail, error) {
	r, err := s.db.ExecContext(ctx, "UPDATE supply_chain_sample_receipt x JOIN supply_chain_sample_request s ON s.id=x.sample_request_id SET x.reminder_count=x.reminder_count+1,x.pickup_reminded_at=NOW(6) WHERE x.sample_request_id=? AND s.status='pickup_pending'", id)
	if err != nil {
		return SampleDetail{}, err
	}
	n, _ := r.RowsAffected()
	if n == 0 {
		return SampleDetail{}, errors.New("当前样品无需提醒")
	}
	d, err := s.GetSample(ctx, id)
	if err == nil && d.Receipt != nil {
		d.Reminder = fmt.Sprintf("样品待领提醒已生成，第 %d 次提醒", d.Receipt.ReminderCount)
	}
	return d, err
}

func (s MySQLStore) activeRules(ctx context.Context, tx *sql.Tx) ([]PRRule, error) {
	rows, err := tx.QueryContext(ctx, "SELECT id,name,code,condition_json,recommended_action,priority,is_active FROM supply_chain_pr_review_rule WHERE is_active=1 ORDER BY priority,code")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []PRRule{}
	for rows.Next() {
		var v PRRule
		var raw []byte
		if err = rows.Scan(&v.ID, &v.Name, &v.Code, &raw, &v.RecommendedAction, &v.Priority, &v.Active); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(raw, &v.Condition)
		if v.Condition == nil {
			v.Condition = map[string]any{}
		}
		items = append(items, v)
	}
	return items, rows.Err()
}

type scanner interface{ Scan(...any) error }

func scanPR(row scanner) (PRTask, error) {
	var v PRTask
	var raw []byte
	err := row.Scan(&v.ID, &v.Code, &v.Title, &v.SourceType, &v.SourceCode, &v.SourceID, &v.IsAbnormal, &v.RecommendedAction, &raw, &v.Status, &v.CreatedByID, &v.ReviewerID, &v.CreateTime, &v.UpdateTime)
	_ = json.Unmarshal(raw, &v.Evidence)
	if v.Evidence == nil {
		v.Evidence = map[string]any{}
	}
	return v, err
}
func scanPrice(row scanner) (PriceReviewOrder, error) {
	var v PriceReviewOrder
	err := row.Scan(&v.ID, &v.Code, &v.PurchaseOrderID, &v.InventoryItemID, &v.InventoryItemName, &v.SupplierID, &v.SupplierName, &v.QuotedPrice, &v.Status, &v.AISummary, &v.SourceType, &v.SourceID, &v.SourceCode, &v.CreateTime, &v.UpdateTime)
	return v, err
}
func scanSample(row scanner) (SampleRequest, error) {
	var v SampleRequest
	err := row.Scan(&v.ID, &v.Code, &v.MaterialName, &v.Specification, &v.SupplierID, &v.EngineerID, &v.RequiredDate, &v.Quantity, &v.Status, &v.Remark, &v.SourceType, &v.SourceID, &v.SourceCode, &v.CreateTime, &v.UpdateTime)
	return v, err
}
func serial(prefix string) string { return fmt.Sprintf("%s-%d", prefix, time.Now().UnixNano()) }
func outsourceSummary(items []OutsourceItem) string {
	shortage := 0
	for _, item := range items {
		if item.Status == "shortage" || item.Status == "spec_mismatch" {
			shortage++
		}
	}
	if shortage > 0 {
		return fmt.Sprintf("%d 项物料存在缺口或规格异常", shortage)
	}
	return "物料齐套，可推进仓库备料"
}

var _ Store = MySQLStore{}
