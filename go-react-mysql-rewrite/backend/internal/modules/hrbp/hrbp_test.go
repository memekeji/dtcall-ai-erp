package hrbp

import "testing"

func TestPipelineTransitionsRequireValidStages(t *testing.T) {
	pipeline := Pipeline{CurrentStage: StageHRReview, Active: true}
	approved, err := ApplyReview(pipeline, "approve", "符合岗位要求", 8)
	if err != nil {
		t.Fatal(err)
	}
	if approved.CurrentStage != StageContactInterview || approved.StageResult != ResultPassed || approved.ReviewerID != 8 {
		t.Fatalf("unexpected approved pipeline: %#v", approved)
	}
	if _, err = AdvancePipeline(approved, StageOnboarding); err == nil {
		t.Fatal("skipping recruitment stages must fail")
	}
	rejected, err := ApplyReview(Pipeline{CurrentStage: StageHRReview, Active: true}, "reject", "经验不匹配", 8)
	if err != nil || rejected.CurrentStage != StageRejected || rejected.Active {
		t.Fatalf("unexpected rejection: %#v, %v", rejected, err)
	}
}

func TestValidateInputsRejectsIncompleteRecruitmentData(t *testing.T) {
	if ValidPositionInput(PositionInput{Title: "", DepartmentID: 1, Location: "上海", Description: "岗位描述", Requirements: "岗位要求"}) {
		t.Fatal("position without title must be invalid")
	}
	if ValidCandidateInput(CandidateInput{PositionID: 1, CandidateName: "", FileName: "resume.pdf"}) {
		t.Fatal("candidate without a name must be invalid")
	}
}

func TestDefaultPipelineConfigsEnableEveryRecruitmentStage(t *testing.T) {
	configs := defaultPipelineConfigs()
	if len(configs) != 12 {
		t.Fatalf("unexpected config count: %d", len(configs))
	}
	for _, config := range configs {
		if !config.Enabled {
			t.Fatalf("default stage %s must be enabled", config.Stage)
		}
	}
}
