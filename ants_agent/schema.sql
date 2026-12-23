-- Mémoire de l'agent (SQLite ; compatible PostgreSQL/Supabase à peu de chose près : remplace AUTOINCREMENT par bigserial).
CREATE TABLE IF NOT EXISTS screens (          -- carte du jeu, construite en explorant
  name TEXT PRIMARY KEY, summary TEXT, kind TEXT DEFAULT 'unknown',
  visits INTEGER DEFAULT 0, first_seen REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS transitions (      -- « depuis tel écran, en touchant tel bouton, on arrive là »
  from_screen TEXT, via_label TEXT, to_screen TEXT, count INTEGER DEFAULT 0, ok_count INTEGER DEFAULT 0,
  PRIMARY KEY (from_screen, via_label, to_screen));
CREATE TABLE IF NOT EXISTS steps (            -- journal complet de chaque action
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, goal TEXT, screen TEXT, action TEXT, label TEXT,
  x INTEGER, y INTEGER, spends TEXT, reason TEXT, verdict TEXT, changed INTEGER, dry INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_steps_ts ON steps(ts);
CREATE TABLE IF NOT EXISTS lessons (          -- ce que l'agent a appris (erreurs, astuces), relu à chaque décision
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, screen TEXT, text TEXT UNIQUE, hits INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS timers (           -- fin des constructions, recherches, explorations…
  name TEXT PRIMARY KEY, ready_at REAL, updated REAL);
CREATE TABLE IF NOT EXISTS goals (            -- objectifs récurrents choisis par le code (le modèle décide du « comment »)
  name TEXT PRIMARY KEY, description TEXT, priority INTEGER, cooldown_s INTEGER,
  last_done REAL DEFAULT 0, fails INTEGER DEFAULT 0, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS calls (day TEXT PRIMARY KEY, count INTEGER DEFAULT 0);   -- budget d'appels au modèle
