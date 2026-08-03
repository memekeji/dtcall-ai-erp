package marketingcore

import "testing"

func TestCampaignTransitionRejectsInvalidLifecycleAndRequiresApprover(t *testing.T) {
	if err := ValidateTransition(CampaignDraft, CampaignApproved, 1); err == nil {
		t.Fatal("draft campaign must be validated before approval")
	}
	if err := ValidateTransition(CampaignReady, CampaignApproved, 0); err == nil {
		t.Fatal("approval must retain the approving user")
	}
	if err := ValidateTransition(CampaignApproved, CampaignRunning, 0); err != nil {
		t.Fatalf("approved campaign should start: %v", err)
	}
}

func TestActiveJourneyStepsOnlyMaterializeSameChannelTasks(t *testing.T) {
	steps := []JourneyStep{{ID: 1, Key: "email", Channel: ChannelEmail, Active: true}, {ID: 2, Key: "disabled", Channel: ChannelEmail, Active: false}, {ID: 3, Key: "sms", Channel: ChannelSMS, Active: true}}
	members := []AudienceMember{{ID: 9, Channel: ChannelEmail}}
	tasks := BuildTasks(7, 4, steps, members)
	if len(tasks) != 1 || tasks[0].IdempotencyKey != "campaign:7:snapshot:4:member:9:step:email" {
		t.Fatalf("unexpected tasks: %#v", tasks)
	}
}

func TestMaskCredentialPayloadNeverReturnsSecrets(t *testing.T) {
	masked := MaskPayload(map[string]any{"api_key": "very-secret", "sender": "noreply@example.com"})
	if masked["api_key"] == "very-secret" || masked["sender"] != "noreply@example.com" {
		t.Fatalf("credential masking failed: %#v", masked)
	}
}
