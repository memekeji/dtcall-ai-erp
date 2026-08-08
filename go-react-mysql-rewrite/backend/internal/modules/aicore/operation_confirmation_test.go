package aicore

import "testing"

func TestOperationConfirmationValidationAndTransitions(t *testing.T) {
	if ValidOperationConfirmation(OperationConfirmationInput{Intent: "DATA_UPDATE", Action: "update_customer"}) != nil {
		t.Fatal("expected valid operation confirmation")
	}
	if ValidOperationConfirmation(OperationConfirmationInput{Action: "update_customer"}) == nil {
		t.Fatal("expected intent validation")
	}
	if OperationConfirmationAction("pending", "confirm") != nil || OperationConfirmationAction("pending", "cancel") != nil {
		t.Fatal("expected pending actions")
	}
	if OperationConfirmationAction("confirmed", "confirm") == nil || OperationConfirmationAction("pending", "execute") == nil {
		t.Fatal("expected invalid transitions")
	}
}
