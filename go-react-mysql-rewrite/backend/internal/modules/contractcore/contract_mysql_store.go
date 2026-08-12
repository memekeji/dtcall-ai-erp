package contractcore

import (
	"context"
	"database/sql"
	"encoding/json"
	"sort"
	"strings"
	"time"
)

func (s MySQLStore) ListContracts(ctx context.Context, filter ContractFilter) ([]Contract, int, error) {
	where, args := " WHERE delete_time=0", []any{}
	if filter.Search != "" {
		where += " AND (code LIKE ? OR name LIKE ? OR customer LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term, term)
	}
	if filter.Status >= 0 {
		where += " AND check_status=?"
		args = append(args, filter.Status)
	}
	switch filter.Lifecycle {
	case "archive":
		where += " AND archive_time>0"
	case "terminate":
		where += " AND stop_time>0"
	case "cancel":
		where += " AND void_time>0"
	default:
		where += " AND archive_time=0 AND stop_time=0 AND void_time=0"
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_contract"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, contractSelect+where+" ORDER BY create_time DESC,id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Contract{}
	for rows.Next() {
		var item Contract
		if err := rows.Scan(&item.ID, &item.Code, &item.Name, &item.CustomerID, &item.Customer, &item.CategoryID, &item.Types, &item.Cost, &item.SignTime, &item.StartTime, &item.EndTime, &item.TaxIncluded, &item.Tax, &item.Content, &item.Remark, &item.CheckStatus, &item.ArchiveTime, &item.StopTime, &item.VoidTime, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreateContract(ctx context.Context, input ContractInput) (Contract, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO mimu_contract (code,name,cate_id,types,customer_id,customer,start_time,end_time,sign_time,cost,content,is_tax,tax,remark,create_time,update_time,delete_time,check_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6),0,0)", input.Code, input.Name, input.CategoryID, input.Types, input.CustomerID, input.Customer, input.StartTime, input.EndTime, input.SignTime, input.Cost, input.Content, input.TaxIncluded, input.Tax, input.Remark)
	if err != nil {
		return Contract{}, err
	}
	id, err := result.LastInsertId()
	return Contract{ID: id, Code: input.Code, Name: input.Name}, err
}

func (s MySQLStore) UpdateContract(ctx context.Context, id int64, input ContractInput) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_contract SET code=?,name=?,cate_id=?,types=?,customer_id=?,customer=?,start_time=?,end_time=?,sign_time=?,cost=?,content=?,is_tax=?,tax=?,remark=?,update_time=NOW(6) WHERE id=? AND delete_time=0", input.Code, input.Name, input.CategoryID, input.Types, input.CustomerID, input.Customer, input.StartTime, input.EndTime, input.SignTime, input.Cost, input.Content, input.TaxIncluded, input.Tax, input.Remark, id)
	return contractAffected(result, err)
}

func (s MySQLStore) PatchContract(ctx context.Context, id int64, patch ContractPatch) error {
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
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_contract SET "+strings.Join(assignments, ",")+",update_time=NOW(6) WHERE id=? AND delete_time=0", args...)
	return contractAffected(result, err)
}

func (s MySQLStore) DeleteContract(ctx context.Context, ids []int64) error {
	placeholders, args := make([]string, 0, len(ids)), make([]any, 0, len(ids))
	for _, id := range ids {
		placeholders, args = append(placeholders, "?"), append(args, id)
	}
	args = append([]any{time.Now().Unix()}, args...)
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_contract SET delete_time=?,update_time=NOW(6) WHERE delete_time=0 AND id IN ("+strings.Join(placeholders, ",")+")", args...)
	return contractAffected(result, err)
}

func (s MySQLStore) TransitionContract(ctx context.Context, action ContractAction) error {
	var query string
	var args []any
	switch action.Kind {
	case "archive":
		query, args = "UPDATE mimu_contract SET archive_time=UNIX_TIMESTAMP(),archive_uid=?,update_time=NOW(6) WHERE id=? AND delete_time=0", []any{action.ActorID, action.ID}
	case "unarchive":
		query, args = "UPDATE mimu_contract SET archive_time=0,archive_uid=0,update_time=NOW(6) WHERE id=? AND delete_time=0", []any{action.ID}
	case "terminate":
		query, args = "UPDATE mimu_contract SET stop_time=UNIX_TIMESTAMP(),stop_uid=?,stop_remark=?,update_time=NOW(6) WHERE id=? AND delete_time=0 AND stop_time=0", []any{action.ActorID, action.Remark, action.ID}
	case "cancel":
		query, args = "UPDATE mimu_contract SET void_time=UNIX_TIMESTAMP(),void_uid=?,void_remark=?,update_time=NOW(6) WHERE id=? AND delete_time=0 AND void_time=0", []any{action.ActorID, action.Remark, action.ID}
	case "approval_submit":
		query, args = "UPDATE mimu_contract SET check_status=1,check_last_uid=?,check_history_uids='',check_time=0,update_time=NOW(6) WHERE id=? AND delete_time=0 AND check_status IN (0,3,4)", []any{action.ActorID, action.ID}
	case "approval_approve":
		query, args = "UPDATE mimu_contract SET check_status=2,check_last_uid=?,check_time=UNIX_TIMESTAMP(),update_time=NOW(6) WHERE id=? AND delete_time=0 AND check_status=1", []any{action.ActorID, action.ID}
	case "approval_reject":
		query, args = "UPDATE mimu_contract SET check_status=3,check_last_uid=?,check_history_uids=CONCAT_WS(',',NULLIF(check_history_uids,''),?),update_time=NOW(6) WHERE id=? AND delete_time=0 AND check_status=1", []any{action.ActorID, action.ActorID, action.ID}
	case "approval_revoke":
		query, args = "UPDATE mimu_contract SET check_status=4,check_last_uid=?,update_time=NOW(6) WHERE id=? AND delete_time=0 AND check_status=1", []any{action.ActorID, action.ID}
	default:
		return ErrNotFound
	}
	result, err := s.db.ExecContext(ctx, query, args...)
	return contractAffected(result, err)
}

func (s MySQLStore) GetContract(ctx context.Context, id int64) (Contract, error) {
	var item Contract
	err := s.db.QueryRowContext(ctx, contractSelect+" WHERE id=? AND delete_time=0", id).Scan(&item.ID, &item.Code, &item.Name, &item.CustomerID, &item.Customer, &item.CategoryID, &item.Types, &item.Cost, &item.SignTime, &item.StartTime, &item.EndTime, &item.TaxIncluded, &item.Tax, &item.Content, &item.Remark, &item.CheckStatus, &item.ArchiveTime, &item.StopTime, &item.VoidTime, &item.CreateTime)
	if err == sql.ErrNoRows {
		return Contract{}, ErrNotFound
	}
	return item, err
}

func (s MySQLStore) CreateAIReview(ctx context.Context, review ContractAIReview) (ContractAIReview, error) {
	contractInfo, err := json.Marshal(review.ContractInfo)
	if err != nil {
		return ContractAIReview{}, err
	}
	clauses, err := json.Marshal(review.ClauseReviews)
	if err != nil {
		return ContractAIReview{}, err
	}
	conclusion, err := json.Marshal(review.Conclusion)
	if err != nil {
		return ContractAIReview{}, err
	}
	crossCheck, err := json.Marshal(review.CrossCheck)
	if err != nil {
		return ContractAIReview{}, err
	}
	result, err := s.db.ExecContext(ctx, "UPDATE contract_ai_review SET is_latest=0 WHERE contract_id=? AND is_latest=1", review.ContractID)
	if err != nil {
		return ContractAIReview{}, err
	}
	_ = result
	if err := s.db.QueryRowContext(ctx, "SELECT COALESCE(MAX(review_version),0)+1 FROM contract_ai_review WHERE contract_id=?", review.ContractID).Scan(&review.ReviewVersion); err != nil {
		return ContractAIReview{}, err
	}
	result, err = s.db.ExecContext(ctx, "INSERT INTO contract_ai_review (contract_id,review_version,review_type,overall_risk_level,overall_summary,contract_info,clause_reviews,review_conclusion,final_recommendation,data_cross_check,is_latest,reviewed_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,NOW(6))", review.ContractID, review.ReviewVersion, review.ReviewType, review.RiskLevel, review.Summary, contractInfo, clauses, conclusion, review.Recommendation, crossCheck)
	if err != nil {
		return ContractAIReview{}, err
	}
	review.ID, err = result.LastInsertId()
	if err != nil {
		return ContractAIReview{}, err
	}
	if err := s.db.QueryRowContext(ctx, "SELECT DATE_FORMAT(reviewed_at,'%Y-%m-%d %H:%i:%s') FROM contract_ai_review WHERE id=?", review.ID).Scan(&review.CreatedAt); err != nil {
		return ContractAIReview{}, err
	}
	return review, nil
}

func (s MySQLStore) ListAIReviews(ctx context.Context, contractID int64) ([]ContractAIReview, error) {
	rows, err := s.db.QueryContext(ctx, contractReviewSelect+" WHERE contract_id=? ORDER BY reviewed_at DESC,id DESC", contractID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ContractAIReview{}
	for rows.Next() {
		item, err := scanAIReview(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) GetAIReview(ctx context.Context, id int64) (ContractAIReview, error) {
	item, err := scanAIReview(s.db.QueryRowContext(ctx, contractReviewSelect+" WHERE id=?", id))
	if err == sql.ErrNoRows {
		return ContractAIReview{}, ErrNotFound
	}
	return item, err
}

type contractReviewScanner interface{ Scan(...any) error }

func scanAIReview(scanner contractReviewScanner) (ContractAIReview, error) {
	var item ContractAIReview
	var contractInfo, clauses, conclusion, crossCheck []byte
	err := scanner.Scan(&item.ID, &item.ContractID, &item.ReviewVersion, &item.ReviewType, &item.RiskLevel, &item.Summary, &contractInfo, &clauses, &conclusion, &item.Recommendation, &crossCheck, &item.CreatedAt)
	if err != nil {
		return ContractAIReview{}, err
	}
	if json.Unmarshal(contractInfo, &item.ContractInfo) != nil {
		item.ContractInfo = map[string]any{}
	}
	if json.Unmarshal(clauses, &item.ClauseReviews) != nil {
		item.ClauseReviews = []map[string]any{}
	}
	if json.Unmarshal(conclusion, &item.Conclusion) != nil {
		item.Conclusion = []map[string]any{}
	}
	if json.Unmarshal(crossCheck, &item.CrossCheck) != nil {
		item.CrossCheck = []map[string]any{}
	}
	return item, nil
}

func contractAffected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return ErrNotFound
	}
	return nil
}

const contractSelect = "SELECT id,code,name,customer_id,customer,cate_id,types,CAST(cost AS CHAR),CASE WHEN sign_time>0 THEN DATE_FORMAT(FROM_UNIXTIME(sign_time),'%Y-%m-%d') ELSE '' END,CASE WHEN start_time>0 THEN DATE_FORMAT(FROM_UNIXTIME(start_time),'%Y-%m-%d') ELSE '' END,CASE WHEN end_time>0 THEN DATE_FORMAT(FROM_UNIXTIME(end_time),'%Y-%m-%d') ELSE '' END,is_tax,CAST(tax AS CHAR),content,remark,check_status,archive_time,stop_time,void_time,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM mimu_contract"
const contractReviewSelect = "SELECT id,contract_id,review_version,review_type,overall_risk_level,overall_summary,contract_info,clause_reviews,review_conclusion,final_recommendation,data_cross_check,DATE_FORMAT(reviewed_at,'%Y-%m-%d %H:%i:%s') FROM contract_ai_review"

var _ ContractStore = MySQLStore{}
var _ ContractDetailStore = MySQLStore{}
var _ ContractPatchStore = MySQLStore{}
var _ ContractLifecycleStore = MySQLStore{}
var _ ContractAIReviewStore = MySQLStore{}
