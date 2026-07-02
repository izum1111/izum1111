CREATE TABLE IF NOT EXISTS rag_entries (
  id VARCHAR(32) PRIMARY KEY,
  date VARCHAR(10) NOT NULL,
  kind VARCHAR(64) NOT NULL DEFAULT 'misc',
  title VARCHAR(512) NOT NULL,
  text TEXT NOT NULL,
  tags JSON,
  refs JSON,
  importance FLOAT NOT NULL DEFAULT 0.5,
  scope VARCHAR(64) NOT NULL DEFAULT 'world',
  embedding_status VARCHAR(20) NOT NULL DEFAULT 'pending',
  embedding_model VARCHAR(128) DEFAULT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_rag_date (date DESC),
  INDEX idx_rag_scope_date (scope, date DESC),
  INDEX idx_rag_kind (kind),
  INDEX idx_rag_importance (importance DESC),
  INDEX idx_rag_scope_kind (scope, kind),
  CONSTRAINT chk_rag_importance CHECK (importance >= 0.0 AND importance <= 1.0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS world_events (
  id VARCHAR(32) PRIMARY KEY,
  date VARCHAR(10) NOT NULL,
  time VARCHAR(5) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  source VARCHAR(64) NOT NULL DEFAULT 'system',
  type VARCHAR(128) NOT NULL DEFAULT 'event',
  title VARCHAR(512) NOT NULL,
  summary TEXT NOT NULL,
  mood_delta JSON,
  world_delta JSON,
  visibility JSON NOT NULL,
  importance FLOAT NOT NULL DEFAULT 0.5,
  sensitivity VARCHAR(20) NOT NULL DEFAULT 'normal',
  caused_by JSON,
  effects JSON,
  tags JSON,
  raw_ref JSON,
  scope VARCHAR(64) NOT NULL DEFAULT 'world',
  INDEX idx_events_date_time (date DESC, time DESC),
  INDEX idx_events_source (source, date DESC),
  INDEX idx_events_date_importance (date, importance DESC),
  INDEX idx_events_scope_date (scope, date DESC),
  INDEX idx_events_sensitivity (sensitivity),
  CONSTRAINT chk_events_importance CHECK (importance >= 0.0 AND importance <= 1.0),
  CONSTRAINT chk_events_sensitivity CHECK (
    sensitivity IN ('public', 'normal', 'private', 'secret', 'unsafe')
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS event_entities (
  event_id VARCHAR(32) NOT NULL,
  kind VARCHAR(32) NOT NULL,
  entity_id VARCHAR(128) NOT NULL,
  entity_name VARCHAR(256) NOT NULL DEFAULT '',
  PRIMARY KEY (event_id, kind, entity_id),
  INDEX idx_entity_lookup (kind, entity_id),
  INDEX idx_entity_name (entity_name),
  FOREIGN KEY (event_id) REFERENCES world_events(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS event_causes (
  parent_id VARCHAR(32) NOT NULL,
  child_id VARCHAR(32) NOT NULL,
  PRIMARY KEY (parent_id, child_id),
  INDEX idx_cause_parent (parent_id),
  INDEX idx_cause_child (child_id),
  FOREIGN KEY (child_id) REFERENCES world_events(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS proactive_candidates (
  id VARCHAR(32) PRIMARY KEY,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  date VARCHAR(10) NOT NULL,
  source VARCHAR(64) NOT NULL DEFAULT 'world_event',
  source_ids JSON,
  target_user_id VARCHAR(128) DEFAULT '',
  target_session_id VARCHAR(256) DEFAULT '',
  title VARCHAR(512) NOT NULL,
  message_seed TEXT NOT NULL,
  intent VARCHAR(32) DEFAULT 'share',
  importance FLOAT DEFAULT 0.5,
  urgency FLOAT DEFAULT 0.3,
  emotional_value FLOAT DEFAULT 0.5,
  disturbance_risk FLOAT DEFAULT 0.28,
  privacy_risk FLOAT DEFAULT 0.18,
  repeat_risk FLOAT DEFAULT 0.18,
  visibility JSON NOT NULL,
  sensitivity VARCHAR(20) DEFAULT 'normal',
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  review JSON,
  event_preview JSON,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  status_reason VARCHAR(256) DEFAULT '',
  INDEX idx_pc_status (status, created_at DESC),
  INDEX idx_pc_date (date, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS proactive_audit (
  id VARCHAR(32) PRIMARY KEY,
  date VARCHAR(10) NOT NULL,
  time VARCHAR(8) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  candidate_id VARCHAR(32) NOT NULL,
  source_ids JSON,
  action VARCHAR(64) NOT NULL,
  reason VARCHAR(256) DEFAULT '',
  decision JSON,
  target_session_id VARCHAR(256) DEFAULT '',
  candidate JSON NOT NULL,
  INDEX idx_audit_date (date DESC, time DESC),
  INDEX idx_audit_candidate (candidate_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS embedding_cache (
  text_hash VARCHAR(64) PRIMARY KEY,
  text_preview VARCHAR(256) NOT NULL DEFAULT '',
  embedding JSON NOT NULL,
  model VARCHAR(128) NOT NULL,
  dim INT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_embed_model (model)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS migration_history (
  version VARCHAR(64) PRIMARY KEY,
  applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  changes JSON
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
