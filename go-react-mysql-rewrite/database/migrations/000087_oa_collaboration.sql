CREATE TABLE IF NOT EXISTS oa_meeting_room (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name VARCHAR(100) NOT NULL,
  code VARCHAR(50) NOT NULL,
  location VARCHAR(200) NOT NULL DEFAULT '',
  capacity INT NOT NULL DEFAULT 10,
  has_projector TINYINT(1) NOT NULL DEFAULT 0,
  has_whiteboard TINYINT(1) NOT NULL DEFAULT 0,
  has_tv TINYINT(1) NOT NULL DEFAULT 0,
  has_phone TINYINT(1) NOT NULL DEFAULT 0,
  has_wifi TINYINT(1) NOT NULL DEFAULT 1,
  equipment_list TEXT NULL,
  description TEXT NULL,
  manager_id BIGINT UNSIGNED NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'active',
  is_deleted TINYINT(1) NOT NULL DEFAULT 0,
  deleted_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uk_oa_meeting_room_code (code),
  KEY idx_oa_meeting_room_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS oa_meeting_record (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title VARCHAR(255) NOT NULL,
  meeting_type VARCHAR(20) NOT NULL DEFAULT 'regular',
  meeting_date DATETIME NOT NULL,
  meeting_end_time DATETIME NOT NULL,
  duration INT NOT NULL DEFAULT 60,
  room_id BIGINT UNSIGNED NULL,
  location VARCHAR(200) NOT NULL DEFAULT '',
  host_id BIGINT UNSIGNED NULL,
  recorder_id BIGINT UNSIGNED NULL,
  content TEXT NULL,
  summary TEXT NULL,
  resolution TEXT NULL,
  action_items TEXT NULL,
  attachments TEXT NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'confirmed',
  is_deleted TINYINT(1) NOT NULL DEFAULT 0,
  deleted_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  KEY idx_oa_meeting_date (meeting_date),
  KEY idx_oa_meeting_room_time (room_id, meeting_date, meeting_end_time),
  KEY idx_oa_meeting_host (host_id),
  KEY idx_oa_meeting_recorder (recorder_id),
  CONSTRAINT fk_oa_meeting_room FOREIGN KEY (room_id) REFERENCES oa_meeting_room(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS oa_meeting_record_participants (
  meetingrecord_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (meetingrecord_id, user_id),
  CONSTRAINT fk_oa_meeting_participant_record FOREIGN KEY (meetingrecord_id) REFERENCES oa_meeting_record(id) ON DELETE CASCADE,
  CONSTRAINT fk_oa_meeting_participant_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS oa_meeting_record_attendees (
  meetingrecord_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (meetingrecord_id, user_id),
  CONSTRAINT fk_oa_meeting_attendee_record FOREIGN KEY (meetingrecord_id) REFERENCES oa_meeting_record(id) ON DELETE CASCADE,
  CONSTRAINT fk_oa_meeting_attendee_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS oa_meeting_record_shared_users (
  meetingrecord_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (meetingrecord_id, user_id),
  CONSTRAINT fk_oa_meeting_shared_record FOREIGN KEY (meetingrecord_id) REFERENCES oa_meeting_record(id) ON DELETE CASCADE,
  CONSTRAINT fk_oa_meeting_shared_user FOREIGN KEY (user_id) REFERENCES mimu_admin(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
