package productionequipment

import "testing"

func TestDefaultAlertCandidatesMatchPythonMonitoringRules(t *testing.T) {
	item := MonitorStatus{
		Equipment:   Equipment{ID: 8, Status: 3},
		CurrentTask: &MonitorTask{Progress: 42},
		LatestData:  &DataPoint{ParameterName: "temperature", IsNormal: boolPtr(false)},
	}
	candidates := defaultAlertCandidates(item)
	if len(candidates) != 3 {
		t.Fatalf("expected offline, high temperature and slow progress alerts, got %#v", candidates)
	}
	if candidates[0].RuleID != "equipment_offline" || candidates[0].Severity != "high" || candidates[0].CooldownSeconds != 300 {
		t.Fatalf("offline rule drifted from Python defaults: %#v", candidates[0])
	}
	if candidates[1].RuleID != "temperature_high" || candidates[1].CooldownSeconds != 60 {
		t.Fatalf("temperature rule drifted from Python defaults: %#v", candidates[1])
	}
	if candidates[2].RuleID != "production_slow" || candidates[2].CooldownSeconds != 1800 {
		t.Fatalf("progress rule drifted from Python defaults: %#v", candidates[2])
	}
}

func boolPtr(value bool) *bool { return &value }
