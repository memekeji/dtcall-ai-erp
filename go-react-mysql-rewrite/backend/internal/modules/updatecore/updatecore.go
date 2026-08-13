package updatecore

import "context"

type Info struct {
	CurrentVersion  string `json:"current_version"`
	CurrentCommit   string `json:"current_commit"`
	CurrentBranch   string `json:"current_branch"`
	LatestVersion   string `json:"latest_version"`
	UpdateAvailable bool   `json:"update_available"`
	ReleaseNotes    string `json:"release_notes"`
	CanRollback     bool   `json:"can_rollback"`
	CheckedAt       string `json:"checked_at"`
}

type Health struct {
	Status  string `json:"status"`
	Version string `json:"version"`
	Commit  string `json:"commit"`
}
type ActionInput struct {
	TargetVersion string `json:"target_version"`
	ZipPath       string `json:"zip_path"`
}
type ActionResult struct {
	Success bool   `json:"success"`
	Error   string `json:"error,omitempty"`
	Message string `json:"message,omitempty"`
}

type Store interface {
	Info(context.Context) (Info, error)
	Health(context.Context) (Health, error)
	Act(context.Context, string, ActionInput) (ActionResult, error)
}
