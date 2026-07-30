package home

import (
	"context"
	"errors"
	"time"
)

var ErrNotFound = errors.New("quick menu not found")

type QuickMenu struct {
	ID         int64
	Title      string
	Src        string
	Icon       string
	UseCount   int64
	Pinned     bool
	PinSort    int
	LastUsedAt time.Time
}

type Store interface {
	List(context.Context, int64) ([]QuickMenu, error)
	GetMenu(context.Context, int64) (QuickMenu, error)
	RecordUsage(context.Context, int64, int64) (QuickMenu, error)
	SetPinned(context.Context, int64, int64, bool) (QuickMenu, error)
}
