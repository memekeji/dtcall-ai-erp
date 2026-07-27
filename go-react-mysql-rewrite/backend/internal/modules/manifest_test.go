package modules

import "testing"

func TestManifestCoversCurrentDjangoModules(t *testing.T) {
	expected := []string{
		"ai",
		"ai_orchestrator",
		"approval",
		"common",
		"contract",
		"customer",
		"department",
		"disk",
		"enterprise",
		"finance",
		"finance_new",
		"home",
		"hrbp",
		"inventory",
		"message",
		"oa",
		"payroll",
		"personal",
		"position",
		"production",
		"project",
		"public",
		"spider",
		"supply_chain",
		"system",
		"task",
		"user",
		"work",
	}

	actual := map[string]bool{}
	for _, module := range Manifest() {
		actual[module.Key] = true
	}

	for _, key := range expected {
		if !actual[key] {
			t.Fatalf("manifest is missing module %q", key)
		}
	}
}
