package crmcommercial

import "testing"

func TestQuoteLifecycleRequiresVersionAndIsIdempotentAfterConversion(t *testing.T) {
	quote := Quote{ID: 9, Status: QuoteDraft, Version: 2, TotalAmount: "120.00"}
	if err := TransitionQuote(&quote, QuoteSubmitted, quote.Version); err != nil {
		t.Fatalf("submit: %v", err)
	}
	if err := TransitionQuote(&quote, QuoteApproved, quote.Version); err != nil {
		t.Fatalf("approve: %v", err)
	}
	if err := TransitionQuote(&quote, QuoteAccepted, quote.Version); err != nil {
		t.Fatalf("accept: %v", err)
	}
	first, err := ConvertQuote(&quote, quote.Version)
	if err != nil || first.OrderNumber == "" || first.ContractNumber == "" {
		t.Fatalf("convert: %#v %v", first, err)
	}
	second, err := ConvertQuote(&quote, quote.Version)
	if err != nil || second != first {
		t.Fatalf("conversion must be idempotent: %#v %#v %v", first, second, err)
	}
}

func TestOpportunityRejectsBackwardClosedStageAndQuoteLineAmount(t *testing.T) {
	opportunity := Opportunity{ID: 4, Stage: "won", Version: 1}
	if err := TransitionOpportunity(&opportunity, "proposal", 1); err == nil {
		t.Fatal("won opportunity must be terminal")
	}
	if _, err := NewQuoteLine(QuoteLineInput{ProductName: "A", Quantity: "0", UnitPrice: "10"}); err == nil {
		t.Fatal("non-positive quantity must be rejected")
	}
	if _, err := NewQuoteLine(QuoteLineInput{ProductName: "A", Quantity: "2", UnitPrice: "10", DiscountRate: "1.1"}); err == nil {
		t.Fatal("discount above one must be rejected")
	}
}
