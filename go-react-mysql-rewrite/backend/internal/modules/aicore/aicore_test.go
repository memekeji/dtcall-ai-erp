package aicore

import "testing"

func TestValidationMatchesAIFormRules(t *testing.T) {
	if ValidModelConfig(ModelConfigInput{Name: "", APIBase: "https://api.example/v1"}) == nil {
		t.Fatal("empty model name should fail")
	}
	if ValidModelConfig(ModelConfigInput{Name: "默认", APIBase: "https://api.example/v1"}) != nil {
		t.Fatal("valid model should pass")
	}
	if ValidWorkflow(WorkflowInput{Name: "报价摘要", Status: WorkflowPublished}) != nil {
		t.Fatal("published workflow should pass")
	}
	if ValidWorkflow(WorkflowInput{Name: "x", Status: "running"}) == nil {
		t.Fatal("unknown workflow status should fail")
	}
	if ValidNode(NodeInput{Name: "模型", NodeType: "unsupported"}) == nil {
		t.Fatal("unknown node type should fail")
	}
	if ValidKnowledgeItem(KnowledgeItemInput{Title: "FAQ", Content: "内容"}) != nil {
		t.Fatal("knowledge item should pass")
	}
	if ValidMessage(ChatMessageInput{Role: "robot", Content: "hi"}) == nil {
		t.Fatal("unknown chat role should fail")
	}
}
