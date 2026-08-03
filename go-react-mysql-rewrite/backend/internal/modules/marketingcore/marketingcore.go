// Package marketingcore implements the marketing credential and campaign lifecycle.
package marketingcore

import (
	"context"
	"fmt"
	"strings"
	"time"
)

const (
	ChannelEmail                 = "email"
	ChannelSMS                   = "sms"
	ChannelSIP                   = "sip"
	ChannelWeCom                 = "wecom"
	CredentialUnconfigured       = "unconfigured"
	CredentialConfigurationValid = "configuration_valid"
	CredentialLiveVerified       = "live_verified"
	CredentialDisabled           = "disabled"
	CredentialError              = "error"
	CampaignDraft                = "draft"
	CampaignValidating           = "validating"
	CampaignReady                = "ready"
	CampaignApproved             = "approved"
	CampaignRunning              = "running"
	CampaignPaused               = "paused"
	CampaignCompleted            = "completed"
	CampaignFailed               = "failed"
	CampaignCancelled            = "cancelled"
)

type Credential struct {
	ID             int64          `json:"id"`
	Name           string         `json:"name"`
	Channel        string         `json:"channel"`
	Provider       string         `json:"provider"`
	Status         string         `json:"status"`
	MaskedSummary  map[string]any `json:"masked_summary"`
	Capabilities   []string       `json:"capabilities"`
	LastVerifiedAt *time.Time     `json:"last_verified_at"`
	LastLiveTestAt *time.Time     `json:"last_live_test_at"`
	LastError      string         `json:"last_error"`
}
type CredentialInput struct {
	Name     string         `json:"name"`
	Channel  string         `json:"channel"`
	Provider string         `json:"provider"`
	Payload  map[string]any `json:"payload"`
}
type TestSendInput struct {
	Recipient string `json:"recipient"`
	Subject   string `json:"subject"`
	TextBody  string `json:"text_body"`
}
type JourneyStep struct {
	ID              int64  `json:"id"`
	Key             string `json:"key"`
	Position        int    `json:"position"`
	Channel         string `json:"channel"`
	DelayMinutes    int    `json:"delay_minutes"`
	TemplateSubject string `json:"template_subject"`
	TemplateBody    string `json:"template_body"`
	Active          bool   `json:"is_active"`
}
type Campaign struct {
	ID                  int64          `json:"id"`
	Name                string         `json:"name"`
	Objective           string         `json:"objective"`
	Status              string         `json:"status"`
	TargetDefinition    map[string]any `json:"target_definition"`
	BudgetAmount        float64        `json:"budget_amount"`
	DailyFrequencyLimit int            `json:"daily_frequency_limit"`
	TotalFrequencyLimit int            `json:"total_frequency_limit"`
	AudienceCount       int            `json:"audience_count"`
	ApprovedAt          *time.Time     `json:"approved_at"`
	Metrics             Metrics        `json:"metrics"`
}
type CampaignInput struct {
	Name                string         `json:"name"`
	Objective           string         `json:"objective"`
	TargetDefinition    map[string]any `json:"target_definition"`
	BudgetAmount        float64        `json:"budget_amount"`
	DailyFrequencyLimit int            `json:"daily_frequency_limit"`
	TotalFrequencyLimit int            `json:"total_frequency_limit"`
	QuietHoursStart     string         `json:"quiet_hours_start"`
	QuietHoursEnd       string         `json:"quiet_hours_end"`
	TimezoneName        string         `json:"timezone_name"`
	Policy              map[string]any `json:"policy"`
	Steps               []JourneyStep  `json:"steps"`
}
type AudienceMember struct {
	ID      int64  `json:"id"`
	Channel string `json:"channel"`
}
type OutreachTask struct {
	IdempotencyKey string    `json:"idempotency_key"`
	Channel        string    `json:"channel"`
	DueAt          time.Time `json:"due_at"`
}
type Metrics struct {
	TasksTotal     int     `json:"tasks_total"`
	AttemptsTotal  int     `json:"attempts_total"`
	Scheduled      int     `json:"scheduled"`
	Sending        int     `json:"sending"`
	Accepted       int     `json:"accepted"`
	Delivered      int     `json:"delivered"`
	Replied        int     `json:"replied"`
	Bounced        int     `json:"bounced"`
	Failed         int     `json:"failed"`
	Suppressed     int     `json:"suppressed"`
	AcceptanceRate float64 `json:"acceptance_rate"`
	DeliveryRate   float64 `json:"delivery_rate"`
}
type Dashboard struct {
	Credentials        []Credential `json:"credentials"`
	Campaigns          []Campaign   `json:"campaigns"`
	EligibleAudience   int          `json:"eligible_audience"`
	WorkerLastActivity *time.Time   `json:"worker_last_activity"`
}
type Store interface {
	Dashboard(ctx context.Context) (Dashboard, error)
	ListCredentials(ctx context.Context) ([]Credential, error)
	CreateCredential(ctx context.Context, input CredentialInput, actor int64) (Credential, error)
	ValidateCredential(ctx context.Context, id int64) (Credential, error)
	TestSend(ctx context.Context, id int64, input TestSendInput) (Credential, string, error)
	ListCampaigns(ctx context.Context) ([]Campaign, error)
	CreateCampaign(ctx context.Context, input CampaignInput, actor int64) (Campaign, error)
	Action(ctx context.Context, id int64, action string, actor int64) (Campaign, error)
}

