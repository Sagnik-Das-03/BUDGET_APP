-- The tables and indexes a fresh database of v1.69 had (its models, created by SQLAlchemy).
CREATE TABLE accounts (
	id INTEGER NOT NULL,
	name VARCHAR(64) NOT NULL,
	account_type VARCHAR(32) NOT NULL,
	is_active BOOLEAN NOT NULL,
	is_default BOOLEAN NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (name)
);
CREATE TABLE ai_rounds (
	id INTEGER NOT NULL,
	words INTEGER NOT NULL,
	"before" INTEGER NOT NULL,
	"after" INTEGER NOT NULL,
	seconds FLOAT NOT NULL,
	detail TEXT,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE ai_rules (
	id INTEGER NOT NULL,
	phrase VARCHAR(80) NOT NULL,
	text VARCHAR(80) NOT NULL,
	category_id INTEGER NOT NULL,
	model_right INTEGER NOT NULL,
	model_wrong INTEGER NOT NULL,
	data_right INTEGER NOT NULL,
	data_wrong INTEGER NOT NULL,
	said BOOLEAN,
	uses INTEGER NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_ai_rule UNIQUE (phrase, category_id),
	FOREIGN KEY(category_id) REFERENCES categories (id)
);
CREATE TABLE app_settings (
	"key" VARCHAR(64) NOT NULL,
	value VARCHAR(255) NOT NULL,
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY ("key")
);
CREATE TABLE ask_corrections (
	id INTEGER NOT NULL,
	question TEXT NOT NULL,
	wrong_query_json TEXT,
	note TEXT,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE balance_checks (
	id INTEGER NOT NULL,
	account_id INTEGER NOT NULL,
	date DATE NOT NULL,
	balance INTEGER NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_balance_check_account_date UNIQUE (account_id, date),
	FOREIGN KEY(account_id) REFERENCES accounts (id)
);
CREATE TABLE budgets (
	id INTEGER NOT NULL,
	category_id INTEGER NOT NULL,
	period_key VARCHAR(7),
	goal_amount INTEGER NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_budget_category_period UNIQUE (category_id, period_key),
	FOREIGN KEY(category_id) REFERENCES categories (id)
);
CREATE TABLE categories (
	id INTEGER NOT NULL,
	name VARCHAR(64) NOT NULL,
	color_hex VARCHAR(7) NOT NULL,
	is_active BOOLEAN NOT NULL,
	counts_as_expense BOOLEAN NOT NULL,
	is_essential BOOLEAN NOT NULL,
	group_id INTEGER,
	is_income BOOLEAN NOT NULL,
	is_transfer BOOLEAN NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (name),
	FOREIGN KEY(group_id) REFERENCES category_groups (id)
);
CREATE TABLE category_groups (
	id INTEGER NOT NULL,
	"key" VARCHAR(40) NOT NULL,
	name VARCHAR(64) NOT NULL,
	color_hex VARCHAR(7) NOT NULL,
	counts_as_expense BOOLEAN NOT NULL,
	built_in BOOLEAN NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE ("key")
);
CREATE TABLE chat_messages (
	id INTEGER NOT NULL,
	thread_id INTEGER NOT NULL,
	question TEXT NOT NULL,
	answer TEXT NOT NULL,
	duration_sec FLOAT,
	query_json TEXT,
	feedback VARCHAR(16),
	feedback_note TEXT,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(thread_id) REFERENCES chat_threads (id)
);
CREATE TABLE chat_threads (
	id INTEGER NOT NULL,
	title VARCHAR(120) NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE debt_checks (
	id INTEGER NOT NULL,
	debt_id INTEGER NOT NULL,
	date DATE NOT NULL,
	owed INTEGER NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_debt_check_debt_date UNIQUE (debt_id, date),
	FOREIGN KEY(debt_id) REFERENCES debts (id)
);
CREATE TABLE debts (
	id INTEGER NOT NULL,
	name VARCHAR(64) NOT NULL,
	category VARCHAR(64),
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (name)
);
CREATE TABLE dismissed_recurring_incomes (
	id INTEGER NOT NULL,
	amount INTEGER NOT NULL,
	period_key VARCHAR(7) NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_dismissed_recurring_income UNIQUE (amount, period_key)
);
CREATE TABLE import_drafts (
	id INTEGER NOT NULL,
	file_name VARCHAR(255) NOT NULL,
	kind VARCHAR(64) NOT NULL,
	account VARCHAR(120),
	remembered VARCHAR(120),
	skipped_rows INTEGER NOT NULL,
	total_rows INTEGER NOT NULL,
	rows TEXT NOT NULL,
	undo TEXT,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE kpi_definitions (
	id INTEGER NOT NULL,
	name VARCHAR(64) NOT NULL,
	formula VARCHAR(300) NOT NULL,
	format VARCHAR(20) NOT NULL,
	description VARCHAR(300),
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE monthly_periods (
	id INTEGER NOT NULL,
	period_key VARCHAR(7) NOT NULL,
	label VARCHAR(32) NOT NULL,
	sheet_gid INTEGER,
	discovered_from_sheet BOOLEAN NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (period_key)
);
CREATE TABLE saved_views (
	id INTEGER NOT NULL,
	name VARCHAR(120) NOT NULL,
	filters TEXT NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	sheet_gid INTEGER,
	PRIMARY KEY (id)
);
CREATE TABLE savings_goals (
	id INTEGER NOT NULL,
	period_key VARCHAR(7),
	goal_amount INTEGER NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE split_links (
	id INTEGER NOT NULL,
	transaction_id VARCHAR(32) NOT NULL,
	split_of VARCHAR(32) NOT NULL,
	original_amount INTEGER NOT NULL,
	original_category VARCHAR(64) NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE TABLE sync_logs (
	id INTEGER NOT NULL,
	timestamp DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	level VARCHAR(5) NOT NULL,
	message VARCHAR(500) NOT NULL,
	details TEXT,
	PRIMARY KEY (id)
);
CREATE TABLE sync_meta (
	id INTEGER NOT NULL,
	spreadsheet_id VARCHAR(64) NOT NULL,
	sheet_name VARCHAR(64) NOT NULL,
	sheet_gid INTEGER,
	last_synced_at DATETIME,
	last_row_count INTEGER NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_sync_meta_sheet UNIQUE (spreadsheet_id, sheet_name)
);
CREATE TABLE transactions (
	id INTEGER NOT NULL,
	transaction_id VARCHAR(32) NOT NULL,
	date DATE NOT NULL,
	description VARCHAR(255) NOT NULL,
	amount INTEGER NOT NULL,
	transaction_type VARCHAR(7) NOT NULL,
	category_id INTEGER NOT NULL,
	account_id INTEGER NOT NULL,
	period_key VARCHAR(7) NOT NULL,
	raw_category VARCHAR(64),
	notes TEXT,
	source VARCHAR(13) NOT NULL,
	phone_queue_id VARCHAR(32),
	row_hint INTEGER,
	content_hash VARCHAR(64) NOT NULL,
	last_synced_hash VARCHAR(64),
	last_synced_at DATETIME,
	conflict_sheet_snapshot TEXT,
	sync_status VARCHAR(8) NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	deleted_at DATETIME,
	PRIMARY KEY (id),
	FOREIGN KEY(category_id) REFERENCES categories (id),
	FOREIGN KEY(account_id) REFERENCES accounts (id)
);
CREATE TABLE transfer_dismissals (
	id INTEGER NOT NULL,
	transaction_id VARCHAR(32) NOT NULL,
	other_profile VARCHAR(64) NOT NULL,
	other_transaction_id VARCHAR(32) NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (transaction_id, other_profile, other_transaction_id)
);
CREATE TABLE transfer_links (
	id INTEGER NOT NULL,
	transaction_id VARCHAR(32) NOT NULL,
	other_profile VARCHAR(64) NOT NULL,
	other_transaction_id VARCHAR(32) NOT NULL,
	previous_category VARCHAR(64) NOT NULL,
	created_by_pairing BOOLEAN NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id)
);
CREATE INDEX ix_ai_rules_phrase ON ai_rules (phrase);
CREATE INDEX ix_balance_checks_account_id ON balance_checks (account_id);
CREATE INDEX ix_chat_messages_thread_id ON chat_messages (thread_id);
CREATE INDEX ix_debt_checks_debt_id ON debt_checks (debt_id);
CREATE INDEX ix_split_links_split_of ON split_links (split_of);
CREATE UNIQUE INDEX ix_split_links_transaction_id ON split_links (transaction_id);
CREATE INDEX ix_sync_logs_timestamp ON sync_logs (timestamp);
CREATE INDEX ix_transactions_date ON transactions (date);
CREATE INDEX ix_transactions_period_key ON transactions (period_key);
CREATE INDEX ix_transactions_phone_queue_id ON transactions (phone_queue_id);
CREATE INDEX ix_transactions_sync_status ON transactions (sync_status);
CREATE UNIQUE INDEX ix_transactions_transaction_id ON transactions (transaction_id);
CREATE INDEX ix_transfer_dismissals_transaction_id ON transfer_dismissals (transaction_id);
CREATE UNIQUE INDEX ix_transfer_links_transaction_id ON transfer_links (transaction_id);
