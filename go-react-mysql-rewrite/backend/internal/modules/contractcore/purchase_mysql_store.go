package contractcore

import (
	"context"
	"database/sql"
	"sort"
	"strings"
	"time"
)

func (s MySQLStore) ListPurchases(ctx context.Context, filter PurchaseFilter) ([]Purchase, int, error) {
	where, args := " WHERE p.delete_time IS NULL", []any{}
	if filter.Search != "" {
		where += " AND (p.code LIKE ? OR p.name LIKE ? OR c.title LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term, term)
	}
	if filter.Status >= 0 {
		where += " AND p.check_status=?"
		args = append(args, filter.Status)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM contract_purchase p LEFT JOIN mimu_contract_cate c ON c.id=p.cate_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, purchaseSelect+where+" ORDER BY p.create_time DESC,p.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Purchase{}
	for rows.Next() {
		item, err := scanPurchase(rows)
		if err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) GetPurchase(ctx context.Context, id int64) (Purchase, error) {
	item, err := scanPurchase(s.db.QueryRowContext(ctx, purchaseSelect+" WHERE p.id=? AND p.delete_time IS NULL", id))
	if err == sql.ErrNoRows {
		return Purchase{}, ErrNotFound
	}
	return item, err
}

func (s MySQLStore) CreatePurchase(ctx context.Context, input PurchaseInput) (Purchase, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO contract_purchase (name,code,cate_id,project_id,types,amount,sign_time,start_time,end_time,admin_id,prepared_uid,sign_uid,keeper_uid,share_ids,check_status,check_uids,check_history_uids,file_ids,remark,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.CategoryID, nullableID(input.ProjectID), input.Types, input.Amount, input.SignTime, input.StartTime, input.EndTime, nullableID(input.AdminID), nullableID(input.PreparedUID), nullableID(input.SignUID), nullableID(input.KeeperUID), input.ShareIDs, input.CheckStatus, input.CheckUIDs, input.CheckHistoryUIDs, input.FileIDs, input.Remark)
	if err != nil {
		return Purchase{}, err
	}
	id, err := result.LastInsertId()
	return Purchase{ID: id, Name: input.Name, Code: input.Code}, err
}

func (s MySQLStore) UpdatePurchase(ctx context.Context, id int64, input PurchaseInput) error {
	result, err := s.db.ExecContext(ctx, "UPDATE contract_purchase SET name=?,code=?,cate_id=?,project_id=?,types=?,amount=?,sign_time=?,start_time=?,end_time=?,admin_id=?,prepared_uid=?,sign_uid=?,keeper_uid=?,share_ids=?,check_status=?,check_uids=?,check_history_uids=?,file_ids=?,remark=?,update_time=NOW(6) WHERE id=? AND delete_time IS NULL", input.Name, input.Code, input.CategoryID, nullableID(input.ProjectID), input.Types, input.Amount, input.SignTime, input.StartTime, input.EndTime, nullableID(input.AdminID), nullableID(input.PreparedUID), nullableID(input.SignUID), nullableID(input.KeeperUID), input.ShareIDs, input.CheckStatus, input.CheckUIDs, input.CheckHistoryUIDs, input.FileIDs, input.Remark, id)
	return contractAffected(result, err)
}

func (s MySQLStore) PatchPurchase(ctx context.Context, id int64, patch PurchasePatch) error {
	fields := make([]string, 0, len(patch.Fields))
	for field := range patch.Fields {
		fields = append(fields, field)
	}
	sort.Strings(fields)
	assignments, args := make([]string, 0, len(fields)+1), make([]any, 0, len(fields)+1)
	for _, field := range fields {
		assignments, args = append(assignments, field+"=?"), append(args, patch.Fields[field])
	}
	args = append(args, id)
	result, err := s.db.ExecContext(ctx, "UPDATE contract_purchase SET "+strings.Join(assignments, ",")+",update_time=NOW(6) WHERE id=? AND delete_time IS NULL", args...)
	return contractAffected(result, err)
}

func (s MySQLStore) DeletePurchase(ctx context.Context, ids []int64) error {
	placeholders, args := make([]string, 0, len(ids)), make([]any, 0, len(ids))
	for _, id := range ids {
		placeholders, args = append(placeholders, "?"), append(args, id)
	}
	result, err := s.db.ExecContext(ctx, "UPDATE contract_purchase SET delete_time=NOW(6),update_time=NOW(6) WHERE delete_time IS NULL AND id IN ("+strings.Join(placeholders, ",")+")", args...)
	return contractAffected(result, err)
}

func (s MySQLStore) TransitionPurchase(ctx context.Context, action ContractAction) error {
	queries := map[string]string{
		"approval_submit":  "UPDATE contract_purchase SET check_status=1,check_history_uids='',update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND check_status IN (0,3,4)",
		"approval_approve": "UPDATE contract_purchase SET check_status=2,update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND check_status=1",
		"approval_reject":  "UPDATE contract_purchase SET check_status=3,check_history_uids=CONCAT_WS(',',NULLIF(check_history_uids,''),?),update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND check_status=1",
		"approval_revoke":  "UPDATE contract_purchase SET check_status=4,update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND check_status=1",
	}
	query, ok := queries[action.Kind]
	if !ok {
		return ErrNotFound
	}
	args := []any{action.ID}
	if action.Kind == "approval_reject" {
		args = []any{action.ActorID, action.ID}
	}
	result, err := s.db.ExecContext(ctx, query, args...)
	return contractAffected(result, err)
}

func nullableID(value int64) any {
	if value < 1 {
		return nil
	}
	return value
}

type purchaseScanner interface{ Scan(...any) error }

func scanPurchase(row purchaseScanner) (Purchase, error) {
	var item Purchase
	err := row.Scan(&item.ID, &item.Name, &item.Code, &item.CategoryID, &item.Category, &item.ProjectID, &item.ProjectName, &item.Types, &item.Amount, &item.CheckStatus, &item.ApprovalID, &item.SignTime, &item.StartTime, &item.EndTime, &item.Remark, &item.CreateTime)
	return item, err
}

const purchaseSelect = "SELECT p.id,p.name,p.code,p.cate_id,COALESCE(c.title,''),COALESCE(p.project_id,0),COALESCE(pr.name,''),p.types,CAST(p.amount AS CHAR),p.check_status,COALESCE(p.approval_id,0),DATE_FORMAT(p.sign_time,'%Y-%m-%d'),DATE_FORMAT(p.start_time,'%Y-%m-%d'),DATE_FORMAT(p.end_time,'%Y-%m-%d'),p.remark,DATE_FORMAT(p.create_time,'%Y-%m-%d %H:%i:%s') FROM contract_purchase p LEFT JOIN mimu_contract_cate c ON c.id=p.cate_id LEFT JOIN project pr ON pr.id=p.project_id"

var _ PurchaseStore = MySQLStore{}
var _ PurchasePatchStore = MySQLStore{}
var _ = time.Time{}
