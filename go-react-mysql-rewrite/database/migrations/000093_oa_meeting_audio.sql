ALTER TABLE oa_meeting_record
  ADD COLUMN IF NOT EXISTS audio_file VARCHAR(500) NULL AFTER attachments,
  ADD COLUMN IF NOT EXISTS ai_generated_summary TEXT NULL AFTER audio_file,
  ADD COLUMN IF NOT EXISTS ai_transcript LONGTEXT NULL AFTER ai_generated_summary;
