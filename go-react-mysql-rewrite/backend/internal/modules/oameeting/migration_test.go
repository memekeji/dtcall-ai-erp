package oameeting

import (
	"os"
	"path/filepath"
	"testing"
)

func TestOAMeetingMigrationDefinesMeetingAndMessageTables(t *testing.T) {
	path := filepath.Join("..", "..", "..", "..", "database", "migrations", "000087_oa_collaboration.sql")
	contents, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("OA 协作迁移缺失: %v", err)
	}
	for _, table := range []string{"oa_meeting_room", "oa_meeting_record", "oa_meeting_record_participants"} {
		if !contains(string(contents), table) {
			t.Fatalf("迁移未定义 %s", table)
		}
	}
}

func TestOAMeetingAudioMigrationDefinesPersistentAudioFields(t *testing.T) {
	path := filepath.Join("..", "..", "..", "..", "database", "migrations", "000093_oa_meeting_audio.sql")
	contents, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("OA 会议录音迁移缺失: %v", err)
	}
	for _, column := range []string{"audio_file", "ai_generated_summary", "ai_transcript"} {
		if !contains(string(contents), column) {
			t.Fatalf("会议录音迁移未定义 %s", column)
		}
	}
}

func contains(value, needle string) bool {
	return len(needle) == 0 || (len(value) >= len(needle) && index(value, needle) >= 0)
}

func index(value, needle string) int {
	for i := 0; i+len(needle) <= len(value); i++ {
		if value[i:i+len(needle)] == needle {
			return i
		}
	}
	return -1
}
