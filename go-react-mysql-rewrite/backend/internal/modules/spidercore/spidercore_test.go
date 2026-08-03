package spidercore

import "testing"

func TestTransitionAllowsQueueCancelAndRetry(t *testing.T) {
	if !CanTransition(StatusDraft, StatusQueued) {
		t.Fatal("draft task must be queueable")
	}
	if !CanTransition(StatusRunning, StatusCancelled) {
		t.Fatal("running task must be cancellable")
	}
	if !CanRetry(StatusFailed) || !CanRetry(StatusCancelled) {
		t.Fatal("failed and cancelled tasks must be retryable")
	}
	if CanRetry(StatusCompleted) {
		t.Fatal("completed task must not be retryable")
	}
}

func TestValidTaskInputRequiresTarget(t *testing.T) {
	if ValidTaskInput(TaskInput{Name: "采集制造企业", TargetDescription: "华东地区制造企业", TargetCount: 50}) != nil {
		t.Fatal("expected valid task input")
	}
	if ValidTaskInput(TaskInput{Name: "", TargetDescription: "", TargetCount: 0}) == nil {
		t.Fatal("expected invalid empty task input")
	}
}
