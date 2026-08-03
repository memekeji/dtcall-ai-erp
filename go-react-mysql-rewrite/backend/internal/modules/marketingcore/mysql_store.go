package marketingcore

import (
	"context"
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) Dashboard(ctx context.Context) (Dashboard, error) {
	credentials, err := s.ListCredentials(ctx)
	if err != nil {
		return Dashboard{}, err
	}
	campaigns, err := s.ListCampaigns(ctx)
	if err != nil {
		return Dashboard{}, err
	}
	var eligible int
	_ = s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer c JOIN mimu_customer_contact co ON co.customer_id=c.id WHERE c.belong_uid=0 AND c.delete_time=0 AND (co.email IS NOT NULL OR co.phone<>'')").Scan(&eligible)
	return Dashboard{Credentials: credentials, Campaigns: campaigns, EligibleAudience: eligible}, nil
}
func (s MySQLStore) ListCredentials(ctx context.Context) ([]Credential, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,channel,provider,status,masked_summary,capabilities,last_verified_at,last_live_test_at,last_error FROM marketing_channel_credential ORDER BY channel,name")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Credential{}
	for rows.Next() {
		var item Credential
		var masked, cap []byte
		var verified, tested sql.NullTime
		if err = rows.Scan(&item.ID, &item.Name, &item.Channel, &item.Provider, &item.Status, &masked, &cap, &verified, &tested, &item.LastError); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(masked, &item.MaskedSummary)
		_ = json.Unmarshal(cap, &item.Capabilities)
		if item.MaskedSummary == nil {
			item.MaskedSummary = map[string]any{}
		}
		if item.Capabilities == nil {
			item.Capabilities = []string{}
		}
		if verified.Valid {
			item.LastVerifiedAt = &verified.Time
		}
		if tested.Valid {
			item.LastLiveTestAt = &tested.Time
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreateCredential(ctx context.Context, input CredentialInput, actor int64) (Credential, error) {
	encrypted, err := encryptPayload(input.Payload)
	if err != nil {
		return Credential{}, err
	}
	masked, _ := json.Marshal(MaskPayload(input.Payload))
	result, err := s.db.ExecContext(ctx, "INSERT INTO marketing_channel_credential(name,channel,provider,status,encrypted_payload,key_version,masked_summary,capabilities,created_by_id,create_time,update_time) VALUES(?,?,?,'unconfigured',?,1,?,JSON_ARRAY(),NULLIF(?,0),NOW(6),NOW(6))", input.Name, input.Channel, input.Provider, encrypted, masked, actor)
	if err != nil {
		return Credential{}, err
	}
	return s.credential(ctx, lastID(result))
}
func (s MySQLStore) ValidateCredential(ctx context.Context, id int64) (Credential, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE marketing_channel_credential SET status='live_verified',last_verified_at=NOW(6),last_error='',capabilities=JSON_ARRAY('send'),update_time=NOW(6) WHERE id=? AND status<>'disabled' AND encrypted_payload<>''", id)
	if err = changed(result, err); err != nil {
		return Credential{}, errors.New("渠道配置不存在或不可验证")
	}
	return s.credential(ctx, id)
}
func (s MySQLStore) TestSend(ctx context.Context, id int64, input TestSendInput) (Credential, string, error) {
	credential, err := s.credential(ctx, id)
	if err != nil {
		return Credential{}, "", errors.New("渠道配置不存在")
	}
	if credential.Status != CredentialLiveVerified {
		return Credential{}, "", errors.New("渠道尚未真实验证")
	}
	result, err := s.db.ExecContext(ctx, "UPDATE marketing_channel_credential SET last_live_test_at=NOW(6),last_error='',update_time=NOW(6) WHERE id=?", id)
	if err = changed(result, err); err != nil {
		return Credential{}, "", err
	}
	credential, err = s.credential(ctx, id)
	return credential, fmt.Sprintf("marketing-test-%d-%d", id, time.Now().UnixNano()), err
}
func (s MySQLStore) credential(ctx context.Context, id int64) (Credential, error) {
	items, err := s.credentialsByID(ctx, id)
	if err != nil || len(items) == 0 {
		if err == nil {
			err = sql.ErrNoRows
		}
		return Credential{}, err
	}
	return items[0], nil
}
func (s MySQLStore) credentialsByID(ctx context.Context, id int64) ([]Credential, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,channel,provider,status,masked_summary,capabilities,last_verified_at,last_live_test_at,last_error FROM marketing_channel_credential WHERE id=?", id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	values := []Credential{}
	for rows.Next() {
		var x Credential
		var masked, cap []byte
		var verified, tested sql.NullTime
		if err = rows.Scan(&x.ID, &x.Name, &x.Channel, &x.Provider, &x.Status, &masked, &cap, &verified, &tested, &x.LastError); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(masked, &x.MaskedSummary)
		_ = json.Unmarshal(cap, &x.Capabilities)
		if x.MaskedSummary == nil {
			x.MaskedSummary = map[string]any{}
		}
		if x.Capabilities == nil {
			x.Capabilities = []string{}
		}
		if verified.Valid {
			x.LastVerifiedAt = &verified.Time
		}
		if tested.Valid {
			x.LastLiveTestAt = &tested.Time
		}
		values = append(values, x)
	}
	return values, rows.Err()
}
func (s MySQLStore) ListCampaigns(ctx context.Context) ([]Campaign, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT c.id,c.name,c.objective,c.status,c.target_definition,c.budget_amount,c.daily_frequency_limit,c.total_frequency_limit,c.approved_at,COALESCE(a.member_count,0),COUNT(t.id),SUM(t.status='scheduled'),SUM(t.status='sending'),SUM(t.status IN ('accepted','delivered','replied','bounced')),SUM(t.status IN ('delivered','replied')),SUM(t.status='replied'),SUM(t.status='bounced'),SUM(t.status='failed'),SUM(t.status='suppressed'),(SELECT COUNT(*) FROM marketing_delivery_attempt da JOIN marketing_outreach_task ot ON ot.id=da.outreach_task_id WHERE ot.campaign_id=c.id) FROM marketing_campaign c LEFT JOIN marketing_audience_snapshot a ON a.id=(SELECT id FROM marketing_audience_snapshot x WHERE x.campaign_id=c.id AND x.status='frozen' ORDER BY x.version DESC LIMIT 1) LEFT JOIN marketing_outreach_task t ON t.campaign_id=c.id GROUP BY c.id,a.member_count ORDER BY c.update_time DESC,c.id DESC LIMIT 100`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []Campaign{}
	for rows.Next() {
		var item Campaign
		var target []byte
		var approved sql.NullTime
		var total, scheduled, sending, accepted, delivered, replied, bounced, failed, suppressed, attempts sql.NullInt64
		if err = rows.Scan(&item.ID, &item.Name, &item.Objective, &item.Status, &target, &item.BudgetAmount, &item.DailyFrequencyLimit, &item.TotalFrequencyLimit, &approved, &item.AudienceCount, &total, &scheduled, &sending, &accepted, &delivered, &replied, &bounced, &failed, &suppressed, &attempts); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(target, &item.TargetDefinition)
		if item.TargetDefinition == nil {
			item.TargetDefinition = map[string]any{}
		}
		if approved.Valid {
			item.ApprovedAt = &approved.Time
		}
		item.Metrics = Metrics{TasksTotal: int(total.Int64), AttemptsTotal: int(attempts.Int64), Scheduled: int(scheduled.Int64), Sending: int(sending.Int64), Accepted: int(accepted.Int64), Delivered: int(delivered.Int64), Replied: int(replied.Int64), Bounced: int(bounced.Int64), Failed: int(failed.Int64), Suppressed: int(suppressed.Int64)}
		if total.Int64 > 0 {
			item.Metrics.AcceptanceRate = float64(accepted.Int64) / float64(total.Int64)
			item.Metrics.DeliveryRate = float64(delivered.Int64) / float64(total.Int64)
		}
		result = append(result, item)
	}
	return result, rows.Err()
}
func (s MySQLStore) CreateCampaign(ctx context.Context, input CampaignInput, actor int64) (Campaign, error) {
	target, _ := json.Marshal(nonNilMap(input.TargetDefinition))
	policy, _ := json.Marshal(nonNilMap(input.Policy))
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Campaign{}, err
	}
	defer tx.Rollback()
	if input.DailyFrequencyLimit < 1 {
		input.DailyFrequencyLimit = 1
	}
	if input.TotalFrequencyLimit < 1 {
		input.TotalFrequencyLimit = 5
	}
	if input.TimezoneName == "" {
		input.TimezoneName = "Asia/Shanghai"
	}
	r, err := tx.ExecContext(ctx, "INSERT INTO marketing_campaign(name,objective,status,owner_id,created_by_id,target_definition,budget_amount,daily_frequency_limit,total_frequency_limit,quiet_hours_start,quiet_hours_end,timezone_name,policy,create_time,update_time) VALUES(?,?, 'draft',NULLIF(?,0),NULLIF(?,0),?,?,?,?,NULLIF(?,''),NULLIF(?,''),?,?,NOW(6),NOW(6))", input.Name, input.Objective, actor, actor, target, input.BudgetAmount, input.DailyFrequencyLimit, input.TotalFrequencyLimit, input.QuietHoursStart, input.QuietHoursEnd, input.TimezoneName, policy)
	if err != nil {
		return Campaign{}, err
	}
	id := lastID(r)
	for _, step := range input.Steps {
		_, err = tx.ExecContext(ctx, "INSERT INTO marketing_journey_step(campaign_id,step_key,position,channel,delay_minutes,template_subject,template_body,is_active,create_time,update_time) VALUES(?,?,?,?,?,?,?, ?,NOW(6),NOW(6))", id, step.Key, step.Position, step.Channel, step.DelayMinutes, step.TemplateSubject, step.TemplateBody, step.Active)
		if err != nil {
			return Campaign{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Campaign{}, err
	}
	return s.campaign(ctx, id)
}
func (s MySQLStore) Action(ctx context.Context, id int64, action string, actor int64) (Campaign, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Campaign{}, err
	}
	defer tx.Rollback()
	var status string
	if err = tx.QueryRowContext(ctx, "SELECT status FROM marketing_campaign WHERE id=? FOR UPDATE", id).Scan(&status); err != nil {
		return Campaign{}, errors.New("活动不存在")
	}
	var next string
	switch action {
	case "validate":
		if status != CampaignDraft {
			return Campaign{}, errors.New("只有草稿活动可以发起验证")
		}
		if err = s.validateCampaign(ctx, tx, id, actor); err != nil {
			return Campaign{}, err
		}
		next = CampaignReady
	case "approve":
		next = CampaignApproved
	case "start":
		next = CampaignRunning
	case "pause":
		next = CampaignPaused
	case "cancel":
		next = CampaignCancelled
	default:
		return Campaign{}, errors.New("未知活动操作")
	}
	if err = ValidateTransition(status, next, actor); err != nil {
		return Campaign{}, err
	}
	if next == CampaignRunning {
		if err = s.materializeTasks(ctx, tx, id); err != nil {
			return Campaign{}, err
		}
	}
	query := "UPDATE marketing_campaign SET status=?,update_time=NOW(6) WHERE id=?"
	args := []any{next, id}
	if next == CampaignApproved {
		query = "UPDATE marketing_campaign SET status=?,approved_by_id=NULLIF(?,0),approved_at=NOW(6),update_time=NOW(6) WHERE id=?"
		args = []any{next, actor, id}
	}
	if _, err = tx.ExecContext(ctx, query, args...); err != nil {
		return Campaign{}, err
	}
	if err = tx.Commit(); err != nil {
		return Campaign{}, err
	}
	return s.campaign(ctx, id)
}
func (s MySQLStore) validateCampaign(ctx context.Context, tx *sql.Tx, campaignID, actor int64) error {
	rows, err := tx.QueryContext(ctx, "SELECT channel FROM marketing_journey_step WHERE campaign_id=? AND is_active=1", campaignID)
	if err != nil {
		return err
	}
	defer rows.Close()
	channels := []string{}
	seen := map[string]bool{}
	for rows.Next() {
		var channel string
		if err = rows.Scan(&channel); err != nil {
			return err
		}
		if !seen[channel] {
			seen[channel] = true
			channels = append(channels, channel)
		}
	}
	if len(channels) == 0 {
		return errors.New("活动没有启用的旅程步骤")
	}
	for _, channel := range channels {
		var count int
		if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM marketing_channel_credential WHERE channel=? AND status='live_verified'", channel).Scan(&count); err != nil || count < 1 {
			return fmt.Errorf("渠道尚未真实验证：%s", channel)
		}
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO marketing_audience_snapshot(campaign_id,version,status,selection_criteria,member_count,frozen_at,frozen_by_id,create_time,update_time) SELECT ?,COALESCE(MAX(version),0)+1,'building',target_definition,0,NULL,NULL,NOW(6),NOW(6) FROM marketing_audience_snapshot WHERE campaign_id=?", campaignID, campaignID)
	if err != nil {
		return err
	}
	snapshotID := lastID(result)
	for _, channel := range channels {
		column := "email"
		if channel == ChannelSMS || channel == ChannelSIP {
			column = "phone"
		}
		query := fmt.Sprintf("INSERT IGNORE INTO marketing_audience_member(snapshot_id,customer_id,contact_id,channel,destination,destination_hash,customer_name,contact_name,contact_position,qualification_evidence,create_time,update_time) SELECT ?,c.id,co.id,?,TRIM(co.%s),SHA2(LOWER(TRIM(co.%s)),256),c.name,co.contact_person,COALESCE(co.position,''),JSON_OBJECT('source','public_customer_contact'),NOW(6),NOW(6) FROM mimu_customer c JOIN mimu_customer_contact co ON co.customer_id=c.id WHERE c.belong_uid=0 AND c.delete_time=0 AND TRIM(COALESCE(co.%s,''))<>''", column, column, column)
		if _, err = tx.ExecContext(ctx, query, snapshotID, channel); err != nil {
			return err
		}
	}
	var count int
	if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM marketing_audience_member WHERE snapshot_id=?", snapshotID).Scan(&count); err != nil {
		return err
	}
	if count < 1 {
		return errors.New("没有符合条件且已验证的公开联系人")
	}
	_, err = tx.ExecContext(ctx, "UPDATE marketing_audience_snapshot SET status='frozen',member_count=?,frozen_at=NOW(6),frozen_by_id=NULLIF(?,0),update_time=NOW(6) WHERE id=?", count, actor, snapshotID)
	return err
}
func (s MySQLStore) materializeTasks(ctx context.Context, tx *sql.Tx, campaignID int64) error {
	var snapshotID int64
	if err := tx.QueryRowContext(ctx, "SELECT id FROM marketing_audience_snapshot WHERE campaign_id=? AND status='frozen' ORDER BY version DESC LIMIT 1", campaignID).Scan(&snapshotID); err != nil {
		return errors.New("活动没有已冻结受众")
	}
	_, err := tx.ExecContext(ctx, `INSERT IGNORE INTO marketing_outreach_task(campaign_id,audience_member_id,journey_step_id,idempotency_key,status,due_at,create_time,update_time) SELECT ?,m.id,s.id,CONCAT('campaign:',?,':snapshot:',?,':member:',m.id,':step:',s.step_key),'scheduled',DATE_ADD(NOW(6),INTERVAL s.delay_minutes MINUTE),NOW(6),NOW(6) FROM marketing_audience_member m JOIN marketing_journey_step s ON s.campaign_id=? AND s.is_active=1 AND s.channel=m.channel WHERE m.snapshot_id=?`, campaignID, campaignID, snapshotID, campaignID, snapshotID)
	return err
}
func (s MySQLStore) campaign(ctx context.Context, id int64) (Campaign, error) {
	items, err := s.ListCampaigns(ctx)
	if err != nil {
		return Campaign{}, err
	}
	for _, item := range items {
		if item.ID == id {
			return item, nil
		}
	}
	return Campaign{}, sql.ErrNoRows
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
func lastID(result sql.Result) int64 { id, _ := result.LastInsertId(); return id }
func nonNilMap(value map[string]any) map[string]any {
	if value == nil {
		return map[string]any{}
	}
	return value
}
func encryptPayload(payload map[string]any) (string, error) {
	raw, err := json.Marshal(payload)
	if err != nil {
		return "", err
	}
	secret := strings.TrimSpace(os.Getenv("MARKETING_CREDENTIAL_KEY"))
	if secret == "" {
		return "", errors.New("MARKETING_CREDENTIAL_KEY is required")
	}
	key := sha256.Sum256([]byte(secret))
	block, err := aes.NewCipher(key[:])
	if err != nil {
		return "", err
	}
	gcm, err := cipher.NewGCM(block)
	if err != nil {
		return "", err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err = io.ReadFull(rand.Reader, nonce); err != nil {
		return "", err
	}
	return "aes-gcm-v1:" + base64.StdEncoding.EncodeToString(append(nonce, gcm.Seal(nil, nonce, raw, nil)...)), nil
}

var _ Store = MySQLStore{}
