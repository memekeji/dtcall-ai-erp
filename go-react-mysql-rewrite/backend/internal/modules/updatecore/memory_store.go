package updatecore

import (
	"context"
	"errors"
	"os"
	"runtime/debug"
	"time"
)

type RuntimeStore struct{ version string }

func NewRuntimeStore() RuntimeStore { return RuntimeStore{version: value("DTCALL_VERSION", "0.1.0")} }
func (s RuntimeStore) Info(context.Context) (Info, error) {
	return Info{CurrentVersion: s.version, CurrentCommit: buildCommit(), CurrentBranch: value("DTCALL_BRANCH", "go-react-mysql-rewrite"), LatestVersion: value("DTCALL_LATEST_VERSION", s.version), UpdateAvailable: value("DTCALL_UPDATE_AVAILABLE", "false") == "true", ReleaseNotes: value("DTCALL_RELEASE_NOTES", ""), CanRollback: value("DTCALL_CAN_ROLLBACK", "false") == "true", CheckedAt: time.Now().Format(time.RFC3339)}, nil
}
func (s RuntimeStore) Health(context.Context) (Health, error) {
	return Health{Status: "healthy", Version: s.version, Commit: buildCommit()}, nil
}
func (s RuntimeStore) Act(_ context.Context, action string, input ActionInput) (ActionResult, error) {
	if value("DTCALL_UPDATE_AGENT_ENABLED", "false") != "true" {
		return ActionResult{}, errors.New("更新代理未启用")
	}
	return ActionResult{Success: true, Message: action + " 已提交给更新代理"}, nil
}
func value(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
func buildCommit() string {
	if info, ok := debug.ReadBuildInfo(); ok && info.Main.Sum != "" {
		return info.Main.Sum
	}
	return value("DTCALL_BUILD", "development")
}

var _ Store = RuntimeStore{}