func ValidChannel(value string) bool {
	return value == ChannelEmail || value == ChannelSMS || value == ChannelSIP || value == ChannelWeCom
}
func ValidateTransition(current, next string, actor int64) error {
	allowed := map[string]map[string]bool{CampaignDraft: {CampaignValidating: true, CampaignCancelled: true}, CampaignValidating: {CampaignDraft: true, CampaignReady: true, CampaignFailed: true, CampaignCancelled: true}, CampaignReady: {CampaignDraft: true, CampaignApproved: true, CampaignCancelled: true}, CampaignApproved: {CampaignRunning: true, CampaignCancelled: true}, CampaignRunning: {CampaignPaused: true, CampaignCompleted: true, CampaignFailed: true, CampaignCancelled: true}, CampaignPaused: {CampaignRunning: true, CampaignCompleted: true, CampaignFailed: true, CampaignCancelled: true}}
	if !allowed[current][next] {
		return fmt.Errorf("不允许从 %s 转换为 %s", current, next)
	}
	if next == CampaignApproved && actor < 1 {
		return fmt.Errorf("活动审批必须记录审批人")
	}
	return nil
}
func ValidCredentialInput(v CredentialInput) bool {
	return strings.TrimSpace(v.Name) != "" && strings.TrimSpace(v.Provider) != "" && ValidChannel(v.Channel) && v.Payload != nil
}
func ValidCampaignInput(v CampaignInput) bool {
	if strings.TrimSpace(v.Name) == "" || strings.TrimSpace(v.Objective) == "" || v.BudgetAmount < 0 || len(v.Steps) == 0 {
		return false
	}
	keys := map[string]bool{}
	positions := map[int]bool{}
	for _, step := range v.Steps {
		if strings.TrimSpace(step.Key) == "" || step.Position < 1 || !ValidChannel(step.Channel) || strings.TrimSpace(step.TemplateBody) == "" || step.DelayMinutes < 0 || keys[step.Key] || positions[step.Position] {
			return false
		}
		keys[step.Key] = true
		positions[step.Position] = true
	}
	return true
}
func BuildTasks(campaignID, snapshotID int64, steps []JourneyStep, members []AudienceMember) []OutreachTask {
	tasks := []OutreachTask{}
	now := time.Now()
	for _, member := range members {
		for _, step := range steps {
			if step.Active && step.Channel == member.Channel {
				tasks = append(tasks, OutreachTask{IdempotencyKey: fmt.Sprintf("campaign:%d:snapshot:%d:member:%d:step:%s", campaignID, snapshotID, member.ID, step.Key), Channel: step.Channel, DueAt: now.Add(time.Duration(step.DelayMinutes) * time.Minute)})
			}
		}
	}
	return tasks
}
func MaskPayload(value map[string]any) map[string]any {
	masked := make(map[string]any, len(value))
	for key, item := range value {
		lowered := strings.ToLower(strings.ReplaceAll(key, "-", "_"))
		sensitive := false
		for _, part := range []string{"access_key", "api_key", "authorization", "credential", "password", "private_key", "secret", "token"} {
			if strings.Contains(lowered, part) {
				sensitive = true
				break
			}
		}
		if sensitive {
			text := fmt.Sprint(item)
			if len(text) > 4 {
				masked[key] = "****" + text[len(text)-4:]
			} else {
				masked[key] = "****"
			}
			continue
		}
		if child, ok := item.(map[string]any); ok {
			masked[key] = MaskPayload(child)
		} else {
			masked[key] = item
		}
	}
	return masked
}
