-- Schéma databáze vytvořené veřejnou verzí Manažer BOZP 4.3.1.
-- Zdroj: izolované první spuštění Manazer-BOZP-4.3.1-x86_64.AppImage.
-- Neobsahuje uživatelská data.
PRAGMA foreign_keys=OFF;
BEGIN TRANSACTION;
CREATE TABLE persons (
	id INTEGER NOT NULL, 
	title_before VARCHAR(50) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	title_after VARCHAR(50) NOT NULL, 
	organization VARCHAR(200) NOT NULL, 
	job_title VARCHAR(150) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	is_employee BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE responsibility_roles (
	id INTEGER NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO responsibility_roles VALUES(1,'Vedoucí provozu','',1,'2026-12-19 19:19:38.723632');
INSERT INTO responsibility_roles VALUES(2,'Vedoucí údržby','',1,'2026-12-19 19:19:38.723889');
INSERT INTO responsibility_roles VALUES(3,'Mistr','',1,'2026-12-19 19:19:38.723966');
INSERT INTO responsibility_roles VALUES(4,'OZO BOZP','',1,'2026-12-19 19:19:38.724027');
INSERT INTO responsibility_roles VALUES(5,'Personalista','',1,'2026-12-19 19:19:38.724084');
CREATE TABLE employers (
	id INTEGER NOT NULL, 
	ico VARCHAR(20) NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	address VARCHAR(300) NOT NULL, 
	nace VARCHAR(50) NOT NULL, 
	abbreviation VARCHAR(32) NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE workplaces (
	id INTEGER NOT NULL, 
	parent_id INTEGER, 
	item_type VARCHAR(32) NOT NULL, 
	name VARCHAR(150) NOT NULL, 
	address VARCHAR(250) NOT NULL, 
	note VARCHAR(250) NOT NULL, 
	active BOOLEAN NOT NULL, 
	audit_enabled BOOLEAN NOT NULL, 
	audit_interval_months INTEGER NOT NULL, 
	preferred_months_json TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_id) REFERENCES workplaces (id)
);
CREATE TABLE exposed_groups (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
INSERT INTO exposed_groups VALUES(1,'Zaměstnanci daného pracoviště','',1,1,'2026-12-19 19:19:38.738184','2026-12-19 19:19:38.738184');
INSERT INTO exposed_groups VALUES(2,'Dodavatelé','',1,2,'2026-12-19 19:19:38.738184','2026-12-19 19:19:38.738184');
CREATE TABLE findings (
	id INTEGER NOT NULL, 
	entity_type VARCHAR(50) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	finding_type VARCHAR(30) NOT NULL, 
	reference_label VARCHAR(100) NOT NULL, 
	description TEXT NOT NULL, 
	source_area_label VARCHAR(150) NOT NULL, 
	source_section_label VARCHAR(150) NOT NULL, 
	source_control_point_id VARCHAR(80) NOT NULL, 
	source_control_point_label VARCHAR(200) NOT NULL, 
	recommended_action TEXT NOT NULL, 
	due_date DATE, 
	responsible_person_id INTEGER, 
	responsible_person_name VARCHAR(150) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	resolved_at DATE, 
	resolution_note TEXT NOT NULL, 
	display_order INTEGER NOT NULL, 
	task_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE finding_status_events (
	id INTEGER NOT NULL, 
	finding_id INTEGER NOT NULL, 
	old_status VARCHAR(30) NOT NULL, 
	new_status VARCHAR(30) NOT NULL, 
	changed_at DATETIME NOT NULL, 
	origin VARCHAR(30) NOT NULL, 
	resolved_at_before DATE, 
	resolved_at_after DATE, 
	PRIMARY KEY (id)
);
CREATE TABLE tasks (
	id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	priority VARCHAR(30) NOT NULL, 
	due_date DATE, 
	remind_from DATE, 
	responsible_person VARCHAR(150) NOT NULL, 
	responsible_person_id INTEGER, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	completed BOOLEAN NOT NULL, 
	completed_date DATE, 
	requires_verification BOOLEAN NOT NULL, 
	check_due_date DATE, 
	checked_date DATE, 
	checked_by_id INTEGER, 
	checked_by_name VARCHAR(150) NOT NULL, 
	canceled BOOLEAN NOT NULL, 
	note TEXT NOT NULL, 
	source_module VARCHAR(50) NOT NULL, 
	source_record_id INTEGER, 
	task_type VARCHAR(50) NOT NULL, 
	source_check_code VARCHAR(100) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE attachments (
	id INTEGER NOT NULL, 
	entity_type VARCHAR(50) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	original_path VARCHAR(500) NOT NULL, 
	stored_path VARCHAR(500) NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE legal_documents (
	id INTEGER NOT NULL, 
	document_type VARCHAR(50) NOT NULL, 
	number VARCHAR(100) NOT NULL, 
	year INTEGER, 
	title VARCHAR(300) NOT NULL, 
	short_title VARCHAR(150) NOT NULL, 
	valid_from DATE, 
	valid_to DATE, 
	effective_from DATE, 
	effective_to DATE, 
	source_url VARCHAR(500) NOT NULL, 
	local_file_path VARCHAR(500) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	included_in_processes BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audits (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	year INTEGER, 
	planned_month INTEGER, 
	audit_date DATE, 
	started_at DATE, 
	finished_at DATE, 
	expected_end_date DATE, 
	status VARCHAR(30) NOT NULL, 
	audit_type VARCHAR(30) NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	program_id INTEGER, 
	program_visit_id INTEGER, 
	silne_stranky TEXT NOT NULL, 
	methodology_source VARCHAR(30), 
	questions_frozen_at DATETIME, 
	methodology_generation VARCHAR(80), 
	snapshot_question_count INTEGER, 
	snapshot_integrity_hash VARCHAR(64), 
	changes_since_last TEXT, 
	conclusion_text TEXT, 
	lead_auditor_recommendation TEXT, 
	lead_auditor_recommendation_results_signature VARCHAR(64), 
	support_snapshot_count INTEGER, 
	support_integrity_hash VARCHAR(64), 
	notes_mode VARCHAR(40), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_commission_members (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	record_type VARCHAR(40) NOT NULL, 
	thp_worker_id INTEGER, 
	person_id INTEGER, 
	display_name VARCHAR(200) NOT NULL, 
	role_text VARCHAR(150), 
	note_text VARCHAR(250), 
	display_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_programs (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	date_from DATE, 
	date_to DATE, 
	status VARCHAR(30) NOT NULL, 
	standards_json TEXT NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	approved_at DATETIME, 
	closed_at DATETIME, 
	manual_planning BOOLEAN NOT NULL, 
	previous_program_id INTEGER, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_program_workplaces (
	id INTEGER NOT NULL, 
	program_id INTEGER NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	audit_interval_months INTEGER NOT NULL, 
	preferred_months_json TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	note TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_program_visits (
	id INTEGER NOT NULL, 
	program_id INTEGER NOT NULL, 
	workplace_id INTEGER, 
	planned_year INTEGER, 
	planned_month INTEGER, 
	planned_date DATE, 
	status VARCHAR(30) NOT NULL, 
	audit_id INTEGER, 
	note TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_program_visit_processes (
	id INTEGER NOT NULL, 
	visit_id INTEGER NOT NULL, 
	process_id VARCHAR(80) NOT NULL, 
	process_name VARCHAR(250) NOT NULL, 
	standards_json TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	audit_id INTEGER, 
	completed_at DATETIME, 
	note TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_question_snapshots (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	process_id VARCHAR(80) NOT NULL, 
	process_name VARCHAR(250) NOT NULL, 
	section_id VARCHAR(80) NOT NULL, 
	section_name VARCHAR(250) NOT NULL, 
	assertion_id VARCHAR(80) NOT NULL, 
	assertion_text TEXT NOT NULL, 
	verification_type VARCHAR(40) NOT NULL, 
	severity VARCHAR(30) NOT NULL, 
	question_kind VARCHAR(40) NOT NULL, 
	display_order INTEGER NOT NULL, 
	is_in_scope BOOLEAN, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_question_snapshot_key UNIQUE (audit_id, process_id, section_id, assertion_id)
);
CREATE TABLE audit_extraordinary_questions (
	id INTEGER NOT NULL, 
	question_text TEXT NOT NULL, 
	assigned_by VARCHAR(200) NOT NULL, 
	assigned_on DATE, 
	note TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	process_id VARCHAR(120), 
	process_name VARCHAR(300) NOT NULL, 
	severity VARCHAR(40), 
	verification_type VARCHAR(40), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_extraordinary_question_targets (
	id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	workplace_id INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	assigned_audit_id INTEGER, 
	verified_audit_id INTEGER, 
	verified_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_extraordinary_question_target UNIQUE (question_id, workplace_id)
);
CREATE TABLE audit_scope_processes (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	process_id VARCHAR(80) NOT NULL, 
	process_name VARCHAR(250) NOT NULL, 
	display_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_scope_processes_audit_process UNIQUE (audit_id, process_id)
);
CREATE TABLE audit_section_summaries (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	process_id VARCHAR(80) NOT NULL, 
	section_id VARCHAR(80) NOT NULL, 
	summary_text TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_section_summaries_key UNIQUE (audit_id, process_id, section_id)
);
CREATE TABLE control_results (
	id INTEGER NOT NULL, 
	entity_type VARCHAR(50) NOT NULL, 
	entity_id INTEGER NOT NULL, 
	source_area_id VARCHAR(80) NOT NULL, 
	source_area_label VARCHAR(150) NOT NULL, 
	source_section_id VARCHAR(80) NOT NULL, 
	source_section_label VARCHAR(150) NOT NULL, 
	source_control_point_id VARCHAR(80) NOT NULL, 
	source_control_point_label VARCHAR(200) NOT NULL, 
	result VARCHAR(40) NOT NULL, 
	note TEXT NOT NULL, 
	shared_experience BOOLEAN NOT NULL, 
	photo_path VARCHAR(500) NOT NULL, 
	recorded_by_name VARCHAR(150) NOT NULL, 
	recorded_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_control_results_control_point UNIQUE (entity_type, entity_id, source_area_label, source_section_label, source_control_point_id)
);
CREATE TABLE bozp_inspections (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	year INTEGER, 
	planned_month INTEGER, 
	inspection_date DATE, 
	started_at DATE, 
	finished_at DATE, 
	expected_end_date DATE, 
	status VARCHAR(30) NOT NULL, 
	inspection_type VARCHAR(30) NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	silne_stranky TEXT NOT NULL, 
	doporuceni_vedouciho TEXT NOT NULL, 
	notes_mode VARCHAR(40), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE bozp_inspection_commission_members (
	id INTEGER NOT NULL, 
	inspection_id INTEGER NOT NULL, 
	record_type VARCHAR(40) NOT NULL, 
	thp_worker_id INTEGER, 
	person_id INTEGER, 
	display_name VARCHAR(200) NOT NULL, 
	role_text VARCHAR(150), 
	note_text VARCHAR(250), 
	display_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE periodic_activities (
	id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	place_kind VARCHAR(30) NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	place_text VARCHAR(200) NOT NULL, 
	responsible_person_id INTEGER, 
	responsible_person_name VARCHAR(150) NOT NULL, 
	next_due_date DATE, 
	repeat_every INTEGER NOT NULL, 
	repeat_unit VARCHAR(20) NOT NULL, 
	notify_every INTEGER NOT NULL, 
	notify_unit VARCHAR(20) NOT NULL, 
	next_from VARCHAR(20) NOT NULL, 
	calendar_start_year INTEGER, 
	calendar_start_month INTEGER, 
	calendar_interval_months INTEGER, 
	calendar_setup_required BOOLEAN NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE periodic_activity_occurrences (
	id INTEGER NOT NULL, 
	activity_id INTEGER NOT NULL, 
	planned_due_date DATE, 
	performed_at DATE NOT NULL, 
	performed_by_kind VARCHAR(20) NOT NULL, 
	performed_by_id INTEGER, 
	performed_by_name VARCHAR(150) NOT NULL, 
	result_note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE periodic_calendar_occurrences (
	id INTEGER NOT NULL, 
	activity_id INTEGER NOT NULL, 
	original_year INTEGER NOT NULL, 
	original_month INTEGER NOT NULL, 
	display_year INTEGER NOT NULL, 
	display_month INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	skip_reason TEXT NOT NULL, 
	task_id INTEGER, 
	meeting_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_periodic_calendar_occurrence_slot UNIQUE (activity_id, original_year, original_month)
);
CREATE TABLE yearly_plan_items (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	note TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	skip_reason TEXT NOT NULL, 
	task_id INTEGER, 
	meeting_id INTEGER, 
	repeat_every INTEGER NOT NULL, 
	repeat_unit VARCHAR(20) NOT NULL, 
	due_kind VARCHAR(30) NOT NULL, 
	due_day INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE yearly_plan_item_moves (
	id INTEGER NOT NULL, 
	item_id INTEGER NOT NULL, 
	from_year INTEGER NOT NULL, 
	from_month INTEGER NOT NULL, 
	to_year INTEGER NOT NULL, 
	to_month INTEGER NOT NULL, 
	moved_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE yearly_plan_month_status (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	processed_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_yearly_plan_month_status_year_month UNIQUE (year, month)
);
CREATE TABLE yearly_plan_occurrences (
	id INTEGER NOT NULL, 
	definition_id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	display_year INTEGER NOT NULL, 
	display_month INTEGER NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	skip_reason TEXT NOT NULL, 
	task_id INTEGER, 
	meeting_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_yearly_plan_occurrence_slot UNIQUE (definition_id, year, month)
);
CREATE TABLE meetings (
	id INTEGER NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	event_type VARCHAR(100) NOT NULL, 
	starts_at DATETIME, 
	ends_at DATETIME, 
	remind_from DATE, 
	location VARCHAR(250) NOT NULL, 
	organizer_person_id INTEGER, 
	organizer_source_type VARCHAR(40), 
	organizer_source_id INTEGER, 
	organizer_name VARCHAR(200) NOT NULL, 
	participant_ids_json TEXT NOT NULL, 
	participant_names TEXT NOT NULL, 
	external_participants_json TEXT NOT NULL, 
	agenda TEXT NOT NULL, 
	proceedings TEXT NOT NULL, 
	conclusions TEXT NOT NULL, 
	notes TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	priority VARCHAR(30) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE meeting_event_types (
	id INTEGER NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ozo_contracts (
	id INTEGER NOT NULL, 
	employer_name VARCHAR(250) NOT NULL, 
	ico VARCHAR(20) NOT NULL, 
	address VARCHAR(300) NOT NULL, 
	contact_person VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	contract_number VARCHAR(100) NOT NULL, 
	signed_on DATE, 
	valid_from DATE NOT NULL, 
	valid_to DATE, 
	indefinite BOOLEAN NOT NULL, 
	notify_before_value INTEGER NOT NULL, 
	notify_before_unit VARCHAR(20) NOT NULL, 
	services_scope TEXT NOT NULL, 
	note TEXT NOT NULL, 
	terminated_on DATE, 
	termination_reason TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ozo_persons (
	id INTEGER NOT NULL, 
	title_before VARCHAR(50) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	title_after VARCHAR(50) NOT NULL, 
	residence_address VARCHAR(300) NOT NULL, 
	exam_date DATE, 
	certificate_number VARCHAR(100) NOT NULL, 
	certificate_valid_to DATE, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE qualification_certificates (
	id INTEGER NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE external_audits (
	id INTEGER NOT NULL, 
	audit_type VARCHAR(40) NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	remind_from DATE, 
	organization_ico VARCHAR(20) NOT NULL, 
	organization_name VARCHAR(250) NOT NULL, 
	organization_address VARCHAR(500) NOT NULL, 
	organization_snapshot_json TEXT, 
	note TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE accidents (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	year INTEGER NOT NULL, 
	employee_first_name VARCHAR(100) NOT NULL, 
	employee_last_name VARCHAR(100) NOT NULL, 
	employee_personal_number VARCHAR(50) NOT NULL, 
	injury_type VARCHAR(250) NOT NULL, 
	injured_body_part VARCHAR(250) NOT NULL, 
	description TEXT NOT NULL, 
	measures_summary TEXT NOT NULL, 
	datum_zapisu DATE, 
	podatel_jmeno VARCHAR(150) NOT NULL, 
	podatel_email VARCHAR(150) NOT NULL, 
	podatel_telefon VARCHAR(80) NOT NULL, 
	podatel_pracovni_zarazeni VARCHAR(150) NOT NULL, 
	zamestnavatel_nazev VARCHAR(250) NOT NULL, 
	zamestnavatel_ico VARCHAR(20) NOT NULL, 
	zamestnavatel_adresa TEXT NOT NULL, 
	vrchni_dozor VARCHAR(150) NOT NULL, 
	hlavni_cinnost_zamestnavatele VARCHAR(250) NOT NULL, 
	dalsi_zamestnavatel_typ VARCHAR(150) NOT NULL, 
	dalsi_zamestnavatel_nazev VARCHAR(250) NOT NULL, 
	dalsi_zamestnavatel_ico VARCHAR(20) NOT NULL, 
	dalsi_zamestnavatel_adresa TEXT NOT NULL, 
	dalsi_zamestnavatel_cinnost VARCHAR(250) NOT NULL, 
	dalsi_zamestnavatel_poznamka TEXT NOT NULL, 
	jmeno_prijmeni VARCHAR(200) NOT NULL, 
	pohlavi VARCHAR(20) NOT NULL, 
	datum_narozeni DATE, 
	osobni_cislo VARCHAR(50) NOT NULL, 
	statni_obcanstvi VARCHAR(100) NOT NULL, 
	adresa_pobytu TEXT NOT NULL, 
	adresa_dorucovani TEXT NOT NULL, 
	telefon_email VARCHAR(200) NOT NULL, 
	zdravotni_pojistovna VARCHAR(150) NOT NULL, 
	vztah_k_zamestnavateli VARCHAR(250) NOT NULL, 
	vztah_k_zamestnavateli_detail TEXT NOT NULL, 
	den_vzniku_pravniho_vztahu DATE, 
	druh_vykonavane_prace VARCHAR(250) NOT NULL, 
	cz_isco_kod VARCHAR(50) NOT NULL, 
	cz_isco_nazev VARCHAR(250) NOT NULL, 
	dpn_od DATE, 
	dpn_do DATE, 
	druh_urazu VARCHAR(80) NOT NULL, 
	podezreni_trestny_cin VARCHAR(20) NOT NULL, 
	accident_date DATE, 
	accident_time VARCHAR(10) NOT NULL, 
	druh_zraneni TEXT NOT NULL, 
	zranena_cast_tela TEXT NOT NULL, 
	hromadny_uraz VARCHAR(20) NOT NULL, 
	celkovy_pocet_zranenych INTEGER NOT NULL, 
	cinnost_pri_urazu VARCHAR(250) NOT NULL, 
	misto_urazu TEXT NOT NULL, 
	popis_urazoveho_deje TEXT NOT NULL, 
	druh_a_rozsah_zraneni TEXT NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	pracoviste VARCHAR(250) NOT NULL, 
	charakteristika_pracoviste TEXT NOT NULL, 
	zdroj_urazu TEXT NOT NULL, 
	pricina_urazu TEXT NOT NULL, 
	uraz_pracoviste_zamestnavatele VARCHAR(20) NOT NULL, 
	subjekt_registrovan VARCHAR(20) NOT NULL, 
	ico_subjektu VARCHAR(20) NOT NULL, 
	adresa_sidla_subjektu TEXT NOT NULL, 
	ekonomicka_cinnost_subjektu VARCHAR(250) NOT NULL, 
	ekonomicka_cinnost_pracoviste VARCHAR(250) NOT NULL, 
	adresa_pracoviste TEXT NOT NULL, 
	okres_pracoviste VARCHAR(120) NOT NULL, 
	popis_pracoviste TEXT NOT NULL, 
	kontrola_alkohol VARCHAR(20) NOT NULL, 
	kontrola_alkohol_duvod_neprovedeni TEXT NOT NULL, 
	vysledek_kontroly_alkohol VARCHAR(50) NOT NULL, 
	mnozstvi_alkohol VARCHAR(50) NOT NULL, 
	kontrola_navykove_latky VARCHAR(20) NOT NULL, 
	kontrola_navykove_latky_duvod_neprovedeni TEXT NOT NULL, 
	vysledek_kontroly_navykove_latky VARCHAR(50) NOT NULL, 
	navykove_latky_popis TEXT NOT NULL, 
	porusene_predpisy TEXT NOT NULL, 
	opatreni TEXT NOT NULL, 
	svedci TEXT NOT NULL, 
	vyjadreni_svedku TEXT NOT NULL, 
	vyjadreni_oo TEXT NOT NULL, 
	zapsal_jmeno VARCHAR(150) NOT NULL, 
	zapsal_pracovni_zarazeni VARCHAR(150) NOT NULL, 
	poznamka TEXT NOT NULL, 
	investigation_started_at DATETIME, 
	closed BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE thp_monthly_controls (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	month INTEGER NOT NULL, 
	thp_worker_id INTEGER NOT NULL, 
	thp_worker_name VARCHAR(150) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	kl_number INTEGER, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_thp_monthly_control UNIQUE (year, month, thp_worker_id)
);
CREATE TABLE thp_yearly_kl_usage (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	thp_worker_id INTEGER NOT NULL, 
	thp_worker_name VARCHAR(150) NOT NULL, 
	kl_01 BOOLEAN NOT NULL, 
	kl_02 BOOLEAN NOT NULL, 
	kl_03 BOOLEAN NOT NULL, 
	kl_04 BOOLEAN NOT NULL, 
	kl_05 BOOLEAN NOT NULL, 
	kl_06 BOOLEAN NOT NULL, 
	kl_07 BOOLEAN NOT NULL, 
	kl_08 BOOLEAN NOT NULL, 
	kl_09 BOOLEAN NOT NULL, 
	kl_10 BOOLEAN NOT NULL, 
	kl_11 BOOLEAN NOT NULL, 
	kl_12 BOOLEAN NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_thp_yearly_kl_usage UNIQUE (year, thp_worker_id)
);
CREATE TABLE meeting_agenda_items (
	id INTEGER NOT NULL, 
	meeting_id INTEGER NOT NULL, 
	display_order INTEGER NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	moje_sdeleni TEXT NOT NULL, 
	prubeh_jednani TEXT NOT NULL, 
	zaver TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE meeting_templates (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	event_type VARCHAR(100) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	location VARCHAR(250) NOT NULL, 
	priority VARCHAR(30) NOT NULL, 
	organizer_person_id INTEGER, 
	organizer_source_type VARCHAR(40), 
	organizer_source_id INTEGER, 
	participant_ids_json TEXT NOT NULL, 
	external_participants_json TEXT NOT NULL, 
	agenda_items_json TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE control_authorities (
	id INTEGER NOT NULL, 
	code VARCHAR(80) NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	abbreviation VARCHAR(50), 
	website VARCHAR(500), 
	active BOOLEAN NOT NULL, 
	display_order INTEGER NOT NULL, 
	origin VARCHAR(20) NOT NULL, 
	external_key VARCHAR(160), 
	source_url VARCHAR(500), 
	last_checked_at DATETIME, 
	user_edited_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE state_supervisions (
	id INTEGER NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	authority_ico VARCHAR(20), 
	authority_name VARCHAR(250) NOT NULL, 
	authority_address VARCHAR(500), 
	authority_id INTEGER, 
	authority_office_id INTEGER, 
	authority_office_name_snapshot VARCHAR(250), 
	workplace_id INTEGER, 
	workplace_name_snapshot VARCHAR(150) NOT NULL, 
	workplace_address_snapshot VARCHAR(250) NOT NULL, 
	notification_method VARCHAR(40), 
	announced_at DATETIME, 
	notification_note TEXT, 
	trade_union_notified_at DATETIME, 
	management_notified_at DATETIME, 
	planned_start_at DATETIME, 
	planned_start_place VARCHAR(250), 
	planned_control_place VARCHAR(250), 
	started_at DATETIME, 
	ended_at DATETIME, 
	closed_at DATETIME, 
	file_number VARCHAR(100), 
	subject TEXT, 
	initial_information TEXT, 
	preparation_note TEXT, 
	power_of_attorney_required BOOLEAN NOT NULL, 
	power_of_attorney_note TEXT, 
	result TEXT, 
	final_summary TEXT, 
	protocol_number VARCHAR(100), 
	protocol_received_at DATETIME, 
	objections_due_at DATETIME, 
	objections_submitted_at DATETIME, 
	objections_note TEXT, 
	completion_evidence_sent_at DATETIME, 
	authority_confirmation_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE accident_investigations (
	id INTEGER NOT NULL, 
	accident_id INTEGER NOT NULL, 
	oznameni_kdo VARCHAR(200) NOT NULL, 
	oznameni_komu VARCHAR(200) NOT NULL, 
	oznameni_datum DATE, 
	oznameni_cas VARCHAR(20) NOT NULL, 
	oznameni_bezodkladne VARCHAR(10) NOT NULL, 
	oznameni_duvod_pozde TEXT NOT NULL, 
	oznameni_popis TEXT NOT NULL, 
	opatreni_prvni_pomoc VARCHAR(10) NOT NULL, 
	opatreni_zzs VARCHAR(10) NOT NULL, 
	opatreni_zastavena_cinnost VARCHAR(10) NOT NULL, 
	opatreni_zajisteno_misto VARCHAR(10) NOT NULL, 
	opatreni_zabraneno_manipulaci VARCHAR(10) NOT NULL, 
	opatreni_informovan_nadrizeny VARCHAR(10) NOT NULL, 
	opatreni_informovan_bozp VARCHAR(10) NOT NULL, 
	oznameni_bozp_datum DATE, 
	oznameni_bozp_cas VARCHAR(20) NOT NULL, 
	opatreni_informovany_dalsi VARCHAR(10) NOT NULL, 
	dalsi_postup VARCHAR(250) NOT NULL, 
	dalsi_postup_jiny TEXT NOT NULL, 
	zajisteni_dukazu_json TEXT NOT NULL, 
	updated_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE mu_investigations (
	id INTEGER NOT NULL, 
	number VARCHAR(30) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	event_character VARCHAR(80) NOT NULL, 
	source_type VARCHAR(30) NOT NULL, 
	source_id INTEGER, 
	source_label VARCHAR(250) NOT NULL, 
	started_at DATE, 
	event_date DATE, 
	event_time VARCHAR(20), 
	status VARCHAR(30) NOT NULL, 
	lead_person_id INTEGER, 
	lead_person_name VARCHAR(150) NOT NULL, 
	short_description TEXT NOT NULL, 
	conclusion TEXT NOT NULL, 
	ohledani_mista_json TEXT NOT NULL, 
	zajisteni_dukazu_json TEXT NOT NULL, 
	svedci_json TEXT NOT NULL, 
	casova_osa_json TEXT NOT NULL, 
	dodrzovani_predpisu_json TEXT NOT NULL, 
	kontrola_souladu_json TEXT NOT NULL, 
	zaver_json TEXT NOT NULL, 
	ishikawa_json TEXT NOT NULL, 
	oznameni_kdo VARCHAR(200) NOT NULL, 
	oznameni_komu VARCHAR(200) NOT NULL, 
	oznameni_datum DATE, 
	oznameni_cas VARCHAR(20) NOT NULL, 
	oznameni_bezodkladne VARCHAR(10) NOT NULL, 
	oznameni_duvod_pozde TEXT NOT NULL, 
	oznameni_popis TEXT NOT NULL, 
	opatreni_prvni_pomoc VARCHAR(10) NOT NULL, 
	opatreni_zzs VARCHAR(10) NOT NULL, 
	opatreni_policie VARCHAR(10) NOT NULL, 
	opatreni_hzs VARCHAR(10) NOT NULL, 
	opatreni_zastavena_cinnost VARCHAR(10) NOT NULL, 
	opatreni_zajisteno_misto VARCHAR(10) NOT NULL, 
	opatreni_zabraneno_manipulaci VARCHAR(10) NOT NULL, 
	opatreni_informovan_nadrizeny VARCHAR(10) NOT NULL, 
	opatreni_informovan_bozp VARCHAR(10) NOT NULL, 
	oznameni_bozp_datum DATE, 
	oznameni_bozp_cas VARCHAR(20) NOT NULL, 
	opatreni_informovany_dalsi VARCHAR(10) NOT NULL, 
	dalsi_postup VARCHAR(250) NOT NULL, 
	dalsi_postup_jiny TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_verification_overrides (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	source_area_id VARCHAR(80) NOT NULL, 
	source_section_id VARCHAR(80) NOT NULL, 
	source_control_point_id VARCHAR(80) NOT NULL, 
	override_verification_type VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_verification_override UNIQUE (audit_id, source_area_id, source_section_id, source_control_point_id)
);
CREATE TABLE entity_links (
	id INTEGER NOT NULL, 
	source_type VARCHAR(50) NOT NULL, 
	source_id INTEGER NOT NULL, 
	target_type VARCHAR(50) NOT NULL, 
	target_id INTEGER NOT NULL, 
	link_type VARCHAR(50) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE legal_requirements (
	id INTEGER NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	process_code VARCHAR(20) NOT NULL, 
	regulation_name VARCHAR(250) NOT NULL, 
	regulation_number VARCHAR(100) NOT NULL, 
	provision VARCHAR(200) NOT NULL, 
	area VARCHAR(150) NOT NULL, 
	legal_document_id INTEGER, 
	legal_section_id INTEGER, 
	source_section_id INTEGER, 
	requirement_summary TEXT NOT NULL, 
	organization_impact TEXT NOT NULL, 
	process_inputs TEXT NOT NULL, 
	process_outputs TEXT NOT NULL, 
	responsible_person_id INTEGER, 
	responsible_person_name VARCHAR(150) NOT NULL, 
	responsible_role_id INTEGER, 
	responsible_role_name VARCHAR(150) NOT NULL, 
	verification_periodicity VARCHAR(50) NOT NULL, 
	last_verification_date DATE, 
	next_verification_date DATE, 
	compliance_status VARCHAR(50) NOT NULL, 
	processing_status VARCHAR(50) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	merged_into_requirement_id INTEGER, 
	parent_requirement_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(parent_requirement_id) REFERENCES legal_requirements (id)
);
CREATE TABLE legal_sections (
	id INTEGER NOT NULL, 
	legal_document_id INTEGER NOT NULL, 
	legal_document_version_id INTEGER NOT NULL, 
	parent_section_id INTEGER, 
	section_type VARCHAR(30) NOT NULL, 
	section_number VARCHAR(50) NOT NULL, 
	paragraph VARCHAR(50) NOT NULL, 
	item_letter VARCHAR(20) NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	text TEXT NOT NULL, 
	sort_order INTEGER NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE legal_document_versions (
	id INTEGER NOT NULL, 
	legal_document_id INTEGER NOT NULL, 
	version_name VARCHAR(150) NOT NULL, 
	valid_from DATE, 
	valid_to DATE, 
	effective_from DATE, 
	effective_to DATE, 
	publication_date DATE, 
	source_eli VARCHAR(255), 
	source_url VARCHAR(500) NOT NULL, 
	local_file_path VARCHAR(500) NOT NULL, 
	checksum VARCHAR(128) NOT NULL, 
	note TEXT NOT NULL, 
	pending_adoption BOOLEAN NOT NULL, 
	future_wording BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_legal_document_versions_document_source_eli UNIQUE (legal_document_id, source_eli)
);
CREATE TABLE audit_program_final_reports (
	id INTEGER NOT NULL, 
	audit_program_id INTEGER NOT NULL, 
	silne_stranky TEXT NOT NULL, 
	hlavni_slabiny TEXT NOT NULL, 
	doporuceni_novy_program TEXT NOT NULL, 
	zpracoval VARCHAR(150) NOT NULL, 
	zpracoval_worker_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_program_final_reports_program UNIQUE (audit_program_id)
);
CREATE TABLE audit_process_maturity_snapshots (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	audit_program_id INTEGER, 
	process_id VARCHAR(80) NOT NULL, 
	process_name VARCHAR(250) NOT NULL, 
	maturity_level VARCHAR(30) NOT NULL, 
	maturity_emoji VARCHAR(8) NOT NULL, 
	maturity_label VARCHAR(30) NOT NULL, 
	weighted_score INTEGER NOT NULL, 
	audits_count INTEGER NOT NULL, 
	control_points_count INTEGER NOT NULL, 
	nevyhovuje_count INTEGER NOT NULL, 
	doporuceni_count INTEGER NOT NULL, 
	open_measures_count INTEGER NOT NULL, 
	overdue_measures_count INTEGER NOT NULL, 
	trend_direction VARCHAR(20) NOT NULL, 
	trend_label VARCHAR(80) NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_process_maturity_year_program_process UNIQUE (year, audit_program_id, process_id)
);
CREATE TABLE audit_annual_reports (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	audit_program_id INTEGER NOT NULL, 
	silne_stranky TEXT NOT NULL, 
	top_priority TEXT NOT NULL, 
	doporuceni_specialisty TEXT NOT NULL, 
	zpracoval VARCHAR(150) NOT NULL, 
	zpracoval_worker_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_annual_reports_year_program UNIQUE (year, audit_program_id)
);
CREATE TABLE finding_settlement_overviews (
	id INTEGER NOT NULL, 
	source_type VARCHAR(30) NOT NULL, 
	sequence_number INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	presented_at DATE NOT NULL, 
	period_from DATE, 
	period_to DATE NOT NULL, 
	note TEXT NOT NULL, 
	total_count INTEGER NOT NULL, 
	settled_count INTEGER NOT NULL, 
	in_process_count INTEGER NOT NULL, 
	open_count INTEGER NOT NULL, 
	type_counts_json TEXT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_finding_settlement_overviews_source_sequence UNIQUE (source_type, sequence_number)
);
CREATE TABLE finding_settlement_overview_items (
	id INTEGER NOT NULL, 
	overview_id INTEGER NOT NULL, 
	finding_id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	audit_number VARCHAR(30) NOT NULL, 
	audit_year INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	finding_type VARCHAR(30) NOT NULL, 
	process_label VARCHAR(150) NOT NULL, 
	verification_area_label VARCHAR(150) NOT NULL, 
	description TEXT NOT NULL, 
	recommended_action TEXT NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	resolved_at DATE, 
	task_id INTEGER, 
	task_title VARCHAR(200) NOT NULL, 
	task_status VARCHAR(40) NOT NULL, 
	task_due_date DATE, 
	task_responsible_person VARCHAR(150) NOT NULL, 
	task_completed_date DATE, 
	task_completion_captured BOOLEAN NOT NULL, 
	task_assignment_captured BOOLEAN NOT NULL, 
	settled_since_previous BOOLEAN NOT NULL, 
	still_unsettled BOOLEAN NOT NULL, 
	is_new BOOLEAN NOT NULL, 
	reopened BOOLEAN NOT NULL, 
	resettled BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE inspection_section_summaries (
	id INTEGER NOT NULL, 
	inspection_id INTEGER NOT NULL, 
	area_id VARCHAR(80) NOT NULL, 
	section_id VARCHAR(80) NOT NULL, 
	summary_text TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_inspection_section_summaries_key UNIQUE (inspection_id, area_id, section_id)
);
CREATE TABLE bozp_inspection_verification_overrides (
	id INTEGER NOT NULL, 
	inspection_id INTEGER NOT NULL, 
	source_area_id VARCHAR(80) NOT NULL, 
	source_section_id VARCHAR(80) NOT NULL, 
	source_control_point_id VARCHAR(80) NOT NULL, 
	override_verification_type VARCHAR(40) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_bozp_inspection_verification_override UNIQUE (inspection_id, source_area_id, source_section_id, source_control_point_id)
);
CREATE TABLE bozp_inspection_methodology_snapshots (
	id INTEGER NOT NULL, 
	inspection_id INTEGER NOT NULL, 
	payload_json TEXT NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_bozp_inspection_methodology_snapshot_inspection UNIQUE (inspection_id)
);
CREATE TABLE bozp_inspection_scope_selections (
	id INTEGER NOT NULL, 
	inspection_id INTEGER NOT NULL, 
	payload_json TEXT NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_bozp_inspection_scope_selection_inspection UNIQUE (inspection_id)
);
CREATE TABLE bozp_annual_reports (
	id INTEGER NOT NULL, 
	year INTEGER NOT NULL, 
	silne_stranky TEXT NOT NULL, 
	top_priority TEXT NOT NULL, 
	doporuceni_specialisty TEXT NOT NULL, 
	zpracoval VARCHAR(150) NOT NULL, 
	zpracoval_worker_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_bozp_annual_reports_year UNIQUE (year)
);
CREATE TABLE hazard_identifications (
	id INTEGER NOT NULL, 
	identification_number VARCHAR(20) NOT NULL, 
	operation_id INTEGER, 
	operation_name VARCHAR(150) NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	workplace_part_id INTEGER, 
	workplace_part_name VARCHAR(150) NOT NULL, 
	responsible_person_id INTEGER, 
	responsible_person_name VARCHAR(150) NOT NULL, 
	started_at DATE, 
	status VARCHAR(30) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_events (
	id INTEGER NOT NULL, 
	inventory_item_id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	modified BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_existing_measures (
	id INTEGER NOT NULL, 
	hazard_risk_assessment_id INTEGER NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	modified BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_existing_measure_exposed_groups (
	id INTEGER NOT NULL, 
	measure_id INTEGER NOT NULL, 
	exposed_group_id INTEGER NOT NULL, 
	source_type VARCHAR(32) NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_identification_photos (
	id INTEGER NOT NULL, 
	hazard_identification_id INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	stored_filename VARCHAR(255) NOT NULL, 
	relative_path TEXT NOT NULL, 
	caption TEXT NOT NULL, 
	note TEXT NOT NULL, 
	taken_at DATETIME, 
	file_size INTEGER NOT NULL, 
	width INTEGER NOT NULL, 
	height INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_inventory_items (
	id INTEGER NOT NULL, 
	hazard_identification_id INTEGER NOT NULL, 
	category VARCHAR(32) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	source_template_id INTEGER, 
	source_template_version INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_templates (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	category VARCHAR(32) NOT NULL, 
	description TEXT NOT NULL, 
	application_scope VARCHAR(32) NOT NULL, 
	version_number INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	note TEXT NOT NULL, 
	source_identification_id INTEGER, 
	source_inventory_item_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_required_measures (
	id INTEGER NOT NULL, 
	hazard_risk_assessment_id INTEGER NOT NULL, 
	title TEXT NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	modified BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_risk_assessments (
	id INTEGER NOT NULL, 
	hazard_event_id INTEGER NOT NULL, 
	exposed_group_id INTEGER, 
	exposed_group VARCHAR(200) NOT NULL, 
	severity VARCHAR(32) NOT NULL, 
	note TEXT NOT NULL, 
	assessment_status VARCHAR(32) NOT NULL, 
	conclusion TEXT NOT NULL, 
	completed_at DATETIME, 
	active BOOLEAN NOT NULL, 
	modified BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_risk_assessment_exposed_groups (
	id INTEGER NOT NULL, 
	assessment_id INTEGER NOT NULL, 
	exposed_group_id INTEGER NOT NULL, 
	source_type VARCHAR(32) NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_source_categories (
	id INTEGER NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	sort_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);
INSERT INTO hazard_source_categories VALUES(1,'equipment','Stroje a technická zařízení','Stroje, linky a technická zařízení na pracovišti.',1,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(2,'activity','Nářadí a pracovní prostředky','Ruční nářadí, přípravky a pracovní prostředky.',2,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(3,'energy','Energie a fyzikální faktory','Elektrická energie, tlak, teplo, záření a další fyzikální faktory.',3,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(4,'substance','Látky, materiály a prach','Chemické látky, materiály a prašné zdroje.',4,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(5,'structure','Prostory, konstrukce a povrchy','Stavební konstrukce, podlahy, stropy a povrchy.',5,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(6,'transport','Vozidla a dopravní prostředky','Vozidla, manipulační technika a dopravní prostředky.',6,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(7,'person','Biologické zdroje a živé organismy','Biologické agens a živé organismy.',7,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(8,'environment','Přírodní a klimatické vlivy','Přírodní podmínky a klimatické vlivy na pracovišti.',8,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
INSERT INTO hazard_source_categories VALUES(9,'other','Ostatní zdroje','Ostatní zdroje rizik mimo předchozí kategorie.',9,1,'2026-12-19 19:19:38.740102','2026-12-19 19:19:38.740102');
CREATE TABLE hazard_library_template_operations (
	id INTEGER NOT NULL, 
	template_id INTEGER NOT NULL, 
	operation_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_assessments (
	id INTEGER NOT NULL, 
	template_event_id INTEGER NOT NULL, 
	exposed_group_id INTEGER, 
	severity VARCHAR(32) NOT NULL, 
	conclusion TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_assessment_exposed_groups (
	id INTEGER NOT NULL, 
	assessment_id INTEGER NOT NULL, 
	exposed_group_id INTEGER NOT NULL, 
	source_type VARCHAR(32) NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_events (
	id INTEGER NOT NULL, 
	template_id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_existing_measures (
	id INTEGER NOT NULL, 
	template_assessment_id INTEGER NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_required_measures (
	id INTEGER NOT NULL, 
	template_assessment_id INTEGER NOT NULL, 
	description TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_existing_measure_exposed_groups (
	id INTEGER NOT NULL, 
	measure_id INTEGER NOT NULL, 
	exposed_group_id INTEGER NOT NULL, 
	source_type VARCHAR(32) NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ai_peer_reviews (
	id INTEGER NOT NULL, 
	source_type VARCHAR(64) NOT NULL, 
	source_id INTEGER NOT NULL, 
	exported_at DATETIME NOT NULL, 
	export_file_path TEXT NOT NULL, 
	export_id_map_json TEXT NOT NULL, 
	export_scope VARCHAR(32) NOT NULL, 
	batch_count INTEGER NOT NULL, 
	selected_source_count INTEGER NOT NULL, 
	total_object_count INTEGER NOT NULL, 
	ai_model VARCHAR(120) NOT NULL, 
	prompt_text TEXT NOT NULL, 
	response_text TEXT NOT NULL, 
	response_loaded_at DATETIME, 
	loaded_proposals_count INTEGER NOT NULL, 
	pending_proposals_count INTEGER NOT NULL, 
	accepted_count INTEGER NOT NULL, 
	rejected_count INTEGER NOT NULL, 
	unassigned_count INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ai_peer_review_batches (
	id INTEGER NOT NULL, 
	ai_peer_review_id INTEGER NOT NULL, 
	batch_number INTEGER NOT NULL, 
	source_count INTEGER NOT NULL, 
	object_count INTEGER NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	recommended_limit_exceeded BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ai_proposal_packages (
	id INTEGER NOT NULL, 
	ai_peer_review_id INTEGER NOT NULL, 
	source_type VARCHAR(64) NOT NULL, 
	source_id INTEGER NOT NULL, 
	package_id VARCHAR(64) NOT NULL, 
	package_type VARCHAR(32) NOT NULL, 
	target_event_export_id VARCHAR(64) NOT NULL, 
	payload_json TEXT NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE ai_unassigned_proposals (
	id INTEGER NOT NULL, 
	ai_peer_review_id INTEGER NOT NULL, 
	source_type VARCHAR(64) NOT NULL, 
	source_id INTEGER NOT NULL, 
	proposal_id VARCHAR(64) NOT NULL, 
	area VARCHAR(120) NOT NULL, 
	name VARCHAR(300) NOT NULL, 
	reasoning TEXT NOT NULL, 
	parent_export_id VARCHAR(64) NOT NULL, 
	exposed_group_id INTEGER, 
	payload_json TEXT NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_revisions (
	id INTEGER NOT NULL, 
	template_id INTEGER NOT NULL, 
	revision_number INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	change_reason VARCHAR(64) NOT NULL, 
	author VARCHAR(200), 
	changed_objects_json TEXT, 
	comment TEXT, 
	PRIMARY KEY (id)
);
CREATE TABLE hazard_library_template_legal_links (
	id INTEGER NOT NULL, 
	template_id INTEGER NOT NULL, 
	legal_document_id INTEGER, 
	legal_requirement_id INTEGER, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE professions (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE profession_exposed_groups (
	id INTEGER NOT NULL, 
	profession_id INTEGER NOT NULL, 
	exposed_group_id INTEGER NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE pbp_validation_approvals (
	id INTEGER NOT NULL, 
	measure_id INTEGER NOT NULL, 
	validation_rule_code VARCHAR(64) NOT NULL, 
	approved_text_hash VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_pbp_validation_approval_measure_rule UNIQUE (measure_id, validation_rule_code)
);
CREATE TABLE risk_measure_reviews (
	id INTEGER NOT NULL, 
	review_number VARCHAR(32) NOT NULL, 
	review_date DATE NOT NULL, 
	reviewer_person_id INTEGER NOT NULL, 
	reviewer_person_name VARCHAR(250) NOT NULL, 
	operation_id INTEGER NOT NULL, 
	operation_name VARCHAR(200) NOT NULL, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(200) NOT NULL, 
	workplace_part_id INTEGER, 
	workplace_part_name VARCHAR(200) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	archived_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE risk_measure_review_items (
	id INTEGER NOT NULL, 
	review_id INTEGER NOT NULL, 
	follow_up_measure_id INTEGER NOT NULL, 
	compliant BOOLEAN NOT NULL, 
	note_number VARCHAR(16) NOT NULL, 
	has_photo BOOLEAN NOT NULL, 
	result VARCHAR(32) NOT NULL, 
	note TEXT NOT NULL, 
	resolution VARCHAR(32) NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE supplier_risk_companies (
	id INTEGER NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	ico VARCHAR(20), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE bozp_coordinations (
	id INTEGER NOT NULL, 
	coordination_number VARCHAR(32) NOT NULL, 
	meeting_date DATE NOT NULL, 
	place VARCHAR(300) NOT NULL, 
	subject VARCHAR(500) NOT NULL, 
	status VARCHAR(32) NOT NULL, 
	note TEXT NOT NULL, 
	emergency_reporting TEXT DEFAULT '' NOT NULL, 
	accident_reporting TEXT DEFAULT '' NOT NULL, 
	fire_reporting TEXT DEFAULT '' NOT NULL, 
	evacuation_instructions TEXT DEFAULT '' NOT NULL, 
	work_intent_information_text TEXT DEFAULT '' NOT NULL, 
	ppe_text TEXT DEFAULT '' NOT NULL, 
	workplace_handover_text TEXT DEFAULT '' NOT NULL, 
	final_provisions_text TEXT DEFAULT '' NOT NULL, 
	valid_from DATE, 
	valid_to DATE, 
	ready_at DATETIME, 
	issued_at DATETIME, 
	completed_at DATETIME, 
	archived_at DATETIME, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE pravidla_bezpecne_prace_editions (
	id INTEGER NOT NULL, 
	issued_at DATETIME NOT NULL, 
	endangered_group_id INTEGER NOT NULL, 
	profession_id INTEGER, 
	operation_id INTEGER NOT NULL, 
	workplace_id INTEGER, 
	workplace_part_id INTEGER, 
	export_file_path VARCHAR(1000), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE legal_check_runs (
	id INTEGER NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	period_from DATE NOT NULL, 
	period_to DATE NOT NULL, 
	checked_at DATETIME, 
	checked_by VARCHAR(150) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	note TEXT NOT NULL, 
	error_message TEXT NOT NULL, 
	started_at DATETIME, 
	documents_checked_count INTEGER, 
	changes_found_count INTEGER, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE legal_changes (
	id INTEGER NOT NULL, 
	legal_document_id INTEGER NOT NULL, 
	legal_document_version_id INTEGER, 
	new_legal_document_version_id INTEGER, 
	legal_section_id INTEGER, 
	legal_check_run_id INTEGER, 
	change_type VARCHAR(30) NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	description TEXT NOT NULL, 
	published_at DATE, 
	effective_from DATE, 
	evaluated BOOLEAN NOT NULL, 
	evaluated_at DATETIME, 
	evaluated_by VARCHAR(150) NOT NULL, 
	note TEXT NOT NULL, 
	evaluation_note TEXT NOT NULL, 
	wording_reviewed_fingerprint TEXT, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE test_definitions (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	uses_written BOOLEAN NOT NULL, 
	allowed_wrong_answers INTEGER NOT NULL, 
	seconds_per_question INTEGER NOT NULL, 
	uses_oral BOOLEAN NOT NULL, 
	examiner_mode VARCHAR(20) NOT NULL, 
	validity_value INTEGER NOT NULL, 
	validity_unit VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE test_oral_question_topics (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE test_written_question_topics (
	id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE similarity_checked_pairs (
	id INTEGER NOT NULL, 
	entity_type VARCHAR(80) NOT NULL, 
	left_entity_id VARCHAR(255) NOT NULL, 
	right_entity_id VARCHAR(255) NOT NULL, 
	checked_at DATETIME NOT NULL, 
	checked_by VARCHAR(150) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_similarity_checked_pair UNIQUE (entity_type, left_entity_id, right_entity_id)
);
CREATE TABLE controls (
	id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	inspection_date DATE, 
	workplace_id INTEGER, 
	workplace_name VARCHAR(150) NOT NULL, 
	inspector_id INTEGER, 
	inspector_name VARCHAR(150) NOT NULL, 
	result VARCHAR(30) NOT NULL, 
	note TEXT NOT NULL, 
	sd_reference VARCHAR(200) NOT NULL, 
	next_due_date DATE, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE audit_question_support_snapshots (
	id INTEGER NOT NULL, 
	audit_id INTEGER NOT NULL, 
	audit_question_snapshot_id INTEGER NOT NULL, 
	payload_version INTEGER NOT NULL, 
	support_payload_json TEXT NOT NULL, 
	source VARCHAR(40) NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	integrity_hash VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_audit_question_support_snapshot_qid UNIQUE (audit_question_snapshot_id)
);
CREATE TABLE thp_workers (
	id INTEGER NOT NULL, 
	title_before VARCHAR(50) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	title_after VARCHAR(50) NOT NULL, 
	position VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	personal_number VARCHAR(50), 
	workplace_id INTEGER, 
	is_thp BOOLEAN DEFAULT 1 NOT NULL, 
	may_examine BOOLEAN DEFAULT 0 NOT NULL, 
	active BOOLEAN NOT NULL, 
	performs_controls BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(workplace_id) REFERENCES workplaces (id)
);
CREATE TABLE ozo_person_periods (
	id INTEGER NOT NULL, 
	ozo_person_id INTEGER NOT NULL, 
	valid_from DATE NOT NULL, 
	valid_to DATE, 
	title_before VARCHAR(50) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	title_after VARCHAR(50) NOT NULL, 
	residence_address VARCHAR(300) NOT NULL, 
	exam_date DATE, 
	certificate_number VARCHAR(100) NOT NULL, 
	certificate_valid_to DATE, 
	notify_before_value INTEGER NOT NULL, 
	notify_before_unit VARCHAR(20) NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(ozo_person_id) REFERENCES ozo_persons (id)
);
CREATE TABLE qualification_certificate_periods (
	id INTEGER NOT NULL, 
	certificate_id INTEGER NOT NULL, 
	valid_from DATE NOT NULL, 
	valid_to_period DATE, 
	certificate_number VARCHAR(100) NOT NULL, 
	exam_date DATE, 
	indefinite BOOLEAN NOT NULL, 
	certificate_valid_to DATE, 
	notify_before_value INTEGER NOT NULL, 
	notify_before_unit VARCHAR(20) NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(certificate_id) REFERENCES qualification_certificates (id)
);
CREATE TABLE external_audit_visits (
	id INTEGER NOT NULL, 
	external_audit_id INTEGER NOT NULL, 
	visit_date DATE NOT NULL, 
	time_from VARCHAR(8), 
	time_to VARCHAR(8), 
	workplace_id INTEGER NOT NULL, 
	workplace_name_snapshot VARCHAR(150) NOT NULL, 
	workplace_address_snapshot VARCHAR(250) NOT NULL, 
	display_order INTEGER NOT NULL, 
	note TEXT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(external_audit_id) REFERENCES external_audits (id)
);
CREATE TABLE external_audit_participants (
	id INTEGER NOT NULL, 
	external_audit_id INTEGER NOT NULL, 
	role VARCHAR(40) NOT NULL, 
	source_type VARCHAR(40) NOT NULL, 
	source_id INTEGER NOT NULL, 
	display_name_snapshot VARCHAR(250) NOT NULL, 
	display_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(external_audit_id) REFERENCES external_audits (id)
);
CREATE TABLE external_audit_findings (
	id INTEGER NOT NULL, 
	external_audit_id INTEGER NOT NULL, 
	finding_type VARCHAR(40) NOT NULL, 
	description TEXT NOT NULL, 
	status VARCHAR(40) NOT NULL, 
	due_date DATE, 
	resolution_text TEXT, 
	resolved_at DATETIME, 
	display_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(external_audit_id) REFERENCES external_audits (id)
);
CREATE TABLE control_authority_offices (
	id INTEGER NOT NULL, 
	authority_id INTEGER NOT NULL, 
	name VARCHAR(250) NOT NULL, 
	abbreviation VARCHAR(80), 
	address VARCHAR(500), 
	phone VARCHAR(50), 
	email VARCHAR(150), 
	website VARCHAR(500), 
	territorial_scope TEXT, 
	office_kind VARCHAR(40), 
	active BOOLEAN NOT NULL, 
	display_order INTEGER NOT NULL, 
	origin VARCHAR(20) NOT NULL, 
	external_key VARCHAR(160), 
	source_url VARCHAR(500), 
	last_checked_at DATETIME, 
	user_edited_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(authority_id) REFERENCES control_authorities (id) ON DELETE RESTRICT
);
CREATE TABLE state_supervision_participants (
	id INTEGER NOT NULL, 
	state_supervision_id INTEGER NOT NULL, 
	role VARCHAR(40) NOT NULL, 
	source_type VARCHAR(40), 
	source_id INTEGER, 
	name_snapshot VARCHAR(250) NOT NULL, 
	organization_snapshot VARCHAR(250), 
	contact_note VARCHAR(250), 
	planned BOOLEAN NOT NULL, 
	attendance_status VARCHAR(40), 
	note TEXT, 
	display_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(state_supervision_id) REFERENCES state_supervisions (id)
);
CREATE TABLE state_supervision_required_documents (
	id INTEGER NOT NULL, 
	state_supervision_id INTEGER NOT NULL, 
	title VARCHAR(250) NOT NULL, 
	responsible_source_type VARCHAR(40), 
	responsible_source_id INTEGER, 
	responsible_name_snapshot VARCHAR(250), 
	due_at DATETIME, 
	prepared_at DATETIME, 
	submitted_at DATETIME, 
	note TEXT, 
	display_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(state_supervision_id) REFERENCES state_supervisions (id)
);
CREATE TABLE state_supervision_timeline_items (
	id INTEGER NOT NULL, 
	state_supervision_id INTEGER NOT NULL, 
	occurred_at DATETIME, 
	title VARCHAR(250) NOT NULL, 
	place VARCHAR(250), 
	notes TEXT, 
	display_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(state_supervision_id) REFERENCES state_supervisions (id)
);
CREATE TABLE legal_requirement_checks (
	id INTEGER NOT NULL, 
	legal_requirement_id INTEGER NOT NULL, 
	check_date DATE NOT NULL, 
	result VARCHAR(50) NOT NULL, 
	comment TEXT NOT NULL, 
	next_check_date DATE, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(legal_requirement_id) REFERENCES legal_requirements (id)
);
CREATE TABLE legal_requirement_sanctions (
	id INTEGER NOT NULL, 
	requirement_id INTEGER NOT NULL, 
	authority VARCHAR(200) NOT NULL, 
	legal_reference VARCHAR(250) NOT NULL, 
	description TEXT NOT NULL, 
	max_amount NUMERIC(15, 2), 
	currency VARCHAR(20) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(requirement_id) REFERENCES legal_requirements (id)
);
CREATE TABLE legal_requirement_sources (
	id INTEGER NOT NULL, 
	requirement_id INTEGER NOT NULL, 
	legal_section_id INTEGER NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(requirement_id) REFERENCES legal_requirements (id)
);
CREATE TABLE coordination_pbp_revisions (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	revision_number INTEGER NOT NULL, 
	title VARCHAR(500) NOT NULL, 
	content_hash VARCHAR(64) NOT NULL, 
	rules_count INTEGER NOT NULL, 
	rules_json TEXT NOT NULL, 
	file_path VARCHAR(1000) NOT NULL, 
	stored_filename VARCHAR(500) NOT NULL, 
	created_by VARCHAR(150) NOT NULL, 
	is_current BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE
);
CREATE TABLE coordination_workplaces (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	operation_id INTEGER NOT NULL, 
	workplace_id INTEGER, 
	workplace_part_id INTEGER, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE
);
CREATE TABLE pravidla_bezpecne_prace_edition_rules (
	id INTEGER NOT NULL, 
	edition_id INTEGER NOT NULL, 
	sort_order INTEGER NOT NULL, 
	display_text TEXT NOT NULL, 
	normalized_text TEXT NOT NULL, 
	severity VARCHAR(32) NOT NULL, 
	severity_rank INTEGER NOT NULL, 
	measure_id INTEGER, 
	unsuitable_for_employee BOOLEAN NOT NULL, 
	sources_json TEXT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(edition_id) REFERENCES pravidla_bezpecne_prace_editions (id) ON DELETE CASCADE
);
CREATE TABLE coordination_employers (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	employer_type VARCHAR(32) NOT NULL, 
	company_name VARCHAR(250) NOT NULL, 
	ico VARCHAR(20) NOT NULL, 
	address VARCHAR(500) NOT NULL, 
	abbreviation VARCHAR(32) NOT NULL, 
	is_main BOOLEAN NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE
);
CREATE TABLE coordination_measures (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	title VARCHAR(300) NOT NULL, 
	description TEXT NOT NULL, 
	category VARCHAR(64) NOT NULL, 
	template_code VARCHAR(64), 
	sort_order INTEGER NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE
);
CREATE TABLE legal_change_sections (
	id INTEGER NOT NULL, 
	legal_change_id INTEGER NOT NULL, 
	section_key TEXT NOT NULL, 
	section_label TEXT NOT NULL, 
	change_type VARCHAR(30) NOT NULL, 
	old_text TEXT, 
	new_text TEXT, 
	note TEXT, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(legal_change_id) REFERENCES legal_changes (id)
);
CREATE TABLE test_exams (
	id INTEGER NOT NULL, 
	employee_id INTEGER NOT NULL, 
	employee_source VARCHAR(20) DEFAULT 'test_employee' NOT NULL, 
	test_definition_id INTEGER NOT NULL, 
	exam_date DATE NOT NULL, 
	valid_until DATE, 
	status VARCHAR(20) NOT NULL, 
	examiner_mode VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	employee_personal_number VARCHAR(50) NOT NULL, 
	employee_first_name VARCHAR(100) NOT NULL, 
	employee_last_name VARCHAR(100) NOT NULL, 
	employee_title_before VARCHAR(50) NOT NULL, 
	employee_title_after VARCHAR(50) NOT NULL, 
	employee_display_name VARCHAR(300) NOT NULL, 
	employee_workplace_name VARCHAR(150) NOT NULL, 
	employee_roles_text TEXT NOT NULL, 
	test_name VARCHAR(200) NOT NULL, 
	uses_written BOOLEAN NOT NULL, 
	uses_oral BOOLEAN NOT NULL, 
	allowed_wrong_answers INTEGER NOT NULL, 
	seconds_per_question INTEGER NOT NULL, 
	written_duration_seconds INTEGER NOT NULL, 
	validity_value INTEGER NOT NULL, 
	validity_unit VARCHAR(20) NOT NULL, 
	written_started_at DATETIME, 
	written_time_mark DATETIME, 
	written_finished_at DATETIME, 
	written_finish_reason VARCHAR(20) NOT NULL, 
	written_question_count INTEGER, 
	written_correct_count INTEGER, 
	written_incorrect_count INTEGER, 
	written_unanswered_count INTEGER, 
	written_allowed_wrong_answers INTEGER, 
	written_result VARCHAR(20), 
	exam_result VARCHAR(20), 
	written_evaluated_at DATETIME, 
	oral_failed_at DATETIME, 
	written_mode VARCHAR(20), 
	signed_protocol_attachment_id INTEGER, 
	written_technical_detail TEXT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_test_exams_employee_source CHECK (employee_source IN ('test_employee', 'thp_worker')), 
	FOREIGN KEY(test_definition_id) REFERENCES test_definitions (id)
);
CREATE TABLE test_exam_validity_tracking (
	id INTEGER NOT NULL, 
	employee_id INTEGER NOT NULL, 
	employee_source VARCHAR(20) DEFAULT 'test_employee' NOT NULL, 
	test_definition_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_exam_validity_tracking_pair UNIQUE (employee_source, employee_id, test_definition_id), 
	CONSTRAINT ck_test_exam_validity_tracking_employee_source CHECK (employee_source IN ('test_employee', 'thp_worker')), 
	FOREIGN KEY(test_definition_id) REFERENCES test_definitions (id)
);
CREATE TABLE test_definition_oral_topics (
	id INTEGER NOT NULL, 
	test_id INTEGER NOT NULL, 
	topic_id INTEGER NOT NULL, 
	question_count INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_definition_oral_topics_topic UNIQUE (test_id, topic_id), 
	FOREIGN KEY(test_id) REFERENCES test_definitions (id), 
	FOREIGN KEY(topic_id) REFERENCES test_oral_question_topics (id)
);
CREATE TABLE test_definition_written_topics (
	id INTEGER NOT NULL, 
	test_id INTEGER NOT NULL, 
	topic_id INTEGER NOT NULL, 
	question_count INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_definition_written_topics_topic UNIQUE (test_id, topic_id), 
	FOREIGN KEY(test_id) REFERENCES test_definitions (id), 
	FOREIGN KEY(topic_id) REFERENCES test_written_question_topics (id)
);
CREATE TABLE test_oral_questions (
	id INTEGER NOT NULL, 
	topic_id INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(topic_id) REFERENCES test_oral_question_topics (id)
);
CREATE TABLE test_written_questions (
	id INTEGER NOT NULL, 
	topic_id INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	answer_kind VARCHAR(20) NOT NULL, 
	image_attachment_id INTEGER, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(topic_id) REFERENCES test_written_question_topics (id)
);
CREATE TABLE test_employees (
	id INTEGER NOT NULL, 
	personal_number VARCHAR(50) NOT NULL, 
	first_name VARCHAR(100) NOT NULL, 
	last_name VARCHAR(100) NOT NULL, 
	title_before VARCHAR(50) NOT NULL, 
	title_after VARCHAR(50) NOT NULL, 
	workplace_id INTEGER NOT NULL, 
	may_examine BOOLEAN NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_employees_personal_number UNIQUE (personal_number), 
	FOREIGN KEY(workplace_id) REFERENCES workplaces (id)
);
CREATE TABLE thp_worker_roles (
	id INTEGER NOT NULL, 
	thp_worker_id INTEGER NOT NULL, 
	responsibility_role_id INTEGER NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_thp_worker_roles_worker_role UNIQUE (thp_worker_id, responsibility_role_id), 
	FOREIGN KEY(thp_worker_id) REFERENCES thp_workers (id), 
	FOREIGN KEY(responsibility_role_id) REFERENCES responsibility_roles (id)
);
CREATE TABLE external_audit_visit_participants (
	id INTEGER NOT NULL, 
	visit_id INTEGER NOT NULL, 
	participant_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_external_audit_visit_participant UNIQUE (visit_id, participant_id), 
	FOREIGN KEY(visit_id) REFERENCES external_audit_visits (id), 
	FOREIGN KEY(participant_id) REFERENCES external_audit_participants (id)
);
CREATE TABLE external_audit_finding_task_links (
	id INTEGER NOT NULL, 
	finding_id INTEGER NOT NULL, 
	task_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_external_audit_finding_task UNIQUE (finding_id, task_id), 
	FOREIGN KEY(finding_id) REFERENCES external_audit_findings (id)
);
CREATE TABLE coordination_attachments (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	coordination_employer_id INTEGER, 
	attachment_type VARCHAR(32) NOT NULL, 
	original_filename VARCHAR(500) NOT NULL, 
	stored_filename VARCHAR(500) NOT NULL, 
	file_path VARCHAR(1000) NOT NULL, 
	description TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE, 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE SET NULL
);
CREATE TABLE coordination_participants (
	id INTEGER NOT NULL, 
	coordination_employer_id INTEGER NOT NULL, 
	person_source_type VARCHAR(32) NOT NULL, 
	employee_id INTEGER, 
	full_name VARCHAR(250) NOT NULL, 
	role VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE CASCADE
);
CREATE TABLE coordination_employer_activities (
	id INTEGER NOT NULL, 
	coordination_employer_id INTEGER NOT NULL, 
	coordination_workplace_id INTEGER, 
	activity_name VARCHAR(250) NOT NULL, 
	description TEXT NOT NULL, 
	planned_from DATE, 
	planned_to DATE, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE CASCADE, 
	FOREIGN KEY(coordination_workplace_id) REFERENCES coordination_workplaces (id) ON DELETE SET NULL
);
CREATE TABLE coordination_risk_receipts (
	id INTEGER NOT NULL, 
	coordination_employer_id INTEGER NOT NULL, 
	received_on DATE NOT NULL, 
	receipt_method VARCHAR(32) NOT NULL, 
	storage_location VARCHAR(300) NOT NULL, 
	note TEXT NOT NULL, 
	attachment_id INTEGER, 
	recorded_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE CASCADE
);
CREATE TABLE coordination_employer_risk_submissions (
	id INTEGER NOT NULL, 
	coordination_employer_id INTEGER NOT NULL, 
	submission_method VARCHAR(32) NOT NULL, 
	submission_date DATE, 
	document_reference VARCHAR(300) NOT NULL, 
	expected_email VARCHAR(150) NOT NULL, 
	risks_text TEXT NOT NULL, 
	note TEXT NOT NULL, 
	task_id INTEGER, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE CASCADE
);
CREATE TABLE test_employee_central_links (
	id INTEGER NOT NULL, 
	test_employee_id INTEGER NOT NULL, 
	thp_worker_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_employee_central_links_employee UNIQUE (test_employee_id), 
	CONSTRAINT uq_test_employee_central_links_worker UNIQUE (thp_worker_id), 
	FOREIGN KEY(test_employee_id) REFERENCES test_employees (id), 
	FOREIGN KEY(thp_worker_id) REFERENCES thp_workers (id)
);
CREATE TABLE test_written_question_answers (
	id INTEGER NOT NULL, 
	question_id INTEGER NOT NULL, 
	position INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	image_attachment_id INTEGER, 
	is_correct BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_written_question_answers_position UNIQUE (question_id, position), 
	FOREIGN KEY(question_id) REFERENCES test_written_questions (id)
);
CREATE TABLE test_employee_roles (
	id INTEGER NOT NULL, 
	employee_id INTEGER NOT NULL, 
	responsibility_role_id INTEGER NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_employee_roles_employee_role UNIQUE (employee_id, responsibility_role_id), 
	FOREIGN KEY(employee_id) REFERENCES test_employees (id), 
	FOREIGN KEY(responsibility_role_id) REFERENCES responsibility_roles (id)
);
CREATE TABLE test_exam_examiners (
	id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	employee_id INTEGER NOT NULL, 
	employee_source VARCHAR(20) DEFAULT 'test_employee' NOT NULL, 
	display_name VARCHAR(300) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_test_exam_examiners_employee_source CHECK (employee_source IN ('test_employee', 'thp_worker')), 
	FOREIGN KEY(exam_id) REFERENCES test_exams (id)
);
CREATE TABLE test_exam_oral_questions (
	id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	source_question_id INTEGER NOT NULL, 
	topic_name VARCHAR(200) NOT NULL, 
	text TEXT NOT NULL, 
	position INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(exam_id) REFERENCES test_exams (id), 
	FOREIGN KEY(source_question_id) REFERENCES test_oral_questions (id)
);
CREATE TABLE test_exam_written_questions (
	id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	source_question_id INTEGER NOT NULL, 
	topic_name VARCHAR(200) NOT NULL, 
	text TEXT NOT NULL, 
	answer_kind VARCHAR(20) NOT NULL, 
	position INTEGER NOT NULL, 
	image_stored_path VARCHAR(500) NOT NULL, 
	image_sha256 VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(exam_id) REFERENCES test_exams (id), 
	FOREIGN KEY(source_question_id) REFERENCES test_written_questions (id)
);
CREATE TABLE supplier_risk_documents (
	id INTEGER NOT NULL, 
	company_id INTEGER NOT NULL, 
	received_on DATE, 
	prepared_on DATE, 
	note TEXT NOT NULL, 
	attachment_id INTEGER, 
	coordination_attachment_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(company_id) REFERENCES supplier_risk_companies (id), 
	FOREIGN KEY(coordination_attachment_id) REFERENCES coordination_attachments (id)
);
CREATE TABLE coordination_contacts (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	participant_id INTEGER, 
	employer_id INTEGER, 
	contact_type VARCHAR(64) NOT NULL, 
	custom_name VARCHAR(250) NOT NULL, 
	employer_name VARCHAR(250) NOT NULL, 
	role VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE, 
	FOREIGN KEY(participant_id) REFERENCES coordination_participants (id) ON DELETE SET NULL, 
	FOREIGN KEY(employer_id) REFERENCES coordination_employers (id) ON DELETE SET NULL
);
CREATE TABLE coordination_coordinators (
	id INTEGER NOT NULL, 
	coordination_id INTEGER NOT NULL, 
	employer_id INTEGER, 
	participant_id INTEGER, 
	full_name VARCHAR(250) NOT NULL, 
	employer_name VARCHAR(250) NOT NULL, 
	role VARCHAR(150) NOT NULL, 
	phone VARCHAR(50) NOT NULL, 
	email VARCHAR(150) NOT NULL, 
	note TEXT NOT NULL, 
	active BOOLEAN NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id) ON DELETE CASCADE, 
	FOREIGN KEY(employer_id) REFERENCES coordination_employers (id) ON DELETE SET NULL, 
	FOREIGN KEY(participant_id) REFERENCES coordination_participants (id) ON DELETE SET NULL
);
CREATE TABLE coordination_risk_receipt_history (
	id INTEGER NOT NULL, 
	receipt_id INTEGER NOT NULL, 
	received_on_before DATE, 
	received_on_after DATE, 
	receipt_method_before VARCHAR(32) NOT NULL, 
	receipt_method_after VARCHAR(32) NOT NULL, 
	storage_location_before VARCHAR(300) NOT NULL, 
	storage_location_after VARCHAR(300) NOT NULL, 
	note_before TEXT NOT NULL, 
	note_after TEXT NOT NULL, 
	attachment_id_before INTEGER, 
	attachment_id_after INTEGER, 
	changed_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(receipt_id) REFERENCES coordination_risk_receipts (id) ON DELETE CASCADE
);
CREATE TABLE coordination_risk_submission_history (
	id INTEGER NOT NULL, 
	submission_id INTEGER NOT NULL, 
	from_status VARCHAR(32) NOT NULL, 
	to_status VARCHAR(32) NOT NULL, 
	submission_date DATE, 
	document_reference VARCHAR(300) NOT NULL, 
	expected_email VARCHAR(150) NOT NULL, 
	risks_text TEXT NOT NULL, 
	note TEXT NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(submission_id) REFERENCES coordination_employer_risk_submissions (id) ON DELETE CASCADE
);
CREATE TABLE test_exam_written_answers (
	id INTEGER NOT NULL, 
	exam_question_id INTEGER NOT NULL, 
	letter VARCHAR(1) NOT NULL, 
	position INTEGER NOT NULL, 
	text TEXT NOT NULL, 
	is_correct BOOLEAN NOT NULL, 
	image_stored_path VARCHAR(500) NOT NULL, 
	image_sha256 VARCHAR(64) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_exam_written_answers_letter UNIQUE (exam_question_id, letter), 
	FOREIGN KEY(exam_question_id) REFERENCES test_exam_written_questions (id)
);
CREATE TABLE coordination_supplier_risk_links (
	id INTEGER NOT NULL, 
	coordination_employer_id INTEGER NOT NULL, 
	supplier_risk_document_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_coordination_supplier_risk_links_pair UNIQUE (coordination_employer_id, supplier_risk_document_id), 
	FOREIGN KEY(coordination_employer_id) REFERENCES coordination_employers (id) ON DELETE CASCADE, 
	FOREIGN KEY(supplier_risk_document_id) REFERENCES supplier_risk_documents (id) ON DELETE RESTRICT
);
CREATE TABLE test_exam_written_choices (
	id INTEGER NOT NULL, 
	exam_id INTEGER NOT NULL, 
	exam_question_id INTEGER NOT NULL, 
	exam_answer_id INTEGER NOT NULL, 
	selected_letter VARCHAR(1) NOT NULL, 
	saved_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_test_exam_written_choices_question UNIQUE (exam_id, exam_question_id), 
	FOREIGN KEY(exam_id) REFERENCES test_exams (id), 
	FOREIGN KEY(exam_question_id) REFERENCES test_exam_written_questions (id), 
	FOREIGN KEY(exam_answer_id) REFERENCES test_exam_written_answers (id)
);
CREATE TABLE data_migration_flags (
                    name VARCHAR(100) NOT NULL PRIMARY KEY,
                    applied_at DATETIME NOT NULL
                );
INSERT INTO data_migration_flags VALUES('existing_measure_relevance_v1','2026-12-19 19:19:38.766913');
CREATE INDEX ix_findings_task_id ON findings (task_id);
CREATE INDEX ix_findings_entity ON findings (entity_type, entity_id);
CREATE INDEX ix_finding_status_events_finding_id ON finding_status_events (finding_id);
CREATE INDEX ix_audit_commission_members_audit_id ON audit_commission_members (audit_id);
CREATE INDEX ix_audit_question_snapshots_audit_id ON audit_question_snapshots (audit_id);
CREATE INDEX ix_audit_extraordinary_questions_status ON audit_extraordinary_questions (status);
CREATE INDEX ix_audit_extraordinary_targets_workplace_id ON audit_extraordinary_question_targets (workplace_id);
CREATE INDEX ix_audit_extraordinary_targets_status ON audit_extraordinary_question_targets (status);
CREATE INDEX ix_audit_extraordinary_targets_question_id ON audit_extraordinary_question_targets (question_id);
CREATE INDEX ix_audit_scope_processes_audit_id ON audit_scope_processes (audit_id);
CREATE INDEX ix_audit_section_summaries_audit_id ON audit_section_summaries (audit_id);
CREATE INDEX ix_control_results_entity ON control_results (entity_type, entity_id);
CREATE INDEX ix_bozp_inspection_commission_members_inspection_id ON bozp_inspection_commission_members (inspection_id);
CREATE INDEX ix_periodic_activity_occurrences_activity_id ON periodic_activity_occurrences (activity_id);
CREATE INDEX ix_periodic_calendar_occurrences_activity_id ON periodic_calendar_occurrences (activity_id);
CREATE INDEX ix_periodic_calendar_occurrences_display_year ON periodic_calendar_occurrences (display_year);
CREATE INDEX ix_periodic_calendar_occurrences_display_month ON periodic_calendar_occurrences (display_month);
CREATE INDEX ix_yearly_plan_items_year ON yearly_plan_items (year);
CREATE INDEX ix_yearly_plan_items_month ON yearly_plan_items (month);
CREATE INDEX ix_yearly_plan_item_moves_item_id ON yearly_plan_item_moves (item_id);
CREATE INDEX ix_yearly_plan_month_status_month ON yearly_plan_month_status (month);
CREATE INDEX ix_yearly_plan_month_status_year ON yearly_plan_month_status (year);
CREATE INDEX ix_yearly_plan_occurrences_month ON yearly_plan_occurrences (month);
CREATE INDEX ix_yearly_plan_occurrences_definition_id ON yearly_plan_occurrences (definition_id);
CREATE INDEX ix_yearly_plan_occurrences_display_year ON yearly_plan_occurrences (display_year);
CREATE INDEX ix_yearly_plan_occurrences_display_month ON yearly_plan_occurrences (display_month);
CREATE INDEX ix_yearly_plan_occurrences_year ON yearly_plan_occurrences (year);
CREATE INDEX ix_meeting_agenda_items_meeting_id ON meeting_agenda_items (meeting_id);
CREATE UNIQUE INDEX uq_control_authorities_code ON control_authorities (code);
CREATE UNIQUE INDEX uq_control_authorities_external_key ON control_authorities (external_key) WHERE external_key IS NOT NULL;
CREATE INDEX ix_control_authorities_active ON control_authorities (active);
CREATE INDEX ix_control_authorities_display_order ON control_authorities (display_order);
CREATE INDEX ix_state_supervisions_authority_office_id ON state_supervisions (authority_office_id);
CREATE INDEX ix_state_supervisions_workplace_id ON state_supervisions (workplace_id);
CREATE INDEX ix_state_supervisions_authority_name ON state_supervisions (authority_name);
CREATE INDEX ix_state_supervisions_authority_id ON state_supervisions (authority_id);
CREATE INDEX ix_state_supervisions_closed_at ON state_supervisions (closed_at);
CREATE INDEX ix_state_supervisions_status ON state_supervisions (status);
CREATE INDEX ix_state_supervisions_started_at ON state_supervisions (started_at);
CREATE INDEX ix_state_supervisions_ended_at ON state_supervisions (ended_at);
CREATE UNIQUE INDEX ix_accident_investigations_accident_id ON accident_investigations (accident_id);
CREATE INDEX ix_audit_verification_overrides_audit_id ON audit_verification_overrides (audit_id);
CREATE INDEX ix_finding_settlement_overview_items_overview ON finding_settlement_overview_items (overview_id);
CREATE INDEX ix_finding_settlement_overview_items_finding ON finding_settlement_overview_items (finding_id);
CREATE INDEX ix_inspection_section_summaries_inspection_id ON inspection_section_summaries (inspection_id);
CREATE INDEX ix_bozp_inspection_verification_overrides_inspection_id ON bozp_inspection_verification_overrides (inspection_id);
CREATE INDEX ix_bozp_inspection_methodology_snapshots_inspection_id ON bozp_inspection_methodology_snapshots (inspection_id);
CREATE INDEX ix_bozp_inspection_scope_selections_inspection_id ON bozp_inspection_scope_selections (inspection_id);
CREATE INDEX ix_hazard_library_template_revisions_template_id ON hazard_library_template_revisions (template_id);
CREATE INDEX ix_profession_exposed_groups_exposed_group_id ON profession_exposed_groups (exposed_group_id);
CREATE INDEX ix_profession_exposed_groups_profession_id ON profession_exposed_groups (profession_id);
CREATE INDEX ix_pbp_validation_approvals_measure_id ON pbp_validation_approvals (measure_id);
CREATE INDEX ix_bozp_coordinations_coordination_number ON bozp_coordinations (coordination_number);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_endangered_group_id ON pravidla_bezpecne_prace_editions (endangered_group_id);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_profession_id ON pravidla_bezpecne_prace_editions (profession_id);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_issued_at ON pravidla_bezpecne_prace_editions (issued_at);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_workplace_part_id ON pravidla_bezpecne_prace_editions (workplace_part_id);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_operation_id ON pravidla_bezpecne_prace_editions (operation_id);
CREATE INDEX ix_pravidla_bezpecne_prace_editions_workplace_id ON pravidla_bezpecne_prace_editions (workplace_id);
CREATE INDEX ix_similarity_checked_pairs_entity_type ON similarity_checked_pairs (entity_type);
CREATE INDEX ix_audit_question_support_snapshots_audit_id ON audit_question_support_snapshots (audit_id);
CREATE UNIQUE INDEX uq_thp_workers_personal_number ON thp_workers (personal_number) WHERE personal_number IS NOT NULL AND personal_number <> '';
CREATE INDEX ix_ozo_person_periods_ozo_person_id ON ozo_person_periods (ozo_person_id);
CREATE INDEX ix_qualification_certificate_periods_certificate_id ON qualification_certificate_periods (certificate_id);
CREATE INDEX ix_external_audit_visits_workplace_id ON external_audit_visits (workplace_id);
CREATE INDEX ix_external_audit_visits_external_audit_id ON external_audit_visits (external_audit_id);
CREATE INDEX ix_external_audit_visits_visit_date ON external_audit_visits (visit_date);
CREATE INDEX ix_external_audit_participants_role ON external_audit_participants (role);
CREATE INDEX ix_external_audit_participants_external_audit_id ON external_audit_participants (external_audit_id);
CREATE INDEX ix_external_audit_findings_finding_type ON external_audit_findings (finding_type);
CREATE INDEX ix_external_audit_findings_due_date ON external_audit_findings (due_date);
CREATE INDEX ix_external_audit_findings_external_audit_id ON external_audit_findings (external_audit_id);
CREATE INDEX ix_external_audit_findings_status ON external_audit_findings (status);
CREATE INDEX ix_control_authority_offices_authority_id ON control_authority_offices (authority_id);
CREATE UNIQUE INDEX uq_control_authority_offices_external_key ON control_authority_offices (external_key) WHERE external_key IS NOT NULL;
CREATE INDEX ix_control_authority_offices_active ON control_authority_offices (active);
CREATE INDEX ix_control_authority_offices_display_order ON control_authority_offices (display_order);
CREATE INDEX ix_state_supervision_participants_source ON state_supervision_participants (source_type, source_id);
CREATE INDEX ix_state_supervision_participants_role ON state_supervision_participants (role);
CREATE INDEX ix_state_supervision_participants_state_supervision_id ON state_supervision_participants (state_supervision_id);
CREATE INDEX ix_state_supervision_participants_list ON state_supervision_participants (state_supervision_id, active, display_order);
CREATE INDEX ix_state_supervision_required_documents_due_at ON state_supervision_required_documents (due_at);
CREATE INDEX ix_state_supervision_required_documents_state_supervision_id ON state_supervision_required_documents (state_supervision_id);
CREATE INDEX ix_state_supervision_required_documents_list ON state_supervision_required_documents (state_supervision_id, active, display_order);
CREATE INDEX ix_state_supervision_timeline_items_occurred_at ON state_supervision_timeline_items (occurred_at);
CREATE INDEX ix_state_supervision_timeline_items_state_supervision_id ON state_supervision_timeline_items (state_supervision_id);
CREATE INDEX ix_state_supervision_timeline_items_list ON state_supervision_timeline_items (state_supervision_id, active, display_order);
CREATE INDEX ix_coordination_pbp_revisions_coordination_id ON coordination_pbp_revisions (coordination_id);
CREATE INDEX ix_coordination_workplaces_operation_id ON coordination_workplaces (operation_id);
CREATE INDEX ix_coordination_workplaces_coordination_id ON coordination_workplaces (coordination_id);
CREATE INDEX ix_pravidla_bezpecne_prace_edition_rules_edition_id ON pravidla_bezpecne_prace_edition_rules (edition_id);
CREATE INDEX ix_coordination_employers_coordination_id ON coordination_employers (coordination_id);
CREATE INDEX ix_coordination_measures_coordination_id ON coordination_measures (coordination_id);
CREATE INDEX ix_test_exams_test_definition_id ON test_exams (test_definition_id);
CREATE INDEX ix_test_exams_employee_id ON test_exams (employee_id);
CREATE INDEX ix_test_definition_oral_topics_test_id ON test_definition_oral_topics (test_id);
CREATE INDEX ix_test_definition_written_topics_test_id ON test_definition_written_topics (test_id);
CREATE INDEX ix_test_oral_questions_topic_id ON test_oral_questions (topic_id);
CREATE INDEX ix_test_written_questions_topic_id ON test_written_questions (topic_id);
CREATE INDEX ix_test_employees_workplace_id ON test_employees (workplace_id);
CREATE INDEX ix_thp_worker_roles_responsibility_role_id ON thp_worker_roles (responsibility_role_id);
CREATE INDEX ix_thp_worker_roles_thp_worker_id ON thp_worker_roles (thp_worker_id);
CREATE INDEX ix_external_audit_visit_participants_visit_id ON external_audit_visit_participants (visit_id);
CREATE INDEX ix_external_audit_visit_participants_participant_id ON external_audit_visit_participants (participant_id);
CREATE INDEX ix_external_audit_finding_task_links_finding_id ON external_audit_finding_task_links (finding_id);
CREATE INDEX ix_external_audit_finding_task_links_task_id ON external_audit_finding_task_links (task_id);
CREATE INDEX ix_coordination_attachments_coordination_id ON coordination_attachments (coordination_id);
CREATE INDEX ix_coordination_attachments_coordination_employer_id ON coordination_attachments (coordination_employer_id);
CREATE INDEX ix_coordination_participants_coordination_employer_id ON coordination_participants (coordination_employer_id);
CREATE INDEX ix_coordination_employer_activities_coordination_workplace_id ON coordination_employer_activities (coordination_workplace_id);
CREATE INDEX ix_coordination_employer_activities_coordination_employer_id ON coordination_employer_activities (coordination_employer_id);
CREATE UNIQUE INDEX ix_coordination_risk_receipts_coordination_employer_id ON coordination_risk_receipts (coordination_employer_id);
CREATE UNIQUE INDEX ix_coordination_employer_risk_submissions_coordination_employer_id ON coordination_employer_risk_submissions (coordination_employer_id);
CREATE INDEX ix_coordination_employer_risk_submissions_task_id ON coordination_employer_risk_submissions (task_id);
CREATE INDEX ix_test_written_question_answers_question_id ON test_written_question_answers (question_id);
CREATE INDEX ix_test_employee_roles_employee_id ON test_employee_roles (employee_id);
CREATE INDEX ix_test_employee_roles_responsibility_role_id ON test_employee_roles (responsibility_role_id);
CREATE INDEX ix_test_exam_examiners_exam_id ON test_exam_examiners (exam_id);
CREATE INDEX ix_test_exam_oral_questions_exam_id ON test_exam_oral_questions (exam_id);
CREATE INDEX ix_test_exam_written_questions_exam_id ON test_exam_written_questions (exam_id);
CREATE INDEX ix_coordination_contacts_coordination_id ON coordination_contacts (coordination_id);
CREATE INDEX ix_coordination_contacts_employer_id ON coordination_contacts (employer_id);
CREATE INDEX ix_coordination_contacts_participant_id ON coordination_contacts (participant_id);
CREATE INDEX ix_coordination_coordinators_participant_id ON coordination_coordinators (participant_id);
CREATE INDEX ix_coordination_coordinators_employer_id ON coordination_coordinators (employer_id);
CREATE INDEX ix_coordination_coordinators_coordination_id ON coordination_coordinators (coordination_id);
CREATE INDEX ix_coordination_risk_receipt_history_receipt_id ON coordination_risk_receipt_history (receipt_id);
CREATE INDEX ix_coordination_risk_submission_history_submission_id ON coordination_risk_submission_history (submission_id);
CREATE INDEX ix_test_exam_written_answers_question_id ON test_exam_written_answers (exam_question_id);
CREATE INDEX ix_coordination_supplier_risk_links_supplier_risk_document_id ON coordination_supplier_risk_links (supplier_risk_document_id);
CREATE INDEX ix_coordination_supplier_risk_links_coordination_employer_id ON coordination_supplier_risk_links (coordination_employer_id);
CREATE INDEX ix_test_exam_written_choices_exam_id ON test_exam_written_choices (exam_id);
CREATE UNIQUE INDEX uq_test_employee_central_links_employee ON test_employee_central_links (test_employee_id);
CREATE UNIQUE INDEX uq_test_employee_central_links_worker ON test_employee_central_links (thp_worker_id);
CREATE UNIQUE INDEX uq_finding_settlement_overviews_source_sequence ON finding_settlement_overviews (source_type, sequence_number);
CREATE INDEX idx_profession_exposed_groups_profession
        ON profession_exposed_groups (profession_id)
        ;
CREATE INDEX idx_profession_exposed_groups_group
        ON profession_exposed_groups (exposed_group_id)
        ;
CREATE INDEX ix_audits_workplace_id ON audits (workplace_id);
CREATE INDEX ix_legal_requirements_parent_requirement_id ON legal_requirements(parent_requirement_id);
CREATE UNIQUE INDEX uq_legal_document_versions_document_source_eli ON legal_document_versions (legal_document_id, source_eli);
CREATE INDEX idx_hazard_risk_assessment_groups_assessment
        ON hazard_risk_assessment_exposed_groups (assessment_id)
        ;
CREATE INDEX idx_hazard_existing_measure_groups_measure
        ON hazard_existing_measure_exposed_groups (measure_id)
        ;
CREATE UNIQUE INDEX idx_hazard_existing_measure_groups_unique
        ON hazard_existing_measure_exposed_groups (
            measure_id, source_type, exposed_group_id
        )
        ;
CREATE UNIQUE INDEX uq_supplier_risk_documents_coordination_attachment
        ON supplier_risk_documents (coordination_attachment_id)
        WHERE coordination_attachment_id IS NOT NULL
        ;
CREATE UNIQUE INDEX uq_supplier_risk_companies_ico
        ON supplier_risk_companies (ico)
        WHERE ico IS NOT NULL AND TRIM(ico) <> ''
        ;
CREATE INDEX idx_supplier_risk_documents_company
        ON supplier_risk_documents (company_id)
        ;
CREATE UNIQUE INDEX idx_hazard_library_template_operations_unique
        ON hazard_library_template_operations (template_id, operation_id)
        ;
CREATE INDEX idx_hl_template_assessment_groups_assessment
        ON hazard_library_template_assessment_exposed_groups (assessment_id)
        ;
CREATE INDEX idx_hazard_library_existing_measure_groups_measure
        ON hazard_library_template_existing_measure_exposed_groups (measure_id)
        ;
CREATE UNIQUE INDEX idx_hazard_library_existing_measure_groups_unique
        ON hazard_library_template_existing_measure_exposed_groups (
            measure_id, source_type, exposed_group_id
        )
        ;
CREATE UNIQUE INDEX idx_hazard_library_template_revisions_unique
        ON hazard_library_template_revisions (template_id, revision_number)
        ;
CREATE INDEX idx_hazard_library_template_legal_links_template
        ON hazard_library_template_legal_links (template_id)
        ;
CREATE INDEX idx_hazard_library_template_legal_links_document
        ON hazard_library_template_legal_links (legal_document_id)
        ;
CREATE INDEX idx_pbp_editions_scope_issued
        ON pravidla_bezpecne_prace_editions (
            endangered_group_id,
            operation_id,
            workplace_id,
            workplace_part_id,
            issued_at
        )
        ;
CREATE INDEX idx_pbp_editions_profession_scope_issued
        ON pravidla_bezpecne_prace_editions (
            profession_id,
            operation_id,
            workplace_id,
            workplace_part_id,
            issued_at
        )
        ;
CREATE INDEX idx_pbp_validation_approvals_measure
        ON pbp_validation_approvals (measure_id)
        ;
CREATE INDEX idx_bozp_coordinations_number
        ON bozp_coordinations (coordination_number)
        ;
CREATE INDEX idx_bozp_coordinations_meeting_date
        ON bozp_coordinations (meeting_date)
        ;
CREATE INDEX idx_bozp_coordinations_valid_to
        ON bozp_coordinations (valid_to)
        ;
CREATE INDEX idx_coordination_employers_coordination
        ON coordination_employers (coordination_id)
        ;
CREATE INDEX idx_coordination_participants_employer
        ON coordination_participants (coordination_employer_id)
        ;
CREATE INDEX idx_coordination_coordinators_coordination
        ON coordination_coordinators (coordination_id)
        ;
CREATE INDEX idx_coordination_workplaces_coordination
        ON coordination_workplaces (coordination_id)
        ;
CREATE INDEX idx_coordination_employer_activities_employer
        ON coordination_employer_activities (coordination_employer_id)
        ;
CREATE INDEX idx_coordination_employer_activities_workplace
        ON coordination_employer_activities (coordination_workplace_id)
        ;
CREATE INDEX idx_coordination_measures_coordination
        ON coordination_measures (coordination_id)
        ;
CREATE UNIQUE INDEX idx_coordination_measures_template
        ON coordination_measures (coordination_id, template_code)
        WHERE template_code IS NOT NULL AND template_code != ''
        ;
CREATE INDEX idx_coordination_contacts_coordination
        ON coordination_contacts (coordination_id)
        ;
CREATE INDEX idx_coordination_contacts_participant
        ON coordination_contacts (participant_id)
        ;
CREATE INDEX idx_coordination_contacts_employer
        ON coordination_contacts (employer_id)
        ;
CREATE INDEX idx_coordination_employer_risk_submissions_employer
        ON coordination_employer_risk_submissions (coordination_employer_id)
        ;
CREATE INDEX idx_coordination_risk_submission_history_submission
        ON coordination_risk_submission_history (submission_id)
        ;
CREATE INDEX idx_coordination_risk_receipts_employer
        ON coordination_risk_receipts (coordination_employer_id)
        ;
CREATE INDEX idx_coordination_risk_receipt_history_receipt
        ON coordination_risk_receipt_history (receipt_id)
        ;
CREATE INDEX idx_coordination_attachments_coordination
        ON coordination_attachments (coordination_id)
        ;
CREATE INDEX idx_coordination_attachments_employer
        ON coordination_attachments (coordination_employer_id)
        ;
CREATE INDEX idx_coordination_pbp_revisions_coordination
        ON coordination_pbp_revisions (coordination_id)
        ;
COMMIT;
