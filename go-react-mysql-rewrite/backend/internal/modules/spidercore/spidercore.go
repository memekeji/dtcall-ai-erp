package spidercore

import (
	"context"
	"errors"
	"fmt"
	"strings"
)

const (
	StatusDraft      = "draft"
	StatusQueued     = "queued"
	StatusPlanning   = "planning"
	StatusRunning    = "running"
	StatusEnriching  = "enriching"
	StatusQualifying = "qualifying"
	StatusCompleted  = "completed"
	StatusPartial    = "partial"
	StatusFailed     = "failed"
	StatusCancelled  = "cancelled"
)

type Task struct {
	ID                int64  `json:"id"`
	Name              string `json:"name"`
	TargetDescription string `json:"target_description"`
	TargetCount       int64  `json:"target_count"`
	Status            string `json:"status"`
	Priority          int64  `json:"priority"`
	CreatedByID       int64  `json:"created_by_id,omitempty"`
	CreatedAt         string `json:"created_at,omitempty"`
	UpdatedAt         string `json:"updated_at,omitempty"`
}

type TaskInput struct {
	Name              string         `json:"name"`
	TargetDescription string         `json:"target_description"`
	TargetCount       int64          `json:"target_count"`
	TargetSpec        map[string]any `json:"target_spec"`
	SourceConfig      map[string]any `json:"source_config"`
	Priority          int64          `json:"priority"`
}

type Store interface {
	List(context.Context) ([]Task, error)
	Get(context.Context, int64) (Task, error)
	Create(context.Context, TaskInput, int64) (Task, error)
	Action(context.Context, int64, string, int64) (Task, error)
}

var transitions = map[string]map[string]bool{
	StatusDraft:      {StatusQueued: true, StatusCancelled: true},
	StatusQueued:     {StatusPlanning: true, StatusCancelled: true},
	StatusPlanning:   {StatusRunning: true, StatusFailed: true, StatusCancelled: true},
	StatusRunning:    {StatusEnriching: true, StatusFailed: true, StatusCancelled: true},
	StatusEnriching:  {StatusQualifying: true, StatusFailed: true, StatusCancelled: true},
	StatusQualifying: {StatusCompleted: true, StatusPartial: true, StatusFailed: true, StatusCancelled: true},
}

func CanTransition(from, to string) bool { return transitions[from][to] }
func CanRetry(status string) bool {
	return status == StatusFailed || status == StatusPartial || status == StatusCancelled
}

func ValidTaskInput(input TaskInput) error {
	if strings.TrimSpace(input.Name) == "" {
		return errors.New("任务名称不能为空")
	}
	if strings.TrimSpace(input.TargetDescription) == "" {
		return errors.New("目标客户描述不能为空")
	}
	if input.TargetCount < 1 || input.TargetCount > 1000000 {
		return errors.New("目标数量必须在1到1000000之间")
	}
	return nil
}

func actionTarget(status, action string) (string, error) {
	action = strings.TrimSpace(strings.ToLower(action))
	if action == "retry" {
		if !CanRetry(status) {
			return "", fmt.Errorf("当前状态不可重试")
		}
		return StatusQueued, nil
	}
	if action == "queue" {
		action = StatusQueued
	}
	if action == "cancel" {
		action = StatusCancelled
	}
	if !CanTransition(status, action) {
		return "", fmt.Errorf("不允许从%s转换为%s", status, action)
	}
	return action, nil
}
