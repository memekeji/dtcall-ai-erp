package oameeting

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var (
	ErrNotFound     = errors.New("meeting not found")
	ErrForbidden    = errors.New("meeting access denied")
	ErrRoomConflict = errors.New("meeting room is occupied")
)

type User struct {
	ID         int64  `json:"id"`
	Name       string `json:"name"`
	Department string `json:"department"`
}

type Room struct {
	ID               int64  `json:"id"`
	Title            string `json:"title"`
	Code             string `json:"code"`
	Location         string `json:"location"`
	Capacity         int    `json:"capacity"`
	HasProjector     bool   `json:"has_projector"`
	HasWhiteboard    bool   `json:"has_whiteboard"`
	HasTV            bool   `json:"has_tv"`
	HasPhone         bool   `json:"has_phone"`
	HasWiFi          bool   `json:"has_wifi"`
	EquipmentDisplay string `json:"equipment_display"`
}

type Meeting struct {
	ID             int64    `json:"id"`
	Title          string   `json:"title"`
	MeetingType    string   `json:"meeting_type"`
	MeetingDate    string   `json:"meeting_date"`
	EndTime        string   `json:"meeting_end_time"`
	HostID         int64    `json:"host_id"`
	HostName       string   `json:"host_name"`
	RecorderID     int64    `json:"recorder_id"`
	RecorderName   string   `json:"recorder_name"`
	RoomID         int64    `json:"room_id"`
	Room           string   `json:"room"`
	Location       string   `json:"location"`
	JoinNames      string   `json:"join_names"`
	ParticipantIDs []int64  `json:"participant_ids"`
	Content        string   `json:"content"`
	Summary        string   `json:"summary"`
	Resolution     string   `json:"resolution"`
	ActionItems    []string `json:"action_items"`
	AudioFile      string   `json:"audio_file"`
	Status         string   `json:"status"`
}

type Input struct {
	Title, MeetingType, Content, Location string
	MeetingDate, EndTime                  time.Time
	RoomID                                int64
	ParticipantIDs                        []int64
}

type TemporaryInput struct {
	Title       string
	MeetingDate time.Time
}

type Filter struct{ Search, HostID, DateFrom, DateTo string }

type Store interface {
	List(context.Context, int64, Filter) ([]Meeting, int, error)
	Detail(context.Context, int64, int64) (Meeting, error)
	Create(context.Context, int64, Input) (Meeting, error)
	CreateTemporary(context.Context, int64, TemporaryInput) (Meeting, error)
	UpdateSummary(context.Context, int64, int64, string, string) error
	UpdateAudio(context.Context, int64, int64, string) error
	Delete(context.Context, int64, int64) error
	Rooms(context.Context) ([]Room, error)
	Users(context.Context) ([]User, error)
}

type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
	uploadRoot  string
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithUploadRoot(value string) Option       { return func(h *Handler) { h.uploadRoot = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, uploadRoot: "media"}
	for _, option := range options {
		option(&h)
	}
	return h
}
