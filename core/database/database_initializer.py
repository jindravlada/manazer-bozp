from datetime import datetime

from sqlalchemy import text

from core.database.session import create_database


def _db_engine():
    from core.database.session import engine, reconfigure_database_engine

    reconfigure_database_engine()
    return engine


LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL = {
    "instance": 0,
    "catalog": 0,
}


def initialize_database() -> None:
    from core.models.attachment import Attachment  # noqa: F401
    from core.shared.modely.finding import Finding  # noqa: F401
    from core.shared.modely.finding_status_event import FindingStatusEvent  # noqa: F401
    from core.shared.modely.finding_settlement_overview import (  # noqa: F401
        FindingSettlementOverview,
        FindingSettlementOverviewItem,
    )
    from moduly.audity.modely.audit import Audit  # noqa: F401
    from moduly.audity.modely.audit_commission_member import AuditCommissionMember  # noqa: F401
    from moduly.audity.modely.audit_program import (  # noqa: F401
        AuditProgram,
        AuditProgramVisit,
        AuditProgramVisitProcess,
        AuditProgramWorkplace,
    )
    from moduly.ukoly.modely.task import Task  # noqa: F401
    from moduly.schuzky.modely.meeting import Meeting  # noqa: F401
    from moduly.schuzky.modely.meeting_agenda_item import MeetingAgendaItem  # noqa: F401
    from moduly.schuzky.modely.meeting_event_type import MeetingEventType  # noqa: F401
    from moduly.schuzky.modely.meeting_template import MeetingTemplate  # noqa: F401
    from moduly.periodicke_cinnosti.modely.periodic_activity import (  # noqa: F401
        PeriodicActivity,
    )
    from moduly.periodicke_cinnosti.modely.periodic_activity_occurrence import (  # noqa: F401
        PeriodicActivityOccurrence,
    )
    from moduly.periodicke_cinnosti.modely.periodic_calendar_occurrence import (  # noqa: F401
        PeriodicCalendarOccurrence,
    )
    from moduly.rocni_plan.modely.yearly_plan_item import YearlyPlanItem  # noqa: F401
    from moduly.rocni_plan.modely.yearly_plan_item_move import (  # noqa: F401
        YearlyPlanItemMove,
    )
    from moduly.rocni_plan.modely.yearly_plan_month_status import (  # noqa: F401
        YearlyPlanMonthStatus,
    )
    from moduly.rocni_plan.modely.yearly_plan_occurrence import (  # noqa: F401
        YearlyPlanOccurrence,
    )
    from moduly.kontroly.modely.control import Control  # noqa: F401
    from moduly.kontroly.modely.thp_monthly_control import ThpMonthlyControl  # noqa: F401
    from moduly.kontroly.modely.thp_yearly_kl_usage import ThpYearlyKlUsage  # noqa: F401
    from moduly.nastaveni.modely.employer import Employer  # noqa: F401
    from moduly.nastaveni.modely.thp_worker import ThpWorker  # noqa: F401
    from moduly.nastaveni.modely.thp_worker_role import ThpWorkerRole  # noqa: F401
    from moduly.nastaveni.modely.test_employee_central_link import (  # noqa: F401
        TestEmployeeCentralLink,
    )
    from moduly.nastaveni.modely.person import Person  # noqa: F401
    from moduly.nastaveni.modely.workplace import Workplace  # noqa: F401
    from moduly.nastaveni.modely.responsibility_role import ResponsibilityRole  # noqa: F401
    from moduly.testy.modely.test_employee import TestEmployee  # noqa: F401
    from moduly.testy.modely.test_employee_role import TestEmployeeRole  # noqa: F401
    from moduly.testy.modely.written_question_topic import WrittenQuestionTopic  # noqa: F401
    from moduly.testy.modely.written_question import WrittenQuestion  # noqa: F401
    from moduly.testy.modely.written_question_answer import WrittenQuestionAnswer  # noqa: F401
    from moduly.testy.modely.oral_question_topic import OralQuestionTopic  # noqa: F401
    from moduly.testy.modely.oral_question import OralQuestion  # noqa: F401
    from moduly.testy.modely.test_definition import TestDefinition  # noqa: F401
    from moduly.testy.modely.test_definition_written_topic import (  # noqa: F401
        TestDefinitionWrittenTopic,
    )
    from moduly.testy.modely.test_definition_oral_topic import (  # noqa: F401
        TestDefinitionOralTopic,
    )
    from moduly.testy.modely.test_exam import TestExam  # noqa: F401
    from moduly.testy.modely.test_exam_examiner import TestExamExaminer  # noqa: F401
    from moduly.testy.modely.test_exam_written_question import (  # noqa: F401
        TestExamWrittenQuestion,
    )
    from moduly.testy.modely.test_exam_written_answer import (  # noqa: F401
        TestExamWrittenAnswer,
    )
    from moduly.testy.modely.test_exam_oral_question import TestExamOralQuestion  # noqa: F401
    from moduly.testy.modely.test_exam_written_choice import (  # noqa: F401
        TestExamWrittenChoice,
    )
    from moduly.testy.modely.test_exam_validity_tracking import (  # noqa: F401
        TestExamValidityTracking,
    )
    from moduly.nastaveni.modely.exposed_group import ExposedGroup  # noqa: F401
    from moduly.kniha_urazu.modely.accident import Accident  # noqa: F401
    from moduly.kniha_urazu.modely.accident_dpn_evidence import (  # noqa: F401
        AccidentDpnCareReturn,
        AccidentDpnCareShared,
        AccidentDpnRecordUpdate,
        AccidentDpnSicknessSend,
    )
    from moduly.kniha_urazu.modely.accident_dpn_period import AccidentDpnPeriod  # noqa: F401
    from moduly.kniha_urazu.modely.accident_hospitalization import (  # noqa: F401
        AccidentHospitalization,
    )
    from moduly.kniha_urazu.modely.accident_record_version import (  # noqa: F401
        AccidentRecordChangeIdentity,
        AccidentRecordObligation,
        AccidentRecordObligationRecipient,
        AccidentRecordVersion,
        AccidentRecordVersionReason,
    )
    from moduly.kniha_urazu.modely.investigation import AccidentInvestigation  # noqa: F401
    from moduly.vysetrovani_mu.modely.mu_investigation import MuInvestigation  # noqa: F401
    from moduly.proverky.modely.bozp_annual_report import BozpAnnualReport  # noqa: F401
    from moduly.audity.modely.audit_annual_report import AuditAnnualReport  # noqa: F401
    from moduly.audity.modely.audit_program_final_report import AuditProgramFinalReport  # noqa: F401
    from moduly.audity.modely.audit_process_maturity_snapshot import (  # noqa: F401
        AuditProcessMaturitySnapshot,
    )
    from moduly.proverky.modely.bozp_inspection import BozpInspection  # noqa: F401
    from moduly.proverky.modely.bozp_inspection_commission_member import (  # noqa: F401
        BozpInspectionCommissionMember,
    )
    from moduly.proverky.modely.bozp_inspection_verification_override import (  # noqa: F401
        BozpInspectionVerificationOverride,
    )
    from moduly.proverky.modely.bozp_inspection_methodology_snapshot import (  # noqa: F401
        BozpInspectionMethodologySnapshot,
    )
    from moduly.proverky.modely.bozp_inspection_scope_selection import (  # noqa: F401
        BozpInspectionScopeSelection,
    )
    from moduly.audity.modely.audit_verification_override import (  # noqa: F401
        AuditVerificationOverride,
    )
    from moduly.audity.modely.audit_question_snapshot import (  # noqa: F401
        AuditQuestionSnapshot,
    )
    from moduly.audity.modely.audit_question_support_snapshot import (  # noqa: F401
        AuditQuestionSupportSnapshot,
    )
    from moduly.audity.modely.audit_scope_process import AuditScopeProcess  # noqa: F401
    from moduly.audity.modely.audit_section_summary import (  # noqa: F401
        AuditSectionSummary,
    )
    from moduly.proverky.modely.inspection_section_summary import (  # noqa: F401
        InspectionSectionSummary,
    )
    from moduly.audity.modely.audit_extraordinary_question import (  # noqa: F401
        AuditExtraordinaryQuestion,
        AuditExtraordinaryQuestionTarget,
    )
    from moduly.externi_audity.modely import (  # noqa: F401
        ExternalAudit,
        ExternalAuditFinding,
        ExternalAuditFindingTaskLink,
        ExternalAuditParticipant,
        ExternalAuditVisit,
        ExternalAuditVisitParticipant,
    )
    from moduly.statni_dozor.modely import (  # noqa: F401
        ControlAuthority,
        ControlAuthorityOffice,
        StateSupervision,
        StateSupervisionParticipant,
        StateSupervisionRequiredDocument,
        StateSupervisionTimelineItem,
    )
    from moduly.smlouvy_ozo.modely.ozo_contract import OzoContract  # noqa: F401
    from moduly.smlouvy_ozo.modely.ozo_person import OzoPerson  # noqa: F401
    from moduly.smlouvy_ozo.modely.ozo_person_period import OzoPersonPeriod  # noqa: F401
    from moduly.smlouvy_ozo.modely.qualification_certificate import (  # noqa: F401
        QualificationCertificate,
    )
    from moduly.smlouvy_ozo.modely.qualification_certificate_period import (  # noqa: F401
        QualificationCertificatePeriod,
    )
    from moduly.pravni_pozadavky.modely.legal_requirement import LegalRequirement  # noqa: F401
    from moduly.pravni_pozadavky.modely.legal_requirement_check import (  # noqa: F401
        LegalRequirementCheck,
    )
    from moduly.pravni_pozadavky.modely.legal_requirement_sanction import (  # noqa: F401
        LegalRequirementSanction,
    )
    from moduly.pravni_pozadavky.modely.legal_requirement_source import (  # noqa: F401
        LegalRequirementSource,
    )
    from moduly.pravni_pozadavky.modely.legal_document import LegalDocument  # noqa: F401
    from moduly.pravni_pozadavky.modely.legal_document_version import (  # noqa: F401
        LegalDocumentVersion,
    )
    from moduly.pravni_pozadavky.modely.legal_section import LegalSection  # noqa: F401
    from moduly.pravni_pozadavky.modely.legal_change import LegalChange  # noqa: F401
    from moduly.pravni_pozadavky.modely.legal_change_section import LegalChangeSection  # noqa: F401
    from moduly.pravni_pozadavky.modely.legal_check_run import LegalCheckRun  # noqa: F401
    from core.shared.modely.entity_link import EntityLink  # noqa: F401
    from core.shared.modely.control_result import ControlResult  # noqa: F401
    from core.shared.modely.similarity_checked_pair import SimilarityCheckedPair  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_identification import HazardIdentification  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_inventory_item import HazardInventoryItem  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_event import HazardEvent  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_risk_assessment import HazardRiskAssessment  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_existing_measure import HazardExistingMeasure  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_existing_measure_exposed_group import (  # noqa: F401
        HazardExistingMeasureExposedGroup,
    )
    from moduly.rizeni_rizik.modely.hazard_required_measure import HazardRequiredMeasure  # noqa: F401
    from moduly.rizeni_rizik.modely.risk_measure_review import RiskMeasureReview  # noqa: F401
    from moduly.rizeni_rizik.modely.risk_measure_review_item import (  # noqa: F401
        RiskMeasureReviewItem,
    )
    from moduly.rizeni_rizik.modely.hazard_identification_photo import (  # noqa: F401
        HazardIdentificationPhoto,
    )
    from moduly.rizeni_rizik.modely.hazard_library_template import HazardLibraryTemplate  # noqa: F401
    from moduly.rizeni_rizik.modely.hazard_library_template_measure import (  # noqa: F401
        HazardLibraryTemplateExistingMeasure,
        HazardLibraryTemplateRequiredMeasure,
    )
    from moduly.rizeni_rizik.modely.hazard_library_template_existing_measure_exposed_group import (  # noqa: F401
        HazardLibraryTemplateExistingMeasureExposedGroup,
    )
    from moduly.rizeni_rizik.modely.hazard_source_category import (  # noqa: F401
        HazardSourceCategory,
    )
    from moduly.rizeni_rizik.modely.hazard_library_template_operation import (  # noqa: F401
        HazardLibraryTemplateOperation,
    )
    from moduly.rizeni_rizik.modely.hazard_library_template_revision import (  # noqa: F401
        HazardLibraryTemplateRevision,
    )
    from moduly.rizeni_rizik.modely.hazard_library_template_legal_link import (  # noqa: F401
        HazardLibraryTemplateLegalLink,
    )
    from moduly.rizeni_rizik.modely.pbp_validation_approval import (  # noqa: F401
        PbpValidationApproval,
    )
    from moduly.rizeni_rizik.modely.pravidla_bezpecne_prace_edition import (  # noqa: F401
        PravidlaBezpecnePraceEdition,
        PravidlaBezpecnePraceEditionRule,
    )
    from moduly.rizeni_rizik.modely.profession import Profession  # noqa: F401
    from moduly.rizeni_rizik.modely.supplier_risk import (  # noqa: F401
        SupplierRiskCompany,
        SupplierRiskDocument,
    )
    from moduly.rizeni_rizik.modely.profession_exposed_group import (  # noqa: F401
        ProfessionExposedGroup,
    )
    from moduly.koordinace_bozp.modely.bozp_coordination import BozpCoordination  # noqa: F401
    from moduly.koordinace_bozp.modely.coordination_employer import (  # noqa: F401
        CoordinationEmployer,
    )
    from moduly.koordinace_bozp.modely.coordination_participant import (  # noqa: F401
        CoordinationParticipant,
    )
    from moduly.koordinace_bozp.modely.coordination_coordinator import (  # noqa: F401
        CoordinationCoordinator,
    )
    from moduly.koordinace_bozp.modely.coordination_workplace import (  # noqa: F401
        CoordinationWorkplace,
    )
    from moduly.koordinace_bozp.modely.coordination_employer_activity import (  # noqa: F401
        CoordinationEmployerActivity,
    )
    from moduly.koordinace_bozp.modely.coordination_measure import (  # noqa: F401
        CoordinationMeasure,
    )
    from moduly.koordinace_bozp.modely.coordination_contact import (  # noqa: F401
        CoordinationContact,
    )
    from moduly.koordinace_bozp.modely.coordination_employer_risk_submission import (  # noqa: F401
        CoordinationEmployerRiskSubmission,
        CoordinationRiskSubmissionHistory,
    )
    from moduly.koordinace_bozp.modely.coordination_risk_receipt import (  # noqa: F401
        CoordinationRiskReceipt,
        CoordinationRiskReceiptHistory,
    )
    from moduly.koordinace_bozp.modely.coordination_attachment import (  # noqa: F401
        CoordinationAttachment,
    )
    from moduly.koordinace_bozp.modely.coordination_supplier_risk_link import (  # noqa: F401
        CoordinationSupplierRiskLink,
    )
    from moduly.koordinace_bozp.modely.coordination_pbp_revision import (  # noqa: F401
        CoordinationPbpRevision,
    )
    from core.ai_oponentni.modely.ai_peer_review import (  # noqa: F401
        AiPeerReview,
        AiPeerReviewBatch,
    )
    from core.ai_oponentni.modely.ai_unassigned_proposal import AiUnassignedProposal  # noqa: F401
    from core.ai_oponentni.modely.ai_proposal_package import AiProposalPackageRecord  # noqa: F401
    from moduly.statistiky.modely.historicka_evidence import (  # noqa: F401
        HistorickaHospitalizace,
        HistorickaImportniDavka,
        HistorickaUplnostEvidence,
        HistorickeDpnObdobi,
        HistorickyPracovniUraz,
        HistorickySouhrnnyUdaj,
        HistorickyStatistickyVstup,
    )
    from moduly.statistiky.modely.nemoc_souvisejici import (  # noqa: F401
        NemocDpnObdobi,
        NemocSouvisejiciSPraci,
    )
    from moduly.statistiky.modely.statisticke_zazemi import (  # noqa: F401
        UlozenaHraniceEvidence,
        UlozenaKategorieDelkyZamestnani,
        UlozenaVekovaKategorie,
        UlozenyMesicniVstup,
        UlozenyRocniCil,
        UlozenyStatistickyProfil,
    )

    create_database()
    _ensure_thp_worker_title_columns()
    _ensure_thp_worker_central_columns()
    _ensure_thp_worker_employment_start()
    _ensure_thp_worker_birth_date()
    _ensure_thp_worker_pohlavi_a_cz_isco()
    _ensure_test_employee_central_links()
    _ensure_ozo_person_title_columns()
    _ensure_ozo_person_period_notify_columns()
    _ensure_ozo_contract_termination_columns()
    _migrate_ozo_person_periods()
    _ensure_employer_columns()
    _ensure_task_columns()
    _ensure_accident_columns()
    _ensure_nemoci_souvisejici_s_praci()
    _ensure_statisticke_zazemi()
    _ensure_historicka_evidence()
    _ensure_investigation_columns()
    _ensure_control_columns()
    _ensure_person_columns()
    _ensure_mu_investigation_columns()
    _ensure_finding_columns()
    _ensure_finding_status_events_table()
    _ensure_finding_settlement_overview_tables()
    _ensure_control_result_columns()
    _ensure_audit_commission_table()
    _ensure_bozp_inspection_commission_table()
    _ensure_bozp_inspection_columns()
    _ensure_bozp_inspection_verification_override_table()
    _ensure_bozp_inspection_scope_selections()
    _ensure_bozp_inspection_methodology_snapshots()
    _ensure_audit_verification_override_table()
    _ensure_bozp_annual_report_table()
    _ensure_audit_annual_report_table()
    _ensure_audit_process_maturity_snapshot_table()
    _ensure_audit_program_final_report_table()
    _ensure_workplace_audit_columns()
    _ensure_workplace_hierarchy_columns()
    _ensure_responsibility_roles_table()
    _ensure_responsibility_role_cz_isco()
    _ensure_test_employee_tables()
    _ensure_test_written_question_topics_table()
    _ensure_test_written_question_tables()
    _ensure_test_oral_question_tables()
    _ensure_test_definition_tables()
    _ensure_test_exam_tables()
    _ensure_exposed_groups_table()
    _ensure_professions_tables()
    _ensure_hazard_source_categories_table()
    _ensure_audit_program_columns()
    _ensure_audit_program_workplace_columns()
    _ensure_audit_program_link_columns()
    _ensure_audit_columns()
    _ensure_legal_requirement_columns()
    _ensure_legal_requirement_sources_table()
    _ensure_legal_change_columns()
    _ensure_legal_change_sections_table()
    _ensure_legal_document_columns()
    _ensure_legal_document_version_columns()
    _ensure_legal_check_run_columns()
    _ensure_hazard_identifications_table()
    _ensure_hazard_inventory_items_table()
    _migrate_drop_hazard_inventory_relations()
    _ensure_hazard_events_table()
    _migrate_hazard_events_drop_identified_hazards()
    _ensure_hazard_risk_assessments_table()
    _ensure_hazard_risk_assessment_exposed_groups_table()
    _migrate_hazard_risk_assessment_groups_and_drop_consequence()
    _migrate_exposed_target_source_type_columns()
    _ensure_hazard_existing_measures_table()
    _ensure_data_migration_flags_table()
    _ensure_hazard_existing_measure_exposed_groups_table()
    _ensure_hazard_required_measures_table()
    _ensure_risk_measure_reviews_table()
    _ensure_risk_measure_review_items_table()
    _ensure_supplier_risk_tables()
    _ensure_hazard_identification_photos_table()
    _ensure_hazard_library_templates_table()
    _ensure_hazard_library_template_operations_table()
    _ensure_hazard_library_template_events_table()
    _migrate_hazard_library_template_master_catalog()
    _ensure_hazard_library_template_assessments_table()
    _ensure_hazard_library_template_assessment_exposed_groups_table()
    _migrate_hazard_library_template_assessment_groups_and_drop_consequence()
    _ensure_hazard_library_template_measures_tables()
    _ensure_hazard_library_template_existing_measure_exposed_groups_table()
    _run_existing_measure_relevance_backfill_once()
    _ensure_hazard_library_template_revisions_table()
    _ensure_hazard_library_template_legal_links_table()
    _ensure_pravidla_bezpecne_prace_editions_tables()
    _ensure_pbp_validation_approvals_table()
    _ensure_bozp_coordinations_table()
    _ensure_ai_peer_reviews_table()
    _ensure_ai_peer_review_batches_table()
    _ensure_ai_unassigned_proposals_table()
    _ensure_ai_proposal_packages_table()
    _migrate_legal_document_types()
    _ensure_meeting_minutes_columns()
    _ensure_meeting_event_type_column()
    _ensure_meeting_priority_column()
    _ensure_meeting_external_participants_column()
    _ensure_meeting_remind_from_column()
    _ensure_meeting_organizer_source_columns()
    _ensure_periodic_occurrence_columns()
    _ensure_periodic_calendar_columns()
    _ensure_periodic_calendar_occurrence_table()
    _ensure_meeting_event_types_table()
    _ensure_meeting_agenda_items_table()
    _ensure_meeting_templates_table()
    _ensure_meeting_template_organizer_source_columns()
    _ensure_yearly_plan_repeat_columns()
    _normalize_task_status_values()
    _normalize_meeting_status_values()
    _normalize_accident_legacy_values()
    _ensure_control_authority_catalog()
    from moduly.kniha_urazu.sluzby.cz_isco_urazu import (
        doplnit_prazdne_cz_isco_z_druhu_prace,
    )

    doplnit_prazdne_cz_isco_z_druhu_prace()


def _ensure_control_authority_catalog() -> None:
    from moduly.statni_dozor.sluzby.control_authority_catalog_seed_service import (
        ensure_control_authority_catalog,
    )

    if not _table_exists("control_authorities") or not _table_exists(
        "control_authority_offices"
    ):
        return
    ensure_control_authority_catalog()


def _table_columns(table_name: str) -> set[str]:
    if not _table_exists(table_name):
        return set()
    with _db_engine().connect() as connection:
        columns = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        return {column[1] for column in columns}


def _table_exists(table_name: str) -> bool:
    with _db_engine().connect() as connection:
        row = connection.execute(
            text(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = :table_name"
            ),
            {"table_name": table_name},
        ).fetchone()
        return row is not None


def _is_hazard_library_master_catalog_migration_complete() -> bool:
    if _table_exists("hazard_library_template_items"):
        return False

    template_columns = _table_columns("hazard_library_templates")
    if not template_columns or "category" not in template_columns:
        return False

    event_columns = _table_columns("hazard_library_template_events")
    if not event_columns or "template_id" not in event_columns:
        return False
    if "template_item_id" in event_columns:
        return False

    return True


def _add_column(table_name: str, column_sql: str) -> None:
    column_name = column_sql.split(None, 1)[0]
    if column_name in _table_columns(table_name):
        return
    with _db_engine().connect() as connection:
        connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_sql}"))
        connection.commit()


def _sqlite_column_type(column) -> str:
    type_name = column.type.__class__.__name__
    if type_name == "String":
        length = getattr(column.type, "length", None) or 255
        return f"VARCHAR({int(length)})"
    return {
        "Text": "TEXT",
        "UnicodeText": "TEXT",
        "Integer": "INTEGER",
        "BigInteger": "INTEGER",
        "SmallInteger": "INTEGER",
        "Boolean": "BOOLEAN",
        "Date": "DATE",
        "DateTime": "DATETIME",
        "Float": "FLOAT",
        "Numeric": "NUMERIC",
    }.get(type_name, "TEXT")


def _ensure_mapped_columns(model) -> None:
    """Doplní sloupce modelu, které ve staré tabulce ještě nejsou.

    Nový sloupec je prázdný. Hodnoty už uložených sloupců se nemění.
    """
    table_name = model.__tablename__
    existing = _table_columns(table_name)
    if not existing:
        return
    for column in model.__table__.columns:
        if column.primary_key or column.name in existing:
            continue
        _add_column(table_name, f"{column.name} {_sqlite_column_type(column)}")
        existing.add(column.name)


def _ensure_meeting_minutes_columns() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "proceedings" not in columns:
        _add_column("meetings", "proceedings TEXT DEFAULT ''")
    if "conclusions" not in columns:
        _add_column("meetings", "conclusions TEXT DEFAULT ''")
    if "notes" not in columns:
        _add_column("meetings", "notes TEXT DEFAULT ''")


def _ensure_meeting_event_type_column() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "event_type" not in columns:
        _add_column("meetings", "event_type VARCHAR(100) DEFAULT 'Schůzka' NOT NULL")


def _ensure_meeting_priority_column() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "priority" not in columns:
        _add_column("meetings", "priority VARCHAR(30) DEFAULT 'Normální' NOT NULL")


def _ensure_periodic_calendar_columns() -> None:
    """Doplní kotvu kalendářní periody a odvodí ji u starších činností.

    Opakované spuštění už nastavené ani ručně upravené hodnoty nepřepisuje.
    """
    columns = _table_columns("periodic_activities")
    if not columns:
        return
    if "calendar_start_year" not in columns:
        _add_column("periodic_activities", "calendar_start_year INTEGER")
    if "calendar_start_month" not in columns:
        _add_column("periodic_activities", "calendar_start_month INTEGER")
    if "calendar_interval_months" not in columns:
        _add_column("periodic_activities", "calendar_interval_months INTEGER")
    if "calendar_setup_required" not in columns:
        _add_column(
            "periodic_activities",
            "calendar_setup_required BOOLEAN NOT NULL DEFAULT 0",
        )
    from moduly.periodicke_cinnosti.sluzby.periodic_calendar import (
        apply_calendar_periodicity_migration,
    )

    apply_calendar_periodicity_migration()


def _ensure_periodic_calendar_occurrence_table() -> None:
    """Tabulka výjimek výskytů. Opakované volání nepřidává řádky."""
    from moduly.periodicke_cinnosti.modely.periodic_calendar_occurrence import (
        PeriodicCalendarOccurrence,
    )

    PeriodicCalendarOccurrence.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_periodic_occurrence_columns() -> None:
    columns = _table_columns("periodic_activity_occurrences")
    if not columns:
        return
    if "performed_by_kind" not in columns:
        _add_column("periodic_activity_occurrences", "performed_by_kind VARCHAR(20) DEFAULT ''")


def _ensure_yearly_plan_repeat_columns() -> None:
    columns = _table_columns("yearly_plan_items")
    if not columns:
        return
    if "repeat_every" not in columns:
        _add_column("yearly_plan_items", "repeat_every INTEGER DEFAULT 0 NOT NULL")
    if "repeat_unit" not in columns:
        _add_column("yearly_plan_items", "repeat_unit VARCHAR(20) DEFAULT 'none' NOT NULL")
    if "due_kind" not in columns:
        _add_column("yearly_plan_items", "due_kind VARCHAR(30) DEFAULT 'none' NOT NULL")
    if "due_day" not in columns:
        _add_column("yearly_plan_items", "due_day INTEGER")
    if "skip_reason" not in columns:
        _add_column("yearly_plan_items", "skip_reason TEXT DEFAULT '' NOT NULL")

    occurrence_columns = _table_columns("yearly_plan_occurrences")
    if not occurrence_columns:
        from moduly.rocni_plan.modely.yearly_plan_occurrence import YearlyPlanOccurrence

        YearlyPlanOccurrence.__table__.create(bind=_db_engine(), checkfirst=True)
    elif "skip_reason" not in occurrence_columns:
        _add_column(
            "yearly_plan_occurrences",
            "skip_reason TEXT DEFAULT '' NOT NULL",
        )


def _ensure_meeting_external_participants_column() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "external_participants_json" not in columns:
        _add_column("meetings", "external_participants_json TEXT DEFAULT '[]'")


def _ensure_meeting_remind_from_column() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "remind_from" not in columns:
        _add_column("meetings", "remind_from DATE")


def _ensure_meeting_organizer_source_columns() -> None:
    columns = _table_columns("meetings")
    if not columns:
        return
    if "organizer_source_type" not in columns:
        _add_column("meetings", "organizer_source_type VARCHAR(40)")
    if "organizer_source_id" not in columns:
        _add_column("meetings", "organizer_source_id INTEGER")


def _ensure_meeting_template_organizer_source_columns() -> None:
    columns = _table_columns("meeting_templates")
    if not columns:
        return
    if "organizer_source_type" not in columns:
        _add_column("meeting_templates", "organizer_source_type VARCHAR(40)")
    if "organizer_source_id" not in columns:
        _add_column("meeting_templates", "organizer_source_id INTEGER")


def _ensure_meeting_event_types_table() -> None:
    columns = _table_columns("meeting_event_types")
    if not columns:
        from moduly.schuzky.modely.meeting_event_type import MeetingEventType

        MeetingEventType.__table__.create(bind=_db_engine(), checkfirst=True)
    _seed_meeting_event_types()


DEFAULT_MEETING_EVENT_TYPES = (
    "Schůzka",
    "Školení",
    "Porada",
    "Jednání",
    "Meeting",
    "Konzultace",
    "Kontrolní pochůzka",
    "Telefonát",
    "Online schůzka",
    "Jiné",
)


def _seed_meeting_event_types() -> None:
    """Vloží výchozí typy pouze do prázdné tabulky."""
    if not _table_exists("meeting_event_types"):
        return
    with _db_engine().connect() as connection:
        existing_count = connection.execute(
            text("SELECT COUNT(*) FROM meeting_event_types"),
        ).scalar_one()
        if existing_count:
            return

        now = datetime.now()
        for index, name in enumerate(DEFAULT_MEETING_EVENT_TYPES, start=1):
            connection.execute(
                text(
                    """
                    INSERT INTO meeting_event_types
                        (name, active, sort_order, created_at, updated_at)
                    VALUES
                        (:name, 1, :sort_order, :created_at, :updated_at)
                    """,
                ),
                {
                    "name": name,
                    "sort_order": index,
                    "created_at": now,
                    "updated_at": now,
                },
            )
        connection.commit()


def _ensure_meeting_agenda_items_table() -> None:
    if not _table_exists("meeting_agenda_items"):
        from moduly.schuzky.modely.meeting_agenda_item import MeetingAgendaItem

        MeetingAgendaItem.__table__.create(bind=_db_engine(), checkfirst=True)

    columns = _table_columns("meeting_agenda_items")
    if not columns:
        return
    if "moje_sdeleni" not in columns:
        _add_column("meeting_agenda_items", "moje_sdeleni TEXT DEFAULT ''")
    if "prubeh_jednani" not in columns:
        _add_column("meeting_agenda_items", "prubeh_jednani TEXT DEFAULT ''")
    if "zaver" not in columns:
        _add_column("meeting_agenda_items", "zaver TEXT DEFAULT ''")
    if "status" not in columns:
        _add_column(
            "meeting_agenda_items",
            "status VARCHAR(30) DEFAULT 'Připraveno' NOT NULL",
        )


def _ensure_meeting_templates_table() -> None:
    if not _table_exists("meeting_templates"):
        from moduly.schuzky.modely.meeting_template import MeetingTemplate

        MeetingTemplate.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_thp_worker_title_columns() -> None:
    columns = _table_columns("thp_workers")
    if "title_before" not in columns:
        _add_column("thp_workers", "title_before VARCHAR(50) DEFAULT ''")
    if "title_after" not in columns:
        _add_column("thp_workers", "title_after VARCHAR(50) DEFAULT ''")
    if "performs_controls" not in columns:
        _add_column("thp_workers", "performs_controls BOOLEAN DEFAULT 0")


def _ensure_thp_worker_central_columns() -> None:
    """EMPLOYEE-CENTRAL-1: sloupce centrální evidence a vazba na role.

    Doplní chybějící sloupce a prázdnou tabulku rolí. U existujících řádků
    nastaví jen výchozí hodnoty nových sloupců. Původní sloupce, osobní čísla
    zadaná později a příznaky is_thp / may_examine při dalším spuštění nemění.
    Zaměstnance z test_employees nepřenáší.
    """
    columns = _table_columns("thp_workers")
    if not columns:
        return
    if "personal_number" not in columns:
        _add_column("thp_workers", "personal_number VARCHAR(50)")
    if "workplace_id" not in columns:
        _add_column(
            "thp_workers",
            "workplace_id INTEGER REFERENCES workplaces(id)",
        )
    if "is_thp" not in columns:
        _add_column("thp_workers", "is_thp BOOLEAN NOT NULL DEFAULT 1")
    if "may_examine" not in columns:
        _add_column("thp_workers", "may_examine BOOLEAN NOT NULL DEFAULT 0")
    if "updated_at" not in columns:
        _add_column("thp_workers", "updated_at DATETIME")

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE thp_workers "
                "SET updated_at = created_at "
                "WHERE updated_at IS NULL AND created_at IS NOT NULL"
            )
        )
        connection.execute(
            text(
                "UPDATE thp_workers SET updated_at = :now WHERE updated_at IS NULL"
            ),
            {"now": datetime.now()},
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_thp_workers_personal_number "
                "ON thp_workers (personal_number) "
                "WHERE personal_number IS NOT NULL AND personal_number <> ''"
            )
        )
        connection.commit()

    if not _table_columns("thp_worker_roles"):
        from moduly.nastaveni.modely.thp_worker_role import ThpWorkerRole

        ThpWorkerRole.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_thp_worker_employment_start() -> None:
    """Volitelné datum nástupu. U existujících zaměstnanců zůstává prázdné.

    Sloupec se jen doplní. Žádný řádek se nevyplňuje ani nepřepisuje
    a opakované spuštění už hotový sloupec nechá být.
    """
    columns = _table_columns("thp_workers")
    if not columns or "employment_start_date" in columns:
        return
    _add_column("thp_workers", "employment_start_date DATE")


def _ensure_thp_worker_birth_date() -> None:
    """Volitelné datum narození. U existujících zaměstnanců zůstává prázdné.

    Sloupec se jen doplní. Žádný řádek se nevyplňuje ani nepřepisuje
    a opakované spuštění už hotový sloupec nechá být.
    """
    columns = _table_columns("thp_workers")
    if not columns or "birth_date" in columns:
        return
    _add_column("thp_workers", "birth_date DATE")


def _ensure_thp_worker_pohlavi_a_cz_isco() -> None:
    """Volitelné pohlaví a CZ-ISCO. U existujících zaměstnanců zůstávají prázdné.

    Sloupce se jen doplní. Žádný řádek se nevyplňuje, neodvozuje ani nepřepisuje
    a opakované spuštění už hotové sloupce nechá být.
    """
    columns = _table_columns("thp_workers")
    if not columns:
        return
    if "pohlavi" not in columns:
        _add_column("thp_workers", "pohlavi VARCHAR(20)")
    if "cz_isco_kod" not in columns:
        _add_column("thp_workers", "cz_isco_kod VARCHAR(50)")
    if "cz_isco_nazev" not in columns:
        _add_column("thp_workers", "cz_isco_nazev VARCHAR(250)")


def _ensure_test_employee_central_links() -> None:
    """EMPLOYEE-CENTRAL-3: prázdná mapa propojení test_employees → thp_workers.

    Zakládá jen tabulku a jedinečné indexy. Žádné řádky nevkládá a existující
    propojení, zaměstnance ani zkoušky nemění. Opakované spuštění je bezpečné.
    """
    if not _table_exists("test_employee_central_links"):
        from moduly.nastaveni.modely.test_employee_central_link import (
            TestEmployeeCentralLink,
        )

        TestEmployeeCentralLink.__table__.create(bind=_db_engine(), checkfirst=True)

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_test_employee_central_links_employee "
                "ON test_employee_central_links (test_employee_id)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_test_employee_central_links_worker "
                "ON test_employee_central_links (thp_worker_id)"
            )
        )
        connection.commit()


def _ensure_ozo_contract_termination_columns() -> None:
    """Doplní ukončení smlouvy. Stávající řádky nemění."""
    columns = _table_columns("ozo_contracts")
    if not columns:
        return
    if "terminated_on" not in columns:
        _add_column("ozo_contracts", "terminated_on DATE")
    if "termination_reason" not in columns:
        _add_column("ozo_contracts", "termination_reason TEXT DEFAULT ''")


def _ensure_ozo_person_title_columns() -> None:
    columns = _table_columns("ozo_persons")
    if not columns:
        return
    if "title_before" not in columns:
        _add_column("ozo_persons", "title_before VARCHAR(50) DEFAULT ''")
    if "title_after" not in columns:
        _add_column("ozo_persons", "title_after VARCHAR(50) DEFAULT ''")


def _ensure_ozo_person_period_notify_columns() -> None:
    columns = _table_columns("ozo_person_periods")
    if not columns:
        return
    if "notify_before_value" not in columns:
        _add_column("ozo_person_periods", "notify_before_value INTEGER DEFAULT 0")
    if "notify_before_unit" not in columns:
        _add_column("ozo_person_periods", "notify_before_unit VARCHAR(20) DEFAULT 'days'")


def _migrate_ozo_person_periods() -> None:
    """Vytvoří první historické verze OZO a přesune přílohy ze singleton karty."""
    from moduly.smlouvy_ozo.sluzby.ozo_person_service import ozo_person_service

    person = ozo_person_service.repository.get()
    if person is None:
        return
    ozo_person_service.ensure_migrated(person)


def _ensure_employer_columns() -> None:
    columns = _table_columns("employers")
    if not columns:
        return
    if "abbreviation" not in columns:
        _add_column("employers", "abbreviation VARCHAR(32) DEFAULT ''")


def _ensure_task_columns() -> None:
    columns = _table_columns("tasks")
    additions = {
        "responsible_person_id": "responsible_person_id INTEGER",
        "workplace_id": "workplace_id INTEGER",
        "workplace_name": "workplace_name VARCHAR(150) DEFAULT ''",
        "completed_date": "completed_date DATE",
        "requires_verification": "requires_verification BOOLEAN DEFAULT 0",
        "check_due_date": "check_due_date DATE",
        "checked_date": "checked_date DATE",
        "checked_by_id": "checked_by_id INTEGER",
        "checked_by_name": "checked_by_name VARCHAR(150) DEFAULT ''",
        "canceled": "canceled BOOLEAN DEFAULT 0",
        "note": "note TEXT DEFAULT ''",
        "task_type": "task_type VARCHAR(50) DEFAULT 'corrective'",
        "source_check_code": "source_check_code VARCHAR(100) DEFAULT ''",
        "remind_from": "remind_from DATE",
        # Stejný typ jako Task.source_module. DEFAULT umožní doplnit NOT NULL
        # do tabulky, která sloupec ještě nemá; existující hodnota se nemění.
        "source_module": "source_module VARCHAR(50) NOT NULL DEFAULT 'manual'",
        "source_record_id": "source_record_id INTEGER",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("tasks", column_sql)
    if columns:
        from moduly.ukoly.modely.task import Task

        _ensure_mapped_columns(Task)


def _ensure_accident_columns() -> None:
    columns = _table_columns("accidents")
    if not columns:
        return
    additions = {
        "number": "number VARCHAR(30) DEFAULT ''",
        "year": "year INTEGER",
        "employee_first_name": "employee_first_name VARCHAR(100) DEFAULT ''",
        "employee_last_name": "employee_last_name VARCHAR(100) DEFAULT ''",
        "employee_personal_number": "employee_personal_number VARCHAR(50) DEFAULT ''",
        "injury_type": "injury_type VARCHAR(250) DEFAULT ''",
        "injured_body_part": "injured_body_part VARCHAR(250) DEFAULT ''",
        "description": "description TEXT DEFAULT ''",
        "measures_summary": "measures_summary TEXT DEFAULT ''",
        "datum_zapisu": "datum_zapisu DATE",
        "podatel_jmeno": "podatel_jmeno VARCHAR(150) DEFAULT ''",
        "podatel_email": "podatel_email VARCHAR(150) DEFAULT ''",
        "podatel_telefon": "podatel_telefon VARCHAR(80) DEFAULT ''",
        "podatel_pracovni_zarazeni": "podatel_pracovni_zarazeni VARCHAR(150) DEFAULT ''",
        "zamestnavatel_nazev": "zamestnavatel_nazev VARCHAR(250) DEFAULT ''",
        "zamestnavatel_ico": "zamestnavatel_ico VARCHAR(20) DEFAULT ''",
        "zamestnavatel_adresa": "zamestnavatel_adresa TEXT DEFAULT ''",
        "jmeno_prijmeni": "jmeno_prijmeni VARCHAR(200) DEFAULT ''",
        "pohlavi": "pohlavi VARCHAR(20) DEFAULT ''",
        "datum_narozeni": "datum_narozeni DATE",
        "osobni_cislo": "osobni_cislo VARCHAR(50) DEFAULT ''",
        "druh_urazu": "druh_urazu VARCHAR(80) DEFAULT ''",
        "druh_zraneni": "druh_zraneni TEXT DEFAULT ''",
        "zranena_cast_tela": "zranena_cast_tela TEXT DEFAULT ''",
        "popis_urazoveho_deje": "popis_urazoveho_deje TEXT DEFAULT ''",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("accidents", column_sql)
    _ensure_hospitalization_status_column()
    _ensure_accident_consequence_columns()
    from moduly.kniha_urazu.modely.accident import Accident

    _ensure_mapped_columns(Accident)
    from moduly.kniha_urazu.modely.accident_dpn_evidence import (
        AccidentDpnCareReturn,
        AccidentDpnCareShared,
        AccidentDpnSicknessSend,
    )

    AccidentDpnCareShared.__table__.create(bind=_db_engine(), checkfirst=True)
    AccidentDpnSicknessSend.__table__.create(bind=_db_engine(), checkfirst=True)
    _ensure_mapped_columns(AccidentDpnCareReturn)
    _ensure_mapped_columns(AccidentDpnSicknessSend)
    _ensure_accident_dpn_care_shared_guards()
    _ensure_accident_episode_guards()
    _ensure_accident_record_version_shape()
    _ensure_accident_record_reason_shape()
    _ensure_accident_record_change_identity_shape()
    _ensure_accident_record_obligation_shape()
    _ensure_accident_record_version_guards()


def _ensure_hospitalization_status_column() -> None:
    """Doplní stav hospitalizace. Existující úrazy dostanou Nezjištěno.

    Vyplněná DPN ani ostatní sloupce se nemění. Opakované spuštění
    přepisuje jen prázdnou hodnotu.
    """
    if not _table_exists("accidents"):
        return
    from moduly.kniha_urazu.modely.accident import STAV_HOSPITALIZACE_NEZJISTENO

    if "stav_hospitalizace" not in _table_columns("accidents"):
        _add_column(
            "accidents",
            "stav_hospitalizace VARCHAR(20) NOT NULL "
            f"DEFAULT '{STAV_HOSPITALIZACE_NEZJISTENO}'",
        )
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE accidents SET stav_hospitalizace = :default_status "
                "WHERE stav_hospitalizace IS NULL OR stav_hospitalizace = ''"
            ),
            {"default_status": STAV_HOSPITALIZACE_NEZJISTENO},
        )
        connection.commit()


def _ensure_accident_consequence_columns() -> None:
    """Doplní statistické následky. Existující úrazy dostanou Nezjištěno.

    Datum se nevyplňuje. Druh úrazu, DPN ani hospitalizace se nemění.
    Opakované spuštění přepisuje jen prázdný stav.
    """
    if not _table_exists("accidents"):
        return
    from moduly.kniha_urazu.modely.accident import STAV_NASLEDKU_NEZJISTENO, STAVY_NASLEDKU

    columns = _table_columns("accidents")
    for name in ("zsu_stav", "umrti_dusledek_stav"):
        if name not in columns:
            _add_column(
                "accidents",
                f"{name} VARCHAR(20) NOT NULL DEFAULT '{STAV_NASLEDKU_NEZJISTENO}'",
            )
    columns = _table_columns("accidents")
    for name in ("zsu_datum", "umrti_dusledek_datum"):
        if name not in columns:
            _add_column("accidents", f"{name} DATE")
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE accidents SET "
                "zsu_stav = :default_status "
                "WHERE zsu_stav IS NULL OR zsu_stav = ''"
            ),
            {"default_status": STAV_NASLEDKU_NEZJISTENO},
        )
        connection.execute(
            text(
                "UPDATE accidents SET "
                "umrti_dusledek_stav = :default_status "
                "WHERE umrti_dusledek_stav IS NULL OR umrti_dusledek_stav = ''"
            ),
            {"default_status": STAV_NASLEDKU_NEZJISTENO},
        )
        connection.execute(
            text(
                "UPDATE accidents SET umrti_dusledek_stav = 'Ano' "
                "WHERE instr(lower(druh_urazu), 'smrt') > 0 "
                "AND umrti_dusledek_stav IS NOT 'Ano'"
            )
        )
        connection.commit()
    _ensure_accident_consequence_guards(STAVY_NASLEDKU)


def _ensure_accident_consequence_guards(allowed_states: tuple[str, ...]) -> None:
    """Stav jen ze tří hodnot. Datum patří jen k Ano a nesmí předcházet úrazu."""
    if not _table_exists("accidents"):
        return
    allowed = ", ".join(f"'{value}'" for value in allowed_states)
    statements = []
    for column, label in (
        ("zsu_stav", "ztížení společenského uplatnění"),
        ("umrti_dusledek_stav", "úmrtí v důsledku pracovního úrazu"),
    ):
        date_column = "zsu_datum" if column == "zsu_stav" else "umrti_dusledek_datum"
        date_label = (
            "Datum prokázání"
            if column == "zsu_stav"
            else "Datum úmrtí"
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{column}_insert
            BEFORE INSERT ON accidents
            FOR EACH ROW
            WHEN NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})
            BEGIN
                SELECT RAISE(ABORT, 'Neplatný stav {label}.');
            END
            """
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{column}_update
            BEFORE UPDATE ON accidents
            FOR EACH ROW
            WHEN NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})
            BEGIN
                SELECT RAISE(ABORT, 'Neplatný stav {label}.');
            END
            """
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{date_column}_bez_ano_insert
            BEFORE INSERT ON accidents
            FOR EACH ROW
            WHEN NEW.{column} <> 'Ano' AND NEW.{date_column} IS NOT NULL
            BEGIN
                SELECT RAISE(ABORT, '{date_label} lze uložit jen při stavu Ano.');
            END
            """
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{date_column}_bez_ano_update
            BEFORE UPDATE ON accidents
            FOR EACH ROW
            WHEN NEW.{column} <> 'Ano' AND NEW.{date_column} IS NOT NULL
            BEGIN
                SELECT RAISE(ABORT, '{date_label} lze uložit jen při stavu Ano.');
            END
            """
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{date_column}_pred_urazem_insert
            BEFORE INSERT ON accidents
            FOR EACH ROW
            WHEN NEW.{date_column} IS NOT NULL
              AND NEW.accident_date IS NOT NULL
              AND NEW.{date_column} < NEW.accident_date
            BEGIN
                SELECT RAISE(ABORT, '{date_label} nesmí předcházet vzniku úrazu.');
            END
            """
        )
        statements.append(
            f"""
            CREATE TRIGGER IF NOT EXISTS accidents_{date_column}_pred_urazem_update
            BEFORE UPDATE ON accidents
            FOR EACH ROW
            WHEN NEW.{date_column} IS NOT NULL
              AND NEW.accident_date IS NOT NULL
              AND NEW.{date_column} < NEW.accident_date
            BEGIN
                SELECT RAISE(ABORT, '{date_label} nesmí předcházet vzniku úrazu.');
            END
            """
        )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_nemoci_souvisejici_s_praci() -> None:
    """Doplní anonymní evidenci nemocí. Datum se nevyplňuje a stav Ano se neodvozuje.

    Chybějící stav dostane jen Nezjištěno. Opakované spuštění uložené
    hodnoty nemění a na Knihu úrazů nesahá.
    """
    from moduly.statistiky.jadro.nemoci import STAV_NEZJISTENO, STAVY_NASLEDKU
    from moduly.statistiky.modely.nemoc_souvisejici import (
        NemocDpnObdobi,
        NemocSouvisejiciSPraci,
    )

    if not _table_exists(NemocSouvisejiciSPraci.__tablename__):
        return
    columns = _table_columns(NemocSouvisejiciSPraci.__tablename__)
    for name in ("zsu_stav", "umrti_stav", "dpn_stav"):
        if name not in columns:
            _add_column(
                NemocSouvisejiciSPraci.__tablename__,
                f"{name} VARCHAR(20) NOT NULL DEFAULT '{STAV_NEZJISTENO}'",
            )
    columns = _table_columns(NemocSouvisejiciSPraci.__tablename__)
    for name in ("zsu_datum", "umrti_datum"):
        if name not in columns:
            _add_column(NemocSouvisejiciSPraci.__tablename__, f"{name} DATE")
    if "datum_uznani" not in columns:
        _add_column(
            NemocSouvisejiciSPraci.__tablename__,
            "datum_uznani DATE",
        )
    _ensure_mapped_columns(NemocSouvisejiciSPraci)
    if _table_exists(NemocDpnObdobi.__tablename__):
        _ensure_mapped_columns(NemocDpnObdobi)
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE nemoci_souvisejici_s_praci SET "
                "zsu_stav = :default_status "
                "WHERE zsu_stav IS NULL OR zsu_stav = ''"
            ),
            {"default_status": STAV_NEZJISTENO},
        )
        connection.execute(
            text(
                "UPDATE nemoci_souvisejici_s_praci SET "
                "umrti_stav = :default_status "
                "WHERE umrti_stav IS NULL OR umrti_stav = ''"
            ),
            {"default_status": STAV_NEZJISTENO},
        )
        connection.execute(
            text(
                "UPDATE nemoci_souvisejici_s_praci SET "
                "dpn_stav = :default_status "
                "WHERE dpn_stav IS NULL OR dpn_stav = ''"
            ),
            {"default_status": STAV_NEZJISTENO},
        )
        connection.commit()
    _ensure_nemoci_guards(STAVY_NASLEDKU)


def _ensure_nemoci_guards(allowed_states: tuple[str, ...]) -> None:
    """Stav jen ze tří hodnot. Datum patří jen k Ano. Období míří na existující případ."""
    if not _table_exists("nemoci_souvisejici_s_praci"):
        return
    allowed = ", ".join(f"'{value}'" for value in allowed_states)
    statements = [
        f"""
        CREATE TRIGGER IF NOT EXISTS nemoci_souvisejici_s_praci_delete_dpn
        BEFORE DELETE ON nemoci_souvisejici_s_praci
        FOR EACH ROW
        BEGIN
            DELETE FROM nemoc_dpn_obdobi WHERE nemoc_id = OLD.id;
        END
        """
    ]
    for column, label, date_column, date_label in (
        (
            "zsu_stav",
            "ztížení společenského uplatnění",
            "zsu_datum",
            "Datum prokázání",
        ),
        (
            "umrti_stav",
            "úmrtí v důsledku nemoci",
            "umrti_datum",
            "Datum úmrtí",
        ),
    ):
        statements.append(
            _episode_guard_trigger(
                f"nemoci_{column}_insert",
                "INSERT",
                "nemoci_souvisejici_s_praci",
                f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})",
                f"Neplatný stav {label}.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                f"nemoci_{column}_update",
                "UPDATE",
                "nemoci_souvisejici_s_praci",
                f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})",
                f"Neplatný stav {label}.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                f"nemoci_{date_column}_bez_ano_insert",
                "INSERT",
                "nemoci_souvisejici_s_praci",
                f"NEW.{column} <> 'Ano' AND NEW.{date_column} IS NOT NULL",
                f"{date_label} lze uložit jen při stavu Ano.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                f"nemoci_{date_column}_bez_ano_update",
                "UPDATE",
                "nemoci_souvisejici_s_praci",
                f"NEW.{column} <> 'Ano' AND NEW.{date_column} IS NOT NULL",
                f"{date_label} lze uložit jen při stavu Ano.",
            )
        )
    statements.append(
        _episode_guard_trigger(
            "nemoci_dpn_stav_insert",
            "INSERT",
            "nemoci_souvisejici_s_praci",
            f"NEW.dpn_stav IS NULL OR NEW.dpn_stav NOT IN ({allowed})",
            "Neplatný stav pracovní neschopnosti.",
        )
    )
    statements.append(
        _episode_guard_trigger(
            "nemoci_dpn_stav_update",
            "UPDATE",
            "nemoci_souvisejici_s_praci",
            f"NEW.dpn_stav IS NULL OR NEW.dpn_stav NOT IN ({allowed})",
            "Neplatný stav pracovní neschopnosti.",
        )
    )
    if _table_exists("nemoc_dpn_obdobi"):
        statements.extend(
            [
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_nemoc_insert",
                    "INSERT",
                    "nemoc_dpn_obdobi",
                    "NOT EXISTS (SELECT 1 FROM nemoci_souvisejici_s_praci "
                    "WHERE id = NEW.nemoc_id)",
                    "Období DPN nelze přiřadit k neexistující nemoci.",
                ),
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_nemoc_update",
                    "UPDATE",
                    "nemoc_dpn_obdobi",
                    "NOT EXISTS (SELECT 1 FROM nemoci_souvisejici_s_praci "
                    "WHERE id = NEW.nemoc_id)",
                    "Období DPN nelze přiřadit k neexistující nemoci.",
                ),
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_zahajeni_insert",
                    "INSERT",
                    "nemoc_dpn_obdobi",
                    "NEW.zahajeni IS NULL",
                    "Období DPN musí mít datum zahájení.",
                ),
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_zahajeni_update",
                    "UPDATE",
                    "nemoc_dpn_obdobi",
                    "NEW.zahajeni IS NULL",
                    "Období DPN musí mít datum zahájení.",
                ),
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_ukonceni_insert",
                    "INSERT",
                    "nemoc_dpn_obdobi",
                    "NEW.ukonceni IS NOT NULL AND NEW.zahajeni IS NOT NULL "
                    "AND NEW.ukonceni < NEW.zahajeni",
                    "Ukončení DPN nesmí předcházet jeho zahájení.",
                ),
                _episode_guard_trigger(
                    "nemoc_dpn_obdobi_ukonceni_update",
                    "UPDATE",
                    "nemoc_dpn_obdobi",
                    "NEW.ukonceni IS NOT NULL AND NEW.zahajeni IS NOT NULL "
                    "AND NEW.ukonceni < NEW.zahajeni",
                    "Ukončení DPN nesmí předcházet jeho zahájení.",
                ),
            ]
        )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        if _table_exists("nemoc_dpn_obdobi"):
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_nemoc_dpn_obdobi_poradi "
                    "ON nemoc_dpn_obdobi(nemoc_id, poradi)"
                )
            )
        connection.commit()


def _doplnit_historicke_dpn_delsi_nez_3() -> None:
    """Doplní prázdný údaj na Nezjištěno. Z DPN Ano ho neodvozuje."""
    from moduly.statistiky.jadro.nemoci import STAV_NEZJISTENO

    if "dpn_delsi_nez_3" not in _table_columns("historicke_pracovni_urazy"):
        return
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE historicke_pracovni_urazy "
                "SET dpn_delsi_nez_3 = :stav "
                "WHERE dpn_delsi_nez_3 IS NULL OR trim(dpn_delsi_nez_3) = ''"
            ),
            {"stav": STAV_NEZJISTENO},
        )
        connection.commit()


def _ensure_historicka_evidence() -> None:
    """Doplní historickou evidenci. Datum ani nulu nedoplňuje a číselníky nepřevádí."""
    from moduly.statistiky.jadro.nemoci import STAVY_NASLEDKU
    from moduly.statistiky.modely.historicka_evidence import (
        HistorickaHospitalizace,
        HistorickaImportniDavka,
        HistorickeDpnObdobi,
        HistorickyPracovniUraz,
        HistorickaUplnostEvidence,
        HistorickySouhrnnyUdaj,
        HistorickyStatistickyVstup,
    )

    models = (
        HistorickaImportniDavka,
        HistorickyPracovniUraz,
        HistorickeDpnObdobi,
        HistorickaHospitalizace,
        HistorickySouhrnnyUdaj,
        HistorickyStatistickyVstup,
        HistorickaUplnostEvidence,
    )
    if not any(_table_exists(model.__tablename__) for model in models):
        return
    if any(_table_exists(model.__tablename__) for model in models[:-1]) and not _table_exists(
        HistorickaUplnostEvidence.__tablename__
    ):
        HistorickaUplnostEvidence.__table__.create(bind=_db_engine(), checkfirst=True)
    for model in models:
        if _table_exists(model.__tablename__):
            _ensure_mapped_columns(model)
    if _table_exists(HistorickyPracovniUraz.__tablename__):
        _doplnit_historicke_dpn_delsi_nez_3()
    allowed = ", ".join(f"'{value}'" for value in STAVY_NASLEDKU)
    statements: list[str] = []
    if _table_exists(HistorickaImportniDavka.__tablename__):
        statements.append(
            """
            CREATE TRIGGER IF NOT EXISTS historicke_importni_davky_delete
            BEFORE DELETE ON historicke_importni_davky
            FOR EACH ROW
            BEGIN
                DELETE FROM historicke_uraz_dpn_obdobi
                WHERE uraz_id IN (
                    SELECT id FROM historicke_pracovni_urazy WHERE davka_id = OLD.id
                );
                DELETE FROM historicke_uraz_hospitalizace
                WHERE uraz_id IN (
                    SELECT id FROM historicke_pracovni_urazy WHERE davka_id = OLD.id
                );
                DELETE FROM historicke_pracovni_urazy WHERE davka_id = OLD.id;
                DELETE FROM historicke_souhrnne_udaje WHERE davka_id = OLD.id;
                DELETE FROM historicke_statisticke_vstupy WHERE davka_id = OLD.id;
            END
            """
        )
        statements.append(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_historicke_davky_otisk
            ON historicke_importni_davky(otisk)
            WHERE otisk IS NOT NULL
            """
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_davky_oznaceni_insert",
                "INSERT",
                "historicke_importni_davky",
                "NEW.oznaceni IS NULL OR length(trim(NEW.oznaceni)) = 0",
                "Označení importní dávky musí být neprázdný text.",
            )
        )
    if _table_exists(HistorickyPracovniUraz.__tablename__):
        statements.append(
            """
            CREATE TRIGGER IF NOT EXISTS historicke_pracovni_urazy_delete
            BEFORE DELETE ON historicke_pracovni_urazy
            FOR EACH ROW
            BEGIN
                DELETE FROM historicke_uraz_dpn_obdobi WHERE uraz_id = OLD.id;
                DELETE FROM historicke_uraz_hospitalizace WHERE uraz_id = OLD.id;
            END
            """
        )
        for column in (
            "dpn_stav",
            "dpn_delsi_nez_3",
            "stav_hospitalizace",
            "zsu_stav",
            "umrti_stav",
        ):
            statements.append(
                _episode_guard_trigger(
                    f"historicke_urazy_{column}_insert",
                    "INSERT",
                    "historicke_pracovni_urazy",
                    f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})",
                    "Stav musí být Nezjištěno, Ne, nebo Ano.",
                )
            )
            statements.append(
                _episode_guard_trigger(
                    f"historicke_urazy_{column}_update",
                    "UPDATE",
                    "historicke_pracovni_urazy",
                    f"NEW.{column} IS NULL OR NEW.{column} NOT IN ({allowed})",
                    "Stav musí být Nezjištěno, Ne, nebo Ano.",
                )
            )
        statements.append(
            _episode_guard_trigger(
                "historicke_urazy_rok_insert",
                "INSERT",
                "historicke_pracovni_urazy",
                "NEW.rok_vzniku IS NULL OR NEW.rok_vzniku < 1 OR NEW.rok_vzniku > 9999",
                "Rok vzniku úrazu je povinný a musí být v rozsahu 1 až 9999.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_urazy_datum_rok_insert",
                "INSERT",
                "historicke_pracovni_urazy",
                "NEW.datum_vzniku IS NOT NULL AND CAST(strftime('%Y', NEW.datum_vzniku) AS INTEGER) != NEW.rok_vzniku",
                "Datum vzniku úrazu musí patřit do uvedeného roku.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_urazy_zsu_datum_insert",
                "INSERT",
                "historicke_pracovni_urazy",
                "NEW.zsu_datum IS NOT NULL AND NEW.zsu_stav != 'Ano'",
                "Datum následku lze uložit jen při stavu Ano.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_urazy_umrti_datum_insert",
                "INSERT",
                "historicke_pracovni_urazy",
                "NEW.umrti_datum IS NOT NULL AND NEW.umrti_stav != 'Ano'",
                "Datum následku lze uložit jen při stavu Ano.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_urazy_davka_insert",
                "INSERT",
                "historicke_pracovni_urazy",
                "NEW.davka_id IS NULL OR NOT EXISTS ("
                "SELECT 1 FROM historicke_importni_davky WHERE id = NEW.davka_id)",
                "Importní dávka nebyla nalezena.",
            )
        )
    if _table_exists(HistorickySouhrnnyUdaj.__tablename__):
        statements.append(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_historicke_souhrny_obdobi
            ON historicke_souhrnne_udaje(rok, IFNULL(mesic, 0))
            """
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_souhrny_davka_insert",
                "INSERT",
                "historicke_souhrnne_udaje",
                "NEW.davka_id IS NULL OR NOT EXISTS ("
                "SELECT 1 FROM historicke_importni_davky WHERE id = NEW.davka_id)",
                "Importní dávka nebyla nalezena.",
            )
        )
    if _table_exists(HistorickyStatistickyVstup.__tablename__):
        statements.append(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_historicke_vstupy_obdobi
            ON historicke_statisticke_vstupy(rok, IFNULL(mesic, 0))
            """
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_vstupy_udaj_insert",
                "INSERT",
                "historicke_statisticke_vstupy",
                "NEW.prumerny_pocet_zamestnancu IS NULL AND NEW.odpracovane_hodiny IS NULL",
                "Historický statistický vstup musí obsahovat aspoň jeden údaj.",
            )
        )
        statements.append(
            _episode_guard_trigger(
                "historicke_vstupy_davka_insert",
                "INSERT",
                "historicke_statisticke_vstupy",
                "NEW.davka_id IS NULL OR NOT EXISTS ("
                "SELECT 1 FROM historicke_importni_davky WHERE id = NEW.davka_id)",
                "Importní dávka nebyla nalezena.",
            )
        )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_statisticke_zazemi() -> None:
    """Doplní evidenci statistik a vestavěný profil. Uživatelské údaje nemění."""
    from moduly.statistiky.jadro.dny_dpn import (
        ROZSAH_POUZE_PROBIHAJICI_DPN,
        ROZSAH_POUZE_UKONCENE_DPN,
        ROZSAH_VSECHNY_DPN,
    )
    from moduly.statistiky.jadro.hospitalizace import (
        METODA_DNU_HOSPITALIZACE_A,
        METODA_DNU_HOSPITALIZACE_B,
    )
    from moduly.statistiky.jadro.profil import METODA_DNU_DPN_A, METODA_DNU_DPN_B
    from moduly.statistiky.modely.statisticke_zazemi import (
        UlozenaHraniceEvidence,
        UlozenaKategorieDelkyZamestnani,
        UlozenaVekovaKategorie,
        UlozenyMesicniVstup,
        UlozenyRocniCil,
        UlozenyStatistickyProfil,
    )

    models = (
        UlozenyMesicniVstup,
        UlozenyStatistickyProfil,
        UlozenyRocniCil,
        UlozenaVekovaKategorie,
        UlozenaKategorieDelkyZamestnani,
        UlozenaHraniceEvidence,
    )
    if not any(_table_exists(model.__tablename__) for model in models):
        return
    for model in models:
        if _table_exists(model.__tablename__):
            _ensure_mapped_columns(model)
    statements: list[str] = []
    if _table_exists(UlozenyMesicniVstup.__tablename__):
        table = UlozenyMesicniVstup.__tablename__
        statements.extend(
            (
                _episode_guard_trigger(
                    f"{table}_udaj_insert",
                    "INSERT",
                    table,
                    "NEW.prumerny_pocet_zamestnancu IS NULL AND NEW.odpracovane_hodiny IS NULL",
                    "Měsíční vstup musí obsahovat aspoň jeden údaj.",
                ),
                _episode_guard_trigger(
                    f"{table}_udaj_update",
                    "UPDATE",
                    table,
                    "NEW.prumerny_pocet_zamestnancu IS NULL AND NEW.odpracovane_hodiny IS NULL",
                    "Měsíční vstup musí obsahovat aspoň jeden údaj.",
                ),
                _episode_guard_trigger(
                    f"{table}_hodiny_insert",
                    "INSERT",
                    table,
                    "NEW.odpracovane_hodiny IS NOT NULL AND NEW.odpracovane_hodiny < 0",
                    "Počet odpracovaných hodin nesmí být záporný.",
                ),
                _episode_guard_trigger(
                    f"{table}_hodiny_update",
                    "UPDATE",
                    table,
                    "NEW.odpracovane_hodiny IS NOT NULL AND NEW.odpracovane_hodiny < 0",
                    "Počet odpracovaných hodin nesmí být záporný.",
                ),
                _episode_guard_trigger(
                    f"{table}_mesic_insert",
                    "INSERT",
                    table,
                    "NEW.mesic < 1 OR NEW.mesic > 12",
                    "Měsíc musí být v rozsahu 1 až 12.",
                ),
                _episode_guard_trigger(
                    f"{table}_mesic_update",
                    "UPDATE",
                    table,
                    "NEW.mesic < 1 OR NEW.mesic > 12",
                    "Měsíc musí být v rozsahu 1 až 12.",
                ),
                _episode_guard_trigger(
                    f"{table}_rok_insert",
                    "INSERT",
                    table,
                    "NEW.rok < 1 OR NEW.rok > 9999",
                    "Rok musí být v rozsahu 1 až 9999.",
                ),
                _episode_guard_trigger(
                    f"{table}_rok_update",
                    "UPDATE",
                    table,
                    "NEW.rok < 1 OR NEW.rok > 9999",
                    "Rok musí být v rozsahu 1 až 9999.",
                ),
            )
        )
    if _table_exists(UlozenyStatistickyProfil.__tablename__):
        table = UlozenyStatistickyProfil.__tablename__
        statements.extend(
            (
                _episode_guard_trigger(
                    f"{table}_nemenny_update",
                    "UPDATE",
                    table,
                    "OLD.nemenny = 1",
                    "Vestavěný profil Standardní statistika nelze měnit.",
                ),
                _episode_guard_trigger(
                    f"{table}_nemenny_delete",
                    "DELETE",
                    table,
                    "OLD.nemenny = 1",
                    "Vestavěný profil Standardní statistika nelze měnit.",
                ),
                _episode_guard_trigger(
                    f"{table}_delka_insert",
                    "INSERT",
                    table,
                    "(NEW.maximalni_delka_neomezena = 1 AND NEW.maximalni_delka_dpn IS NOT NULL) "
                    "OR (NEW.maximalni_delka_neomezena = 0 AND "
                    "(NEW.maximalni_delka_dpn IS NULL OR NEW.maximalni_delka_dpn < 1))",
                    "Maximální délka DPN je buď kladné číslo, nebo neomezená.",
                ),
                _episode_guard_trigger(
                    f"{table}_delka_update",
                    "UPDATE",
                    table,
                    "(NEW.maximalni_delka_neomezena = 1 AND NEW.maximalni_delka_dpn IS NOT NULL) "
                    "OR (NEW.maximalni_delka_neomezena = 0 AND "
                    "(NEW.maximalni_delka_dpn IS NULL OR NEW.maximalni_delka_dpn < 1))",
                    "Maximální délka DPN je buď kladné číslo, nebo neomezená.",
                ),
                _episode_guard_trigger(
                    f"{table}_metoda_dpn_insert",
                    "INSERT",
                    table,
                    f"NEW.metoda_dnu_dpn NOT IN ('{METODA_DNU_DPN_A}', '{METODA_DNU_DPN_B}')",
                    "Metoda výpočtu dnů DPN má neznámou hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_metoda_dpn_update",
                    "UPDATE",
                    table,
                    f"NEW.metoda_dnu_dpn NOT IN ('{METODA_DNU_DPN_A}', '{METODA_DNU_DPN_B}')",
                    "Metoda výpočtu dnů DPN má neznámou hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_metoda_hospitalizace_insert",
                    "INSERT",
                    table,
                    "NEW.metoda_dnu_hospitalizace NOT IN "
                    f"('{METODA_DNU_HOSPITALIZACE_A}', '{METODA_DNU_HOSPITALIZACE_B}')",
                    "Metoda výpočtu dnů hospitalizace má neznámou hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_metoda_hospitalizace_update",
                    "UPDATE",
                    table,
                    "NEW.metoda_dnu_hospitalizace NOT IN "
                    f"('{METODA_DNU_HOSPITALIZACE_A}', '{METODA_DNU_HOSPITALIZACE_B}')",
                    "Metoda výpočtu dnů hospitalizace má neznámou hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_rozsah_insert",
                    "INSERT",
                    table,
                    "NEW.rozsah_dpn NOT IN "
                    f"('{ROZSAH_VSECHNY_DPN}', '{ROZSAH_POUZE_UKONCENE_DPN}', "
                    f"'{ROZSAH_POUZE_PROBIHAJICI_DPN}')",
                    "Rozsah započítávaných DPN má neznámou hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_rozsah_update",
                    "UPDATE",
                    table,
                    "NEW.rozsah_dpn NOT IN "
                    f"('{ROZSAH_VSECHNY_DPN}', '{ROZSAH_POUZE_UKONCENE_DPN}', "
                    f"'{ROZSAH_POUZE_PROBIHAJICI_DPN}')",
                    "Rozsah započítávaných DPN má neznámou hodnotu.",
                ),
            )
        )
    if _table_exists(UlozenyRocniCil.__tablename__):
        table = UlozenyRocniCil.__tablename__
        prazdny_cil = (
            "NEW.cetnost_vsech IS NULL AND NEW.cetnost_s_dpn IS NULL AND "
            "NEW.cetnost_dpn_delsi_nez_3 IS NULL AND NEW.ltifr IS NULL AND NEW.ltisr IS NULL AND "
            "NEW.pocet_celkem IS NULL AND NEW.pocet_bez_dpn IS NULL AND NEW.pocet_s_dpn IS NULL AND "
            "NEW.pocet_dpn_delsi_nez_3 IS NULL AND NEW.pocet_zavaznych IS NULL AND "
            "NEW.pocet_smrtelnych IS NULL AND NEW.prumerna_delka_ukoncene_dpn IS NULL"
        )
        statements.extend(
            (
                _episode_guard_trigger(
                    f"{table}_udaj_insert",
                    "INSERT",
                    table,
                    prazdny_cil,
                    "Roční cíl musí obsahovat aspoň jednu hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_udaj_update",
                    "UPDATE",
                    table,
                    prazdny_cil,
                    "Roční cíl musí obsahovat aspoň jednu hodnotu.",
                ),
                _episode_guard_trigger(
                    f"{table}_rok_insert",
                    "INSERT",
                    table,
                    "NEW.rok < 1 OR NEW.rok > 9999",
                    "Rok musí být v rozsahu 1 až 9999.",
                ),
                _episode_guard_trigger(
                    f"{table}_rok_update",
                    "UPDATE",
                    table,
                    "NEW.rok < 1 OR NEW.rok > 9999",
                    "Rok musí být v rozsahu 1 až 9999.",
                ),
            )
        )
    for model, mesice in (
        (UlozenaVekovaKategorie, False),
        (UlozenaKategorieDelkyZamestnani, True),
    ):
        if not _table_exists(model.__tablename__):
            continue
        statements.extend(_statisticke_kategorie_triggers(model.__tablename__, mesice=mesice))
    if _table_exists(UlozenaHraniceEvidence.__tablename__):
        table = UlozenaHraniceEvidence.__tablename__
        statements.extend(
            (
                _episode_guard_trigger(
                    f"{table}_id_insert",
                    "INSERT",
                    table,
                    "NEW.id != 1",
                    "Nastavení statistik má jediný záznam.",
                ),
                _episode_guard_trigger(
                    f"{table}_id_update",
                    "UPDATE",
                    table,
                    "NEW.id != 1",
                    "Nastavení statistik má jediný záznam.",
                ),
            )
        )
    with _db_engine().connect() as connection:
        if _table_exists(UlozenyRocniCil.__tablename__):
            _sjednotit_rocni_cile(connection)
        for name in (
            "statisticke_rocni_cile_udaj_insert",
            "statisticke_rocni_cile_udaj_update",
            "statisticke_kategorie_delky_zamestnani_prekryv_insert",
            "statisticke_kategorie_delky_zamestnani_prekryv_update",
            "statisticke_kategorie_delky_zamestnani_rozsah_insert",
            "statisticke_kategorie_delky_zamestnani_rozsah_update",
        ):
            connection.execute(text(f"DROP TRIGGER IF EXISTS {name}"))
        for statement in statements:
            connection.execute(text(statement))
        if _table_exists(UlozenyStatistickyProfil.__tablename__):
            _doplnit_standardni_profil(connection)
        connection.commit()


def _statisticke_kategorie_triggers(table: str, *, mesice: bool) -> tuple[str, ...]:
    if mesice:
        srovnani = ">="
        rozsah = (
            "NEW.horni_hranice IS NOT NULL AND NEW.dolni_hranice IS NOT NULL "
            "AND NEW.horni_hranice <= NEW.dolni_hranice"
        )
        zprava_rozsahu = "Horní hranice v měsících musí být vyšší než dolní."
    else:
        srovnani = ">"
        rozsah = (
            "NEW.horni_hranice IS NOT NULL AND NEW.dolni_hranice IS NOT NULL "
            "AND NEW.horni_hranice < NEW.dolni_hranice"
        )
        zprava_rozsahu = "Dolní hranice kategorie nesmí být vyšší než horní."
    prekryv = (
        "EXISTS ("
        f"SELECT 1 FROM {table} AS jina "
        "WHERE jina.id != IFNULL(NEW.id, -1) AND NOT ("
        f"(NEW.horni_hranice IS NOT NULL AND jina.dolni_hranice {srovnani} NEW.horni_hranice) "
        f"OR (jina.horni_hranice IS NOT NULL AND NEW.dolni_hranice {srovnani} jina.horni_hranice)"
        "))"
    )
    zaporna = (
        "NEW.dolni_hranice < 0 OR "
        "(NEW.horni_hranice IS NOT NULL AND NEW.horni_hranice < 0)"
    )
    prazdna = "NEW.dolni_hranice IS NULL OR NEW.nazev IS NULL OR trim(NEW.nazev) = ''"
    return (
        _episode_guard_trigger(
            f"{table}_prekryv_insert",
            "INSERT",
            table,
            prekryv,
            "Kategorie se nesmí překrývat.",
        ),
        _episode_guard_trigger(
            f"{table}_prekryv_update",
            "UPDATE",
            table,
            prekryv,
            "Kategorie se nesmí překrývat.",
        ),
        _episode_guard_trigger(
            f"{table}_zaporna_insert",
            "INSERT",
            table,
            zaporna,
            "Hranice kategorie nesmí být záporná.",
        ),
        _episode_guard_trigger(
            f"{table}_zaporna_update",
            "UPDATE",
            table,
            zaporna,
            "Hranice kategorie nesmí být záporná.",
        ),
        _episode_guard_trigger(
            f"{table}_rozsah_insert",
            "INSERT",
            table,
            rozsah,
            zprava_rozsahu,
        ),
        _episode_guard_trigger(
            f"{table}_rozsah_update",
            "UPDATE",
            table,
            rozsah,
            zprava_rozsahu,
        ),
        _episode_guard_trigger(
            f"{table}_nazev_insert",
            "INSERT",
            table,
            prazdna,
            "Kategorie musí mít název a dolní hranici.",
        ),
        _episode_guard_trigger(
            f"{table}_nazev_update",
            "UPDATE",
            table,
            prazdna,
            "Kategorie musí mít název a dolní hranici.",
        ),
    )


_SLOUPCE_ROCNICH_CILU = (
    "rok",
    "cetnost_vsech",
    "cetnost_s_dpn",
    "cetnost_dpn_delsi_nez_3",
    "ltifr",
    "ltisr",
    "pocet_celkem",
    "pocet_bez_dpn",
    "pocet_s_dpn",
    "pocet_dpn_delsi_nez_3",
    "pocet_zavaznych",
    "pocet_smrtelnych",
    "prumerna_delka_ukoncene_dpn",
)


def _sjednotit_rocni_cile(connection) -> None:
    """Doplní nové volitelné cíle. Už uloženou hodnotu nemění a nulu nedoplňuje."""
    definition = connection.execute(
        text(
            "SELECT sql FROM sqlite_master WHERE type = 'table' "
            "AND name = 'statisticke_rocni_cile'"
        )
    ).fetchone()
    if definition is None or not definition[0]:
        return
    sql = definition[0]
    if (
        "pocet_celkem IS NOT NULL" in sql
        and "prumerna_delka_ukoncene_dpn IS NOT NULL" in sql
    ):
        return
    existing = {
        str(row[1])
        for row in connection.execute(text("PRAGMA table_info(statisticke_rocni_cile)"))
    }
    connection.execute(
        text("ALTER TABLE statisticke_rocni_cile RENAME TO statisticke_rocni_cile_pred_doplnenim")
    )
    connection.execute(
        text(
            """
            CREATE TABLE statisticke_rocni_cile (
                rok INTEGER NOT NULL PRIMARY KEY,
                cetnost_vsech VARCHAR(64),
                cetnost_s_dpn VARCHAR(64),
                cetnost_dpn_delsi_nez_3 VARCHAR(64),
                ltifr VARCHAR(64),
                ltisr VARCHAR(64),
                pocet_celkem INTEGER,
                pocet_bez_dpn INTEGER,
                pocet_s_dpn INTEGER,
                pocet_dpn_delsi_nez_3 INTEGER,
                pocet_zavaznych INTEGER,
                pocet_smrtelnych INTEGER,
                prumerna_delka_ukoncene_dpn VARCHAR(64),
                CONSTRAINT ck_statisticke_rocni_cile_rok CHECK (rok >= 1 AND rok <= 9999),
                CONSTRAINT ck_statisticke_rocni_cile_udaj CHECK (
                    cetnost_vsech IS NOT NULL OR cetnost_s_dpn IS NOT NULL OR
                    cetnost_dpn_delsi_nez_3 IS NOT NULL OR ltifr IS NOT NULL OR
                    ltisr IS NOT NULL OR pocet_celkem IS NOT NULL OR
                    pocet_bez_dpn IS NOT NULL OR pocet_s_dpn IS NOT NULL OR
                    pocet_dpn_delsi_nez_3 IS NOT NULL OR pocet_zavaznych IS NOT NULL OR
                    pocet_smrtelnych IS NOT NULL OR prumerna_delka_ukoncene_dpn IS NOT NULL
                )
            )
            """
        )
    )
    sloupce = [name for name in _SLOUPCE_ROCNICH_CILU if name in existing]
    seznam = ", ".join(sloupce)
    connection.execute(
        text(
            f"INSERT INTO statisticke_rocni_cile ({seznam}) "
            f"SELECT {seznam} FROM statisticke_rocni_cile_pred_doplnenim"
        )
    )
    connection.execute(text("DROP TABLE statisticke_rocni_cile_pred_doplnenim"))


def _doplnit_standardni_profil(connection) -> None:
    """Vloží vestavěný profil, jen když v evidenci ještě není. Existující řádek nemění."""
    from moduly.statistiky.jadro.profil import NEOMEZENA_DELKA_DPN, STANDARDNI_STATISTIKA

    profil = STANDARDNI_STATISTIKA
    exists = connection.execute(
        text("SELECT 1 FROM statisticke_profily WHERE identifikator = :identifikator"),
        {"identifikator": profil.identifikator},
    ).fetchone()
    if exists is not None:
        return
    neomezena = profil.maximalni_delka_dpn is NEOMEZENA_DELKA_DPN
    connection.execute(
        text(
            """
            INSERT INTO statisticke_profily (
                identifikator, nazev, popis,
                koeficient_cetnosti, koeficient_ltifr, koeficient_ltisr,
                minimalni_delka_dpn_ltifr, zahrnout_smrtelne_do_ltifr,
                minimalni_delka_dpn_soucet, zahrnout_den_vzniku_urazu,
                maximalni_delka_dpn, maximalni_delka_neomezena,
                metoda_dnu_dpn, rozsah_dpn,
                minimalni_delka_hospitalizace, zahrnout_den_vzniku_hospitalizace,
                metoda_dnu_hospitalizace, nemenny
            ) VALUES (
                :identifikator, :nazev, :popis,
                :koeficient_cetnosti, :koeficient_ltifr, :koeficient_ltisr,
                :minimalni_delka_dpn_ltifr, :zahrnout_smrtelne_do_ltifr,
                :minimalni_delka_dpn_soucet, :zahrnout_den_vzniku_urazu,
                :maximalni_delka_dpn, :maximalni_delka_neomezena,
                :metoda_dnu_dpn, :rozsah_dpn,
                :minimalni_delka_hospitalizace, :zahrnout_den_vzniku_hospitalizace,
                :metoda_dnu_hospitalizace, :nemenny
            )
            """
        ),
        {
            "identifikator": profil.identifikator,
            "nazev": profil.nazev,
            "popis": profil.popis,
            "koeficient_cetnosti": format(profil.koeficient_cetnosti, "f"),
            "koeficient_ltifr": format(profil.koeficient_ltifr, "f"),
            "koeficient_ltisr": format(profil.koeficient_ltisr, "f"),
            "minimalni_delka_dpn_ltifr": profil.minimalni_delka_dpn_ltifr,
            "zahrnout_smrtelne_do_ltifr": 1 if profil.zahrnout_smrtelne_do_ltifr else 0,
            "minimalni_delka_dpn_soucet": profil.minimalni_delka_dpn_soucet,
            "zahrnout_den_vzniku_urazu": 1 if profil.zahrnout_den_vzniku_urazu else 0,
            "maximalni_delka_dpn": None if neomezena else int(profil.maximalni_delka_dpn),
            "maximalni_delka_neomezena": 1 if neomezena else 0,
            "metoda_dnu_dpn": profil.metoda_dnu_dpn,
            "rozsah_dpn": profil.rozsah_dpn,
            "minimalni_delka_hospitalizace": profil.minimalni_delka_hospitalizace,
            "zahrnout_den_vzniku_hospitalizace": (
                1 if profil.zahrnout_den_vzniku_hospitalizace else 0
            ),
            "metoda_dnu_hospitalizace": profil.metoda_dnu_hospitalizace,
            "nemenny": 1,
        },
    )


def _episode_guard_trigger(
    name: str,
    event: str,
    table: str,
    condition: str,
    message: str,
) -> str:
    """BEFORE spouštěč. Zpráva nesmí obsahovat apostrof, RAISE ji vkládá doslovně."""
    return f"""
        CREATE TRIGGER IF NOT EXISTS {name}
        BEFORE {event} ON {table}
        FOR EACH ROW
        WHEN {condition}
        BEGIN
            SELECT RAISE(ABORT, '{message}');
        END
    """


def _episode_integrity_triggers() -> tuple[str, ...]:
    """Vazby nových tabulek. Platí při vložení i změně a cizí klíče nezapínají.

    Prázdné ``period_id`` je prvotní DPN ve sloupcích úrazu. Vyplněné musí
    mířit na období téhož úrazu. Přesun období k jinému úrazu se odmítne,
    dokud na ně vede aktualizace nebo péče.
    """
    accident_missing = (
        "NOT EXISTS (SELECT 1 FROM accidents WHERE id = NEW.accident_id)"
    )
    period_missing = (
        "NEW.period_id IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM accident_dpn_periods WHERE id = NEW.period_id)"
    )
    period_foreign = (
        "NEW.period_id IS NOT NULL AND EXISTS ("
        "SELECT 1 FROM accident_dpn_periods WHERE id = NEW.period_id) "
        "AND NOT EXISTS (SELECT 1 FROM accident_dpn_periods "
        "WHERE id = NEW.period_id AND accident_id = NEW.accident_id)"
    )
    evidence_would_split = (
        "EXISTS (SELECT 1 FROM accident_dpn_record_updates "
        "WHERE period_id = OLD.id AND accident_id <> NEW.accident_id) "
        "OR EXISTS (SELECT 1 FROM accident_dpn_care_returns "
        "WHERE period_id = OLD.id AND accident_id <> NEW.accident_id) "
        "OR EXISTS (SELECT 1 FROM accident_dpn_sickness_sends "
        "WHERE period_id = OLD.id AND accident_id <> NEW.accident_id)"
    )
    accident_rules = (
        (
            "accident_dpn_periods",
            "Období DPN nelze přiřadit k neexistujícímu úrazu.",
        ),
        (
            "accident_hospitalizations",
            "Hospitalizaci nelze přiřadit k neexistujícímu úrazu.",
        ),
        (
            "accident_dpn_record_updates",
            "Aktualizaci záznamu nelze přiřadit k neexistujícímu úrazu.",
        ),
        (
            "accident_dpn_care_returns",
            "Evidenci péče nelze přiřadit k neexistujícímu úrazu.",
        ),
        (
            "accident_dpn_sickness_sends",
            "Podklady k nemocenskému nelze přiřadit k neexistujícímu úrazu.",
        ),
    )
    evidence_rules = (
        (
            "accident_dpn_record_updates",
            "Aktualizaci záznamu",
        ),
        (
            "accident_dpn_care_returns",
            "Evidenci péče",
        ),
        (
            "accident_dpn_sickness_sends",
            "Podklady k nemocenskému",
        ),
    )
    statements: list[str] = []
    for table, message in accident_rules:
        for event in ("INSERT", "UPDATE"):
            statements.append(
                _episode_guard_trigger(
                    f"{table}_accident_{event.lower()}",
                    event,
                    table,
                    accident_missing,
                    message,
                )
            )
    for table, label in evidence_rules:
        for event in ("INSERT", "UPDATE"):
            statements.append(
                _episode_guard_trigger(
                    f"{table}_missing_period_{event.lower()}",
                    event,
                    table,
                    period_missing,
                    f"{label} nelze přiřadit k neexistujícímu období DPN.",
                )
            )
            statements.append(
                _episode_guard_trigger(
                    f"{table}_foreign_period_{event.lower()}",
                    event,
                    table,
                    period_foreign,
                    f"{label} nelze přiřadit k období DPN jiného úrazu.",
                )
            )
    statements.append("DROP TRIGGER IF EXISTS accident_dpn_periods_foreign_evidence_update")
    statements.append(
        _episode_guard_trigger(
            "accident_dpn_periods_foreign_evidence_update",
            "UPDATE OF accident_id",
            "accident_dpn_periods",
            evidence_would_split,
            "Období DPN nelze přesunout k jinému úrazu, "
            "dokud k němu patří aktualizace nebo péče.",
        )
    )
    return tuple(statements)


def _ensure_accident_dpn_care_shared_guards() -> None:
    """Společné údaje péče patří k existujícímu úrazu a mažou se spolu s ním."""
    if not _table_exists("accident_dpn_care_shared") or not _table_exists("accidents"):
        return
    missing = (
        "NOT EXISTS (SELECT 1 FROM accidents WHERE id = NEW.accident_id)"
    )
    message = "Společné údaje péče nelze přiřadit k neexistujícímu úrazu."
    statements = (
        _episode_guard_trigger(
            "accident_dpn_care_shared_accident_insert",
            "INSERT",
            "accident_dpn_care_shared",
            missing,
            message,
        ),
        _episode_guard_trigger(
            "accident_dpn_care_shared_accident_update",
            "UPDATE",
            "accident_dpn_care_shared",
            missing,
            message,
        ),
        """
        CREATE TRIGGER IF NOT EXISTS accidents_delete_care_shared
        BEFORE DELETE ON accidents
        FOR EACH ROW
        BEGIN
            DELETE FROM accident_dpn_care_shared WHERE accident_id = OLD.id;
        END
        """,
    )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_accident_episode_guards() -> None:
    """Spouštěče vazeb. Cizí klíče SQLite v provozu zapnuté nejsou."""
    if not _table_exists("accidents"):
        return
    from moduly.kniha_urazu.modely.accident import STAVY_HOSPITALIZACE

    allowed = ", ".join(f"'{value}'" for value in STAVY_HOSPITALIZACE)
    guard = f"""
        WHEN NEW.stav_hospitalizace IS NULL
          OR NEW.stav_hospitalizace NOT IN ({allowed})
        BEGIN
            SELECT RAISE(ABORT, 'Neplatný stav hospitalizace.');
        END
    """
    statements = (
        f"""
        CREATE TRIGGER IF NOT EXISTS accidents_stav_hospitalizace_insert
        BEFORE INSERT ON accidents
        FOR EACH ROW
        {guard}
        """,
        f"""
        CREATE TRIGGER IF NOT EXISTS accidents_stav_hospitalizace_update
        BEFORE UPDATE ON accidents
        FOR EACH ROW
        {guard}
        """,
        """
        DROP TRIGGER IF EXISTS accidents_delete_episodes
        """,
        """
        CREATE TRIGGER accidents_delete_episodes
        BEFORE DELETE ON accidents
        FOR EACH ROW
        BEGIN
            DELETE FROM accident_dpn_record_updates WHERE accident_id = OLD.id;
            DELETE FROM accident_dpn_care_returns WHERE accident_id = OLD.id;
            DELETE FROM accident_dpn_sickness_sends WHERE accident_id = OLD.id;
            DELETE FROM accident_dpn_periods WHERE accident_id = OLD.id;
            DELETE FROM accident_hospitalizations WHERE accident_id = OLD.id;
        END
        """,
        """
        DROP TRIGGER IF EXISTS accident_dpn_periods_delete_evidence
        """,
        """
        CREATE TRIGGER accident_dpn_periods_delete_evidence
        BEFORE DELETE ON accident_dpn_periods
        FOR EACH ROW
        BEGIN
            DELETE FROM accident_dpn_record_updates WHERE period_id = OLD.id;
            DELETE FROM accident_dpn_care_returns WHERE period_id = OLD.id;
            DELETE FROM accident_dpn_sickness_sends WHERE period_id = OLD.id;
        END
        """,
        *_episode_integrity_triggers(),
    )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_accident_record_version_shape() -> None:
    """Doplní sloupce verze a zruší povinnost data zjištění.

    Existující řádky se kopírují. Nové sloupce zůstanou prázdné. Opakované
    spuštění tabulku znovu nestaví, jakmile už požadovaný tvar má.
    """
    if not _table_exists("accident_record_versions"):
        return
    with _db_engine().connect() as connection:
        create_sql = _table_create_sql(connection, "accident_record_versions") or ""
    columns = _table_columns("accident_record_versions")
    if (
        "ck_accident_record_version_zjisteni" in create_sql
        or "ck_accident_record_version_zruseni" not in create_sql
    ):
        _rebuild_accident_record_versions(columns)
        _ensure_accident_record_move_time_columns()
        return
    if "poznamka_zjisteni" not in columns:
        _add_column(
            "accident_record_versions",
            "poznamka_zjisteni VARCHAR(200) NOT NULL DEFAULT ''",
        )
    if "zalozeno" not in columns:
        _add_column("accident_record_versions", "zalozeno DATETIME")
    if "vznik_migraci" not in columns:
        _add_column(
            "accident_record_versions",
            "vznik_migraci INTEGER NOT NULL DEFAULT 0",
        )
    _ensure_accident_record_move_time_columns()
    _ensure_accident_record_version_indexes()


def _ensure_accident_record_move_time_columns() -> None:
    """Doplní datum a čas přesunu. Starší řádky zůstanou bez tohoto údaje."""
    if not _table_exists("accident_record_versions"):
        return
    columns = _table_columns("accident_record_versions")
    if "datum_presunu" not in columns:
        _add_column("accident_record_versions", "datum_presunu DATE")
    if "cas_presunu" not in columns:
        _add_column(
            "accident_record_versions",
            "cas_presunu VARCHAR(20) NOT NULL DEFAULT ''",
        )


def _ensure_accident_record_reason_shape() -> None:
    """Doplní identitu změny. Dosavadní řádky dostanou prázdný klíč.

    Prázdný klíč zůstává jen u řádků založených mimo servisní vrstvu.
    Servis prázdný klíč nepřijme. Opakované spuštění sloupec ani index
    znovu nezakládá.
    """
    if not _table_exists("accident_record_version_reasons"):
        return
    if "klic_zmeny" not in _table_columns("accident_record_version_reasons"):
        _add_column(
            "accident_record_version_reasons",
            "klic_zmeny VARCHAR(200) NOT NULL DEFAULT ''",
        )
    if "aktivni" not in _table_columns("accident_record_version_reasons"):
        _add_column(
            "accident_record_version_reasons",
            "aktivni INTEGER NOT NULL DEFAULT 1 CHECK (aktivni IN (0, 1))",
        )
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uq_accident_record_reason_klic
                ON accident_record_version_reasons (version_id, klic_zmeny)
                WHERE klic_zmeny <> ''
                """
            )
        )
        connection.commit()


def _ensure_accident_record_change_identity_shape() -> None:
    """Doplní kanonický základ otevřené změny. Opakované spuštění sloupec nezakládá."""
    if not _table_exists("accident_record_change_identities"):
        return
    if "kanon_vychozi" not in _table_columns("accident_record_change_identities"):
        _add_column(
            "accident_record_change_identities",
            "kanon_vychozi TEXT NOT NULL DEFAULT ''",
        )


def _ensure_accident_record_obligation_shape() -> None:
    """Doplní příznak relevance a řádky předání společné povinnosti."""
    if _table_exists("accident_record_obligations"):
        if "ovlivnuje_splneni" not in _table_columns("accident_record_obligations"):
            _add_column(
                "accident_record_obligations",
                "ovlivnuje_splneni INTEGER NOT NULL DEFAULT 1",
            )
    if _table_exists("accident_record_obligation_recipients"):
        return
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS accident_record_obligation_recipients (
                    id INTEGER PRIMARY KEY,
                    obligation_id INTEGER NOT NULL,
                    prijemce VARCHAR(40) NOT NULL,
                    ovlivnuje_splneni INTEGER NOT NULL DEFAULT 1,
                    predano BOOLEAN NOT NULL DEFAULT 0,
                    kompletni BOOLEAN NOT NULL DEFAULT 0,
                    datum VARCHAR(40) NOT NULL DEFAULT '',
                    cas VARCHAR(20) NOT NULL DEFAULT '',
                    zpusob VARCHAR(80) NOT NULL DEFAULT '',
                    upresneni TEXT NOT NULL DEFAULT '',
                    CONSTRAINT ck_accident_record_recipient_prijemce
                        CHECK (prijemce IN (
                            'odborova_organizace', 'zastupce_zamestnancu_bozp'
                        )),
                    CONSTRAINT ck_accident_record_recipient_relevance
                        CHECK (ovlivnuje_splneni IN (0, 1))
                )
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS uq_accident_record_recipient_prijemce
                ON accident_record_obligation_recipients (obligation_id, prijemce)
                """
            )
        )
        connection.commit()


def _rebuild_accident_record_versions(old_columns: set[str]) -> None:
    """Nová tabulka bez povinného data zjištění. Data původních sloupců zůstanou."""
    new_columns = (
        "id",
        "accident_id",
        "poradi",
        "druh",
        "stav",
        "datum_zjisteni",
        "poznamka_zjisteni",
        "zalozeno",
        "vznik_migraci",
        "puvodni_verze_id",
        "puvodni_accident_id",
        "puvodni_poradi",
        "cilova_verze_id",
        "cilovy_accident_id",
        "cilove_poradi",
        "datum_presunu",
        "cas_presunu",
        "datum_zruseni",
        "cas_zruseni",
        "duvod_zruseni",
    )
    defaults = {
        "poznamka_zjisteni": "''",
        "zalozeno": "NULL",
        "vznik_migraci": "0",
        "datum_presunu": "NULL",
        "cas_presunu": "''",
        "datum_zruseni": "NULL",
        "cas_zruseni": "''",
        "duvod_zruseni": "''",
    }
    select_list = []
    for name in new_columns:
        if name in old_columns:
            select_list.append(name)
        else:
            select_list.append(f"{defaults.get(name, 'NULL')} AS {name}")
    statements = (
        *_drop_trigger_statements("accident_record_versions"),
        """
        CREATE TABLE accident_record_versions_new (
            id INTEGER PRIMARY KEY,
            accident_id INTEGER NOT NULL,
            poradi INTEGER NOT NULL,
            druh VARCHAR(20) NOT NULL,
            stav VARCHAR(20) NOT NULL DEFAULT 'neodeslana',
            datum_zjisteni DATE,
            poznamka_zjisteni VARCHAR(200) NOT NULL DEFAULT '',
            zalozeno DATETIME,
            vznik_migraci INTEGER NOT NULL DEFAULT 0,
            puvodni_verze_id INTEGER,
            puvodni_accident_id INTEGER,
            puvodni_poradi INTEGER,
            cilova_verze_id INTEGER,
            cilovy_accident_id INTEGER,
            cilove_poradi INTEGER,
            datum_presunu DATE,
            cas_presunu VARCHAR(20) NOT NULL DEFAULT '',
            datum_zruseni DATE,
            cas_zruseni VARCHAR(20) NOT NULL DEFAULT '',
            duvod_zruseni VARCHAR(200) NOT NULL DEFAULT '',
            CONSTRAINT ck_accident_record_version_druh_poradi CHECK (
                (druh = 'prvotni' AND poradi = 0)
                OR (druh = 'aktualizace' AND poradi >= 1)
            ),
            CONSTRAINT ck_accident_record_version_stav CHECK (
                stav IN ('neodeslana', 'odeslana', 'splnena', 'zrusena', 'presunuta')
            ),
            CONSTRAINT ck_accident_record_version_poznamka CHECK (
                length(poznamka_zjisteni) <= 200
            ),
            CONSTRAINT ck_accident_record_version_migrace CHECK (
                vznik_migraci IN (0, 1)
            ),
            CONSTRAINT ck_accident_record_version_presun CHECK (
                stav <> 'presunuta' OR (
                    cilovy_accident_id IS NOT NULL AND cilove_poradi IS NOT NULL
                )
            ),
            CONSTRAINT ck_accident_record_version_puvodni_poradi CHECK (
                puvodni_poradi IS NULL OR puvodni_poradi >= 0
            ),
            CONSTRAINT ck_accident_record_version_cilove_poradi CHECK (
                cilove_poradi IS NULL OR cilove_poradi >= 0
            ),
            CONSTRAINT ck_accident_record_version_zruseni CHECK (
                (
                    stav = 'zrusena'
                    AND datum_zruseni IS NOT NULL
                    AND length(trim(cas_zruseni)) > 0
                    AND length(trim(duvod_zruseni)) > 0
                    AND length(duvod_zruseni) <= 200
                ) OR (
                    stav <> 'zrusena'
                    AND datum_zruseni IS NULL
                    AND cas_zruseni = ''
                    AND duvod_zruseni = ''
                )
            )
        )
        """,
        f"""
        INSERT INTO accident_record_versions_new ({", ".join(new_columns)})
        SELECT {", ".join(select_list)} FROM accident_record_versions
        """,
        "DROP TABLE accident_record_versions",
        "ALTER TABLE accident_record_versions_new RENAME TO accident_record_versions",
    )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()
    _ensure_accident_record_version_indexes()


def _drop_trigger_statements(table_name: str) -> tuple[str, ...]:
    """Spouštěče odkazující na tabulku. Po jejím smazání by přejmenování selhalo."""
    with _db_engine().connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'trigger' AND sql LIKE :pattern
                """
            ),
            {"pattern": f"%{table_name}%"},
        ).fetchall()
    return tuple(f'DROP TRIGGER IF EXISTS "{row[0]}"' for row in rows)


def _ensure_accident_record_version_indexes() -> None:
    statements = (
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_accident_record_version_poradi
        ON accident_record_versions (accident_id, poradi)
        """,
        """
        CREATE INDEX IF NOT EXISTS ix_accident_record_versions_accident_id
        ON accident_record_versions (accident_id)
        """,
    )
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_accident_record_version_guards() -> None:
    """Vazby verzí záznamu. Cizí klíče SQLite v provozu zapnuté nejsou.

    Smazání období DPN se těchto tabulek netýká. Řádek verze, důvodu a
    povinnosti zůstane, dokud existuje úraz. S úrazem se smaže až po něm,
    aby ochrana historie mezitím viděla, že úraz už není.
    """
    if not _table_exists("accident_record_versions"):
        return
    version_missing = (
        "NOT EXISTS (SELECT 1 FROM accident_record_versions WHERE id = NEW.version_id)"
    )
    origin_missing = (
        "NEW.puvodni_verze_id IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM accident_record_versions WHERE id = NEW.puvodni_verze_id)"
    )
    target_missing = (
        "NEW.cilova_verze_id IS NOT NULL AND NOT EXISTS ("
        "SELECT 1 FROM accident_record_versions WHERE id = NEW.cilova_verze_id)"
    )
    self_link = (
        "(NEW.puvodni_verze_id IS NOT NULL AND NEW.puvodni_verze_id = NEW.id) "
        "OR (NEW.cilova_verze_id IS NOT NULL AND NEW.cilova_verze_id = NEW.id)"
    )
    child_still_owned = (
        "EXISTS (SELECT 1 FROM accident_record_versions AS verze "
        "JOIN accidents ON accidents.id = verze.accident_id "
        "WHERE verze.id = OLD.version_id)"
    )
    statements = [
        _episode_guard_trigger(
            "accident_record_versions_accident_insert",
            "INSERT",
            "accident_record_versions",
            "NOT EXISTS (SELECT 1 FROM accidents WHERE id = NEW.accident_id)",
            "Verzi záznamu nelze přiřadit k neexistujícímu úrazu.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_poradi_update",
            "UPDATE OF poradi",
            "accident_record_versions",
            "NEW.poradi IS NOT OLD.poradi",
            "Pořadové číslo verze záznamu nelze změnit.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_accident_id_update",
            "UPDATE OF accident_id",
            "accident_record_versions",
            "NEW.accident_id IS NOT OLD.accident_id",
            "Úraz verze záznamu nelze změnit.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_druh_update",
            "UPDATE OF druh",
            "accident_record_versions",
            "NEW.druh IS NOT OLD.druh",
            "Druh verze záznamu nelze změnit.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_self_link_insert",
            "INSERT",
            "accident_record_versions",
            self_link,
            "Verze záznamu nemůže odkazovat sama na sebe.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_self_link_update",
            "UPDATE",
            "accident_record_versions",
            self_link,
            "Verze záznamu nemůže odkazovat sama na sebe.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_missing_origin_insert",
            "INSERT",
            "accident_record_versions",
            origin_missing,
            "Původní umístění přesunu neexistuje.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_missing_origin_update",
            "UPDATE",
            "accident_record_versions",
            origin_missing,
            "Původní umístění přesunu neexistuje.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_missing_target_insert",
            "INSERT",
            "accident_record_versions",
            target_missing,
            "Cílové umístění přesunu neexistuje.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_missing_target_update",
            "UPDATE",
            "accident_record_versions",
            target_missing,
            "Cílové umístění přesunu neexistuje.",
        ),
        _episode_guard_trigger(
            "accident_record_versions_keep_history",
            "DELETE",
            "accident_record_versions",
            "EXISTS (SELECT 1 FROM accidents WHERE id = OLD.accident_id)",
            "Verzi záznamu nelze smazat. Zrušení se eviduje stavem.",
        ),
        _episode_guard_trigger(
            "accident_record_version_reasons_version_insert",
            "INSERT",
            "accident_record_version_reasons",
            version_missing,
            "Důvod verze záznamu nelze přiřadit k neexistující verzi.",
        ),
        _episode_guard_trigger(
            "accident_record_version_reasons_version_update",
            "UPDATE",
            "accident_record_version_reasons",
            version_missing,
            "Důvod verze záznamu nelze přiřadit k neexistující verzi.",
        ),
        _episode_guard_trigger(
            "accident_record_version_reasons_keep_history",
            "DELETE",
            "accident_record_version_reasons",
            child_still_owned,
            "Důvod verze záznamu nelze smazat.",
        ),
        _episode_guard_trigger(
            "accident_record_obligations_version_insert",
            "INSERT",
            "accident_record_obligations",
            version_missing,
            "Povinnost verze záznamu nelze přiřadit k neexistující verzi.",
        ),
        _episode_guard_trigger(
            "accident_record_obligations_version_update",
            "UPDATE",
            "accident_record_obligations",
            version_missing,
            "Povinnost verze záznamu nelze přiřadit k neexistující verzi.",
        ),
        _episode_guard_trigger(
            "accident_record_obligations_keep_history",
            "DELETE",
            "accident_record_obligations",
            child_still_owned,
            "Povinnost verze záznamu nelze smazat.",
        ),
        _episode_guard_trigger(
            "accident_record_recipients_obligation_insert",
            "INSERT",
            "accident_record_obligation_recipients",
            "NOT EXISTS (SELECT 1 FROM accident_record_obligations "
            "WHERE id = NEW.obligation_id AND klic = 'aktualizace_oo')",
            "Příjemce předání lze evidovat jen u společné povinnosti aktualizace.",
        ),
        _episode_guard_trigger(
            "accident_record_recipients_obligation_update",
            "UPDATE",
            "accident_record_obligation_recipients",
            "NOT EXISTS (SELECT 1 FROM accident_record_obligations "
            "WHERE id = NEW.obligation_id AND klic = 'aktualizace_oo')",
            "Příjemce předání lze evidovat jen u společné povinnosti aktualizace.",
        ),
        _episode_guard_trigger(
            "accident_record_recipients_keep_history",
            "DELETE",
            "accident_record_obligation_recipients",
            "EXISTS (SELECT 1 FROM accident_record_obligations AS povinnost "
            "JOIN accident_record_versions AS verze ON verze.id = povinnost.version_id "
            "JOIN accidents ON accidents.id = verze.accident_id "
            "WHERE povinnost.id = OLD.obligation_id)",
            "Příjemce předání nelze smazat.",
        ),
        "DROP TRIGGER IF EXISTS accidents_delete_record_versions",
        """
        CREATE TRIGGER accidents_delete_record_versions
        AFTER DELETE ON accidents
        FOR EACH ROW
        BEGIN
            UPDATE accident_record_versions
            SET puvodni_verze_id = NULL
            WHERE puvodni_verze_id IN (
                SELECT id FROM accident_record_versions WHERE accident_id = OLD.id
            );
            UPDATE accident_record_versions
            SET cilova_verze_id = NULL
            WHERE cilova_verze_id IN (
                SELECT id FROM accident_record_versions WHERE accident_id = OLD.id
            );
            DELETE FROM accident_record_obligation_recipients
            WHERE obligation_id IN (
                SELECT id FROM accident_record_obligations
                WHERE version_id IN (
                    SELECT id FROM accident_record_versions WHERE accident_id = OLD.id
                )
            );
            DELETE FROM accident_record_obligations
            WHERE version_id IN (
                SELECT id FROM accident_record_versions WHERE accident_id = OLD.id
            );
            DELETE FROM accident_record_version_reasons
            WHERE version_id IN (
                SELECT id FROM accident_record_versions WHERE accident_id = OLD.id
            );
            DELETE FROM accident_record_change_identities
            WHERE accident_id = OLD.id;
            DELETE FROM accident_record_versions WHERE accident_id = OLD.id;
        END
        """,
    ]
    with _db_engine().connect() as connection:
        for statement in statements:
            connection.execute(text(statement))
        connection.commit()


def _ensure_investigation_columns() -> None:
    columns = _table_columns("accident_investigations")
    additions = {
        "dalsi_postup_jiny": "dalsi_postup_jiny TEXT DEFAULT ''",
        "zajisteni_dukazu_json": "zajisteni_dukazu_json TEXT DEFAULT ''",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("accident_investigations", column_sql)
    if columns:
        from moduly.kniha_urazu.modely.investigation import AccidentInvestigation

        _ensure_mapped_columns(AccidentInvestigation)


def _ensure_control_columns() -> None:
    columns = _table_columns("controls")
    if "sd_reference" not in columns:
        _add_column("controls", "sd_reference VARCHAR(200) DEFAULT ''")


def _ensure_audit_commission_table() -> None:
    columns = _table_columns("audit_commission_members")
    if columns and "record_type" not in columns:
        with _db_engine().connect() as connection:
            connection.execute(text("DROP TABLE audit_commission_members"))
            connection.commit()
        columns = set()

    if columns and "note_text" not in columns:
        _add_column("audit_commission_members", "note_text VARCHAR(250)")

    if not columns:
        from moduly.audity.modely.audit_commission_member import AuditCommissionMember

        AuditCommissionMember.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_person_columns() -> None:
    columns = _table_columns("persons")
    if not columns:
        return
    additions = {
        "title_before": "title_before VARCHAR(50) DEFAULT ''",
        "title_after": "title_after VARCHAR(50) DEFAULT ''",
        "organization": "organization VARCHAR(200) DEFAULT ''",
        "job_title": "job_title VARCHAR(150) DEFAULT ''",
        "email": "email VARCHAR(150) DEFAULT ''",
        "phone": "phone VARCHAR(50) DEFAULT ''",
        "note": "note TEXT DEFAULT ''",
        "is_employee": "is_employee BOOLEAN DEFAULT 0",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("persons", column_sql)


def _ensure_mu_investigation_columns() -> None:
    columns = _table_columns("mu_investigations")
    additions = {
        "ohledani_mista_json": "ohledani_mista_json TEXT DEFAULT ''",
        "zajisteni_dukazu_json": "zajisteni_dukazu_json TEXT DEFAULT ''",
        "svedci_json": "svedci_json TEXT DEFAULT ''",
        "casova_osa_json": "casova_osa_json TEXT DEFAULT ''",
        "dodrzovani_predpisu_json": "dodrzovani_predpisu_json TEXT DEFAULT ''",
        "kontrola_souladu_json": "kontrola_souladu_json TEXT DEFAULT ''",
        "zaver_json": "zaver_json TEXT DEFAULT ''",
        "ishikawa_json": "ishikawa_json TEXT DEFAULT ''",
        "oznameni_kdo": "oznameni_kdo VARCHAR(200) DEFAULT ''",
        "oznameni_komu": "oznameni_komu VARCHAR(200) DEFAULT ''",
        "oznameni_datum": "oznameni_datum DATE",
        "oznameni_cas": "oznameni_cas VARCHAR(20) DEFAULT ''",
        "oznameni_bezodkladne": "oznameni_bezodkladne VARCHAR(10) DEFAULT ''",
        "oznameni_duvod_pozde": "oznameni_duvod_pozde TEXT DEFAULT ''",
        "oznameni_popis": "oznameni_popis TEXT DEFAULT ''",
        "opatreni_prvni_pomoc": "opatreni_prvni_pomoc VARCHAR(10) DEFAULT ''",
        "opatreni_zzs": "opatreni_zzs VARCHAR(10) DEFAULT ''",
        "opatreni_policie": "opatreni_policie VARCHAR(10) DEFAULT ''",
        "opatreni_hzs": "opatreni_hzs VARCHAR(10) DEFAULT ''",
        "opatreni_zastavena_cinnost": "opatreni_zastavena_cinnost VARCHAR(10) DEFAULT ''",
        "opatreni_zajisteno_misto": "opatreni_zajisteno_misto VARCHAR(10) DEFAULT ''",
        "opatreni_zabraneno_manipulaci": "opatreni_zabraneno_manipulaci VARCHAR(10) DEFAULT ''",
        "opatreni_informovan_nadrizeny": "opatreni_informovan_nadrizeny VARCHAR(10) DEFAULT ''",
        "opatreni_informovan_bozp": "opatreni_informovan_bozp VARCHAR(10) DEFAULT ''",
        "oznameni_bozp_datum": "oznameni_bozp_datum DATE",
        "oznameni_bozp_cas": "oznameni_bozp_cas VARCHAR(20) DEFAULT ''",
        "opatreni_informovany_dalsi": "opatreni_informovany_dalsi VARCHAR(10) DEFAULT ''",
        "dalsi_postup": "dalsi_postup VARCHAR(250) DEFAULT ''",
        "dalsi_postup_jiny": "dalsi_postup_jiny TEXT DEFAULT ''",
        # Bez DEFAULT: existující řádky zůstávají NULL, dokud spis vznik události neuloží.
        "event_date": "event_date DATE",
        "event_time": "event_time VARCHAR(20)",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("mu_investigations", column_sql)


def _ensure_finding_columns() -> None:
    columns = _table_columns("findings")
    additions = {
        "source_area_label": "source_area_label VARCHAR(150) DEFAULT ''",
        "source_section_label": "source_section_label VARCHAR(150) DEFAULT ''",
        "source_control_point_id": "source_control_point_id VARCHAR(80) DEFAULT ''",
        "source_control_point_label": "source_control_point_label VARCHAR(200) DEFAULT ''",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("findings", column_sql)


def _ensure_finding_status_events_table() -> None:
    """Doplní tabulku historie stavů. Existující zjištění ani jejich data nemění."""
    from core.shared.modely.finding_status_event import FindingStatusEvent

    columns = _table_columns("finding_status_events")
    if not columns:
        FindingStatusEvent.__table__.create(bind=_db_engine(), checkfirst=True)
        return

    additions = {
        "finding_id": "finding_id INTEGER",
        "old_status": "old_status VARCHAR(30) DEFAULT ''",
        "new_status": "new_status VARCHAR(30) DEFAULT ''",
        "changed_at": "changed_at DATETIME",
        "origin": "origin VARCHAR(30) DEFAULT '' NOT NULL",
        "resolved_at_before": "resolved_at_before DATE",
        "resolved_at_after": "resolved_at_after DATE",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("finding_status_events", column_sql)

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_finding_status_events_finding_id "
                "ON finding_status_events (finding_id)"
            )
        )
        connection.commit()


def _ensure_finding_settlement_overview_tables() -> None:
    """Doplní tabulky přehledů vypořádání. Existující přehledy ani zjištění nemění."""
    from core.shared.modely.finding_settlement_overview import (
        FindingSettlementOverview,
        FindingSettlementOverviewItem,
    )

    overview_columns = _table_columns("finding_settlement_overviews")
    if not overview_columns:
        FindingSettlementOverview.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        overview_additions = {
            "source_type": "source_type VARCHAR(30) DEFAULT ''",
            "sequence_number": "sequence_number INTEGER DEFAULT 0",
            "created_at": "created_at DATETIME",
            "presented_at": "presented_at DATE",
            "period_from": "period_from DATE",
            "period_to": "period_to DATE",
            "note": "note TEXT DEFAULT ''",
            "total_count": "total_count INTEGER DEFAULT 0",
            "settled_count": "settled_count INTEGER DEFAULT 0",
            "in_process_count": "in_process_count INTEGER DEFAULT 0",
            "open_count": "open_count INTEGER DEFAULT 0",
            "type_counts_json": "type_counts_json TEXT DEFAULT '{}'",
        }
        for column_name, column_sql in overview_additions.items():
            if column_name not in overview_columns:
                _add_column("finding_settlement_overviews", column_sql)

    item_columns = _table_columns("finding_settlement_overview_items")
    if not item_columns:
        FindingSettlementOverviewItem.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        item_additions = {
            "overview_id": "overview_id INTEGER",
            "finding_id": "finding_id INTEGER",
            "audit_id": "audit_id INTEGER",
            "audit_number": "audit_number VARCHAR(30) DEFAULT ''",
            "audit_year": "audit_year INTEGER",
            "workplace_name": "workplace_name VARCHAR(150) DEFAULT ''",
            "finding_type": "finding_type VARCHAR(30) DEFAULT ''",
            "process_label": "process_label VARCHAR(150) DEFAULT ''",
            "verification_area_label": "verification_area_label VARCHAR(150) DEFAULT ''",
            "description": "description TEXT DEFAULT ''",
            "recommended_action": "recommended_action TEXT DEFAULT ''",
            "status": "status VARCHAR(30) DEFAULT ''",
            "resolved_at": "resolved_at DATE",
            "task_id": "task_id INTEGER",
            "task_title": "task_title VARCHAR(200) DEFAULT ''",
            "task_status": "task_status VARCHAR(40) DEFAULT ''",
            "task_due_date": "task_due_date DATE",
            "task_responsible_person": "task_responsible_person VARCHAR(150) DEFAULT ''",
            "task_completed_date": "task_completed_date DATE",
            "task_completion_captured": "task_completion_captured BOOLEAN DEFAULT 0",
            "task_assignment_captured": "task_assignment_captured BOOLEAN DEFAULT 0",
            "settled_since_previous": "settled_since_previous BOOLEAN DEFAULT 0",
            "still_unsettled": "still_unsettled BOOLEAN DEFAULT 0",
            "is_new": "is_new BOOLEAN DEFAULT 0",
            "reopened": "reopened BOOLEAN DEFAULT 0",
            "resettled": "resettled BOOLEAN DEFAULT 0",
        }
        for column_name, column_sql in item_additions.items():
            if column_name not in item_columns:
                _add_column("finding_settlement_overview_items", column_sql)

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_finding_settlement_overviews_source_sequence "
                "ON finding_settlement_overviews (source_type, sequence_number)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_finding_settlement_overview_items_overview "
                "ON finding_settlement_overview_items (overview_id)"
            )
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_finding_settlement_overview_items_finding "
                "ON finding_settlement_overview_items (finding_id)"
            )
        )
        connection.commit()


def _ensure_control_result_columns() -> None:
    """
    Aditivně doplní chybějící sloupce control_results (nullable / DEFAULT).

    Potřeba pro AUDIT-SNAPSHOT-1a: ORM dotazy při backfillu vyžadují source_* a
    result i na neúplných legacy schématech (MIGRATION-0 test DB). Na běžné
    produkční DB jsou sloupce již přítomné — ADD je no-op. Existující hodnoty
    řádků se nemění; stará AppImage neznámé sloupce ignoruje.
    """
    columns = _table_columns("control_results")
    if not columns:
        return
    additions = {
        "source_area_id": "source_area_id VARCHAR(80) DEFAULT ''",
        "source_area_label": "source_area_label VARCHAR(150) DEFAULT ''",
        "source_section_id": "source_section_id VARCHAR(80) DEFAULT ''",
        "source_section_label": "source_section_label VARCHAR(150) DEFAULT ''",
        "source_control_point_id": "source_control_point_id VARCHAR(80) DEFAULT ''",
        "source_control_point_label": "source_control_point_label VARCHAR(200) DEFAULT ''",
        "result": "result VARCHAR(40) DEFAULT 'nekontrolovano' NOT NULL",
        "shared_experience": "shared_experience BOOLEAN DEFAULT 0 NOT NULL",
        "photo_path": "photo_path VARCHAR(500) DEFAULT ''",
        "note": "note TEXT DEFAULT ''",
        "recorded_by_name": "recorded_by_name VARCHAR(150) DEFAULT ''",
        "recorded_at": "recorded_at DATETIME",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("control_results", column_sql)

def _ensure_bozp_inspection_commission_table() -> None:
    columns = _table_columns("bozp_inspection_commission_members")
    if columns and "record_type" not in columns:
        with _db_engine().connect() as connection:
            connection.execute(text("DROP TABLE bozp_inspection_commission_members"))
            connection.commit()
        columns = set()

    if columns and "note_text" not in columns:
        _add_column("bozp_inspection_commission_members", "note_text VARCHAR(250)")

    if not columns:
        from moduly.proverky.modely.bozp_inspection_commission_member import (
            BozpInspectionCommissionMember,
        )

        BozpInspectionCommissionMember.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_bozp_inspection_columns() -> None:
    columns = _table_columns("bozp_inspections")
    if not columns:
        return
    additions = {
        "number": "number VARCHAR(30) DEFAULT ''",
        "year": "year INTEGER",
        "planned_month": "planned_month INTEGER",
        "inspection_date": "inspection_date DATE",
        "started_at": "started_at DATE",
        "finished_at": "finished_at DATE",
        "expected_end_date": "expected_end_date DATE",
        "status": "status VARCHAR(30) DEFAULT 'Plánováno' NOT NULL",
        "inspection_type": "inspection_type VARCHAR(30) DEFAULT 'Řádná' NOT NULL",
        "workplace_id": "workplace_id INTEGER",
        "workplace_name": "workplace_name VARCHAR(150) DEFAULT ''",
        "title": "title VARCHAR(250) DEFAULT ''",
        "silne_stranky": "silne_stranky TEXT DEFAULT '' NOT NULL",
        "doporuceni_vedouciho": "doporuceni_vedouciho TEXT DEFAULT '' NOT NULL",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("bozp_inspections", column_sql)


def _ensure_bozp_inspection_scope_selections() -> None:
    columns = _table_columns("bozp_inspection_scope_selections")
    if columns:
        return
    from moduly.proverky.modely.bozp_inspection_scope_selection import (
        BozpInspectionScopeSelection,
    )

    BozpInspectionScopeSelection.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_bozp_inspection_methodology_snapshots() -> None:
    """Tabulka snímku je součástí databáze, takže ji pojme běžná záloha souboru SQLite."""
    columns = _table_columns("bozp_inspection_methodology_snapshots")
    if not columns:
        from moduly.proverky.modely.bozp_inspection_methodology_snapshot import (
            BozpInspectionMethodologySnapshot,
        )

        BozpInspectionMethodologySnapshot.__table__.create(
            bind=_db_engine(), checkfirst=True
        )
    from moduly.proverky.sluzby.inspection_methodology_snapshot_service import (
        inspection_methodology_snapshot_service,
    )

    inspection_methodology_snapshot_service.backfill_existing()


def _ensure_bozp_inspection_verification_override_table() -> None:
    columns = _table_columns("bozp_inspection_verification_overrides")
    if columns:
        return
    from moduly.proverky.modely.bozp_inspection_verification_override import (
        BozpInspectionVerificationOverride,
    )

    BozpInspectionVerificationOverride.__table__.create(
        bind=_db_engine(), checkfirst=True
    )


def _ensure_audit_verification_override_table() -> None:
    columns = _table_columns("audit_verification_overrides")
    if columns:
        return
    from moduly.audity.modely.audit_verification_override import AuditVerificationOverride

    AuditVerificationOverride.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_bozp_annual_report_table() -> None:
    columns = _table_columns("bozp_annual_reports")
    if not columns:
        from moduly.proverky.modely.bozp_annual_report import BozpAnnualReport

        BozpAnnualReport.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "zpracoval_worker_id" not in columns:
        _add_column("bozp_annual_reports", "zpracoval_worker_id INTEGER")


# Test hook: "before_drop" | "after_drop" | "after_rename". V produkci vždy None.
_AUDIT_ANNUAL_REPORTS_FAIL_AFTER: str | None = None

_AUDIT_ANNUAL_REPORTS_NEW_SQL = """
CREATE TABLE audit_annual_reports_new (
    id INTEGER NOT NULL PRIMARY KEY,
    year INTEGER NOT NULL,
    audit_program_id INTEGER NOT NULL,
    silne_stranky TEXT DEFAULT '' NOT NULL,
    top_priority TEXT DEFAULT '' NOT NULL,
    doporuceni_specialisty TEXT DEFAULT '' NOT NULL,
    zpracoval VARCHAR(150) DEFAULT '' NOT NULL,
    zpracoval_worker_id INTEGER,
    created_at DATETIME,
    updated_at DATETIME,
    CONSTRAINT uq_audit_annual_reports_year_program UNIQUE (year, audit_program_id)
)
"""


def _ensure_audit_annual_report_table() -> None:
    from moduly.audity.modely.audit_annual_report import AuditAnnualReport

    columns = _table_columns("audit_annual_reports")
    if not columns:
        if _table_exists("audit_annual_reports_new"):
            helper_count = _table_row_count("audit_annual_reports_new")
            if helper_count:
                raise RuntimeError(
                    "Nalezena pomocná tabulka audit_annual_reports_new s daty, "
                    "ale živá tabulka audit_annual_reports chybí. "
                    "Migrace se zastavila, aby nedošlo ke ztrátě dat."
                )
            with _db_engine().connect() as connection:
                connection.execute(text("DROP TABLE IF EXISTS audit_annual_reports_new"))
                connection.commit()
        AuditAnnualReport.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "audit_program_id" not in columns:
        _add_column("audit_annual_reports", "audit_program_id INTEGER")
    if _audit_annual_reports_has_year_only_unique():
        _migrate_audit_annual_reports_year_program_unique()


def _table_row_count(table_name: str) -> int:
    with _db_engine().connect() as connection:
        value = connection.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
        return int(value or 0)


def _audit_annual_reports_has_year_only_unique() -> bool:
    with _db_engine().connect() as connection:
        table_sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = 'audit_annual_reports'"
            )
        ).scalar()
        if table_sql and "uq_audit_annual_reports_year_program" in table_sql:
            return False
        if table_sql and "uq_audit_annual_reports_year" in table_sql:
            return True

        indexes = connection.execute(text("PRAGMA index_list(audit_annual_reports)")).fetchall()
        for index in indexes:
            if not index[2]:
                continue
            index_name = index[1]
            if index_name == "uq_audit_annual_reports_year_program":
                continue
            columns = connection.execute(text(f"PRAGMA index_info({index_name})")).fetchall()
            column_names = [column[2] for column in columns]
            if column_names == ["year"]:
                return True
    return False


def _migrate_audit_annual_reports_year_program_unique() -> None:
    """Přestaví unique(year) → unique(year, audit_program_id) v jedné SQLite transakci."""
    import sqlite3

    from core.database.session import dispose_database_engine, reconfigure_database_engine
    from core.services.storage_service import storage_service
    from moduly.audity.sluzby.audit_annual_program_service import audit_annual_program_service

    if not _audit_annual_reports_has_year_only_unique():
        return

    with _db_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT id, year, audit_program_id, silne_stranky, top_priority, "
                "doporuceni_specialisty, zpracoval, zpracoval_worker_id, created_at, updated_at "
                "FROM audit_annual_reports"
            )
        ).mappings().all()
        source_count = int(
            connection.execute(text("SELECT COUNT(*) FROM audit_annual_reports")).scalar() or 0
        )

    migrated_rows: list[dict] = []
    unresolved: list[int] = []
    for row in rows:
        payload = dict(row)
        program_id = payload.get("audit_program_id")
        if program_id is None:
            programs = audit_annual_program_service.list_programs_for_year(payload["year"])
            if len(programs) != 1:
                unresolved.append(int(payload["id"]))
                continue
            program_id = programs[0].id
        payload["audit_program_id"] = program_id
        migrated_rows.append(payload)

    if unresolved:
        raise RuntimeError(
            "Migrace ročních zpráv auditů nemůže doplnit audit_program_id "
            f"pro řádky id={unresolved}. Původní tabulka zůstane beze změny."
        )
    if len(migrated_rows) != source_count:
        raise RuntimeError(
            "Migrace ročních zpráv auditů: počet připravených řádků "
            f"({len(migrated_rows)}) neodpovídá zdroji ({source_count}). "
            "Původní tabulka zůstane beze změny."
        )

    db_path = storage_service.database_path
    dispose_database_engine()
    connection = sqlite3.connect(str(db_path.resolve()))
    try:
        connection.execute("BEGIN IMMEDIATE")
        tables = {
            str(item[0])
            for item in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "audit_annual_reports" not in tables:
            raise RuntimeError(
                "Migrace ročních zpráv auditů: živá tabulka audit_annual_reports chybí."
            )
        if "audit_annual_reports_new" in tables:
            helper_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM audit_annual_reports_new"
                ).fetchone()[0]
            )
            if helper_count:
                raise RuntimeError(
                    "Pomocná tabulka audit_annual_reports_new už obsahuje data. "
                    "Migrace se zastavila, aby nedošlo ke ztrátě dat."
                )
            connection.execute("DROP TABLE IF EXISTS audit_annual_reports_new")

        live_count = int(
            connection.execute("SELECT COUNT(*) FROM audit_annual_reports").fetchone()[0]
        )
        if live_count != source_count:
            raise RuntimeError(
                "Migrace ročních zpráv auditů: počet řádků se změnil před zápisem "
                f"(očekáváno {source_count}, nyní {live_count})."
            )

        connection.execute(_AUDIT_ANNUAL_REPORTS_NEW_SQL)
        for row in migrated_rows:
            connection.execute(
                """
                INSERT INTO audit_annual_reports_new (
                    id, year, audit_program_id, silne_stranky, top_priority,
                    doporuceni_specialisty, zpracoval, zpracoval_worker_id,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["year"],
                    row["audit_program_id"],
                    row["silne_stranky"] if row["silne_stranky"] is not None else "",
                    row["top_priority"] if row["top_priority"] is not None else "",
                    row["doporuceni_specialisty"]
                    if row["doporuceni_specialisty"] is not None
                    else "",
                    row["zpracoval"] if row["zpracoval"] is not None else "",
                    row["zpracoval_worker_id"],
                    row["created_at"],
                    row["updated_at"],
                ),
            )

        target_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM audit_annual_reports_new"
            ).fetchone()[0]
        )
        if target_count != source_count:
            raise RuntimeError(
                "Migrace ročních zpráv auditů: počet převedených řádků "
                f"({target_count}) neodpovídá zdroji ({source_count})."
            )

        if _AUDIT_ANNUAL_REPORTS_FAIL_AFTER == "before_drop":
            raise RuntimeError("simulated-fail:before_drop")
        connection.execute("DROP TABLE audit_annual_reports")
        if _AUDIT_ANNUAL_REPORTS_FAIL_AFTER == "after_drop":
            raise RuntimeError("simulated-fail:after_drop")
        connection.execute(
            "ALTER TABLE audit_annual_reports_new RENAME TO audit_annual_reports"
        )
        if _AUDIT_ANNUAL_REPORTS_FAIL_AFTER == "after_rename":
            raise RuntimeError("simulated-fail:after_rename")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
        reconfigure_database_engine(force=True)


def _ensure_audit_process_maturity_snapshot_table() -> None:
    columns = _table_columns("audit_process_maturity_snapshots")
    if not columns:
        from moduly.audity.modely.audit_process_maturity_snapshot import AuditProcessMaturitySnapshot

        AuditProcessMaturitySnapshot.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "note" not in columns:
        _add_column("audit_process_maturity_snapshots", "note TEXT DEFAULT '' NOT NULL")
    with _db_engine().connect() as connection:
        connection.execute(
            text("UPDATE audit_process_maturity_snapshots SET note = '' WHERE note IS NULL")
        )
        connection.commit()


def _ensure_workplace_audit_columns() -> None:
    columns = _table_columns("workplaces")
    if not columns:
        return
    additions = {
        "audit_enabled": "audit_enabled BOOLEAN DEFAULT 1 NOT NULL",
        "audit_interval_months": "audit_interval_months INTEGER DEFAULT 6 NOT NULL",
        "preferred_months_json": "preferred_months_json TEXT DEFAULT '[3,4,5,9,10,11]' NOT NULL",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("workplaces", column_sql)


def _ensure_workplace_hierarchy_columns() -> None:
    columns = _table_columns("workplaces")
    if not columns:
        return
    if "parent_id" not in columns:
        _add_column("workplaces", "parent_id INTEGER")
    if "item_type" not in columns:
        _add_column("workplaces", "item_type VARCHAR(32) DEFAULT 'operation' NOT NULL")
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                "UPDATE workplaces SET item_type = 'operation' "
                "WHERE item_type IS NULL OR TRIM(item_type) = ''"
            )
        )
        connection.commit()


def _ensure_audit_program_columns() -> None:
    columns = _table_columns("audit_programs")
    if columns and "manual_planning" not in columns:
        _add_column("audit_programs", "manual_planning BOOLEAN DEFAULT 0 NOT NULL")
    if columns and "previous_program_id" not in columns:
        _add_column("audit_programs", "previous_program_id INTEGER")


def _ensure_audit_program_final_report_table() -> None:
    from moduly.audity.modely.audit_program_final_report import AuditProgramFinalReport

    columns = _table_columns("audit_program_final_reports")
    if not columns:
        AuditProgramFinalReport.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_audit_program_workplace_columns() -> None:
    columns = _table_columns("audit_program_workplaces")
    if not columns:
        return
    if "preferred_months_json" not in columns:
        _add_column("audit_program_workplaces", "preferred_months_json TEXT DEFAULT '[]' NOT NULL")


def _ensure_audit_program_link_columns() -> None:
    columns = _table_columns("audits")
    if columns and "program_id" not in columns:
        _add_column("audits", "program_id INTEGER")
    if columns and "program_visit_id" not in columns:
        _add_column("audits", "program_visit_id INTEGER")


def _ensure_audit_columns() -> None:
    columns = _table_columns("audits")
    if not columns:
        return
    additions = {
        "number": "number VARCHAR(30) DEFAULT ''",
        "year": "year INTEGER",
        "planned_month": "planned_month INTEGER",
        "audit_date": "audit_date DATE",
        "started_at": "started_at DATE",
        "finished_at": "finished_at DATE",
        "expected_end_date": "expected_end_date DATE",
        "status": "status VARCHAR(30) DEFAULT 'Plánováno' NOT NULL",
        "audit_type": "audit_type VARCHAR(30) DEFAULT 'Řádný' NOT NULL",
        "workplace_id": "workplace_id INTEGER",
        "workplace_name": "workplace_name VARCHAR(150) DEFAULT ''",
        "title": "title VARCHAR(250) DEFAULT ''",
        "program_id": "program_id INTEGER",
        "program_visit_id": "program_visit_id INTEGER",
        "silne_stranky": "silne_stranky TEXT DEFAULT '' NOT NULL",
        "methodology_source": "methodology_source VARCHAR(30)",
        "questions_frozen_at": "questions_frozen_at DATETIME",
        "methodology_generation": "methodology_generation VARCHAR(80)",
        "changes_since_last": "changes_since_last TEXT",
        "conclusion_text": "conclusion_text TEXT",
        "lead_auditor_recommendation": "lead_auditor_recommendation TEXT",
        "lead_auditor_recommendation_results_signature": (
            "lead_auditor_recommendation_results_signature VARCHAR(64)"
        ),
        "support_snapshot_count": "support_snapshot_count INTEGER",
        "support_integrity_hash": "support_integrity_hash VARCHAR(64)",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("audits", column_sql)
    _ensure_index(
        "ix_audits_workplace_id",
        "CREATE INDEX IF NOT EXISTS ix_audits_workplace_id ON audits (workplace_id)",
    )


def _ensure_legal_requirement_columns() -> None:
    columns = _table_columns("legal_requirements")
    if not columns:
        return
    if "legal_document_id" not in columns:
        _add_column("legal_requirements", "legal_document_id INTEGER")
    if "legal_section_id" not in columns:
        _add_column("legal_requirements", "legal_section_id INTEGER")
    if "source_section_id" not in columns:
        _add_column("legal_requirements", "source_section_id INTEGER")
    if "processing_status" not in columns:
        _add_column("legal_requirements", "processing_status VARCHAR(50) DEFAULT 'new'")
    if "responsible_role_id" not in columns:
        _add_column("legal_requirements", "responsible_role_id INTEGER")
    if "responsible_role_name" not in columns:
        _add_column("legal_requirements", "responsible_role_name VARCHAR(150) DEFAULT ''")
    if "title" not in columns:
        _add_column("legal_requirements", "title VARCHAR(250) DEFAULT ''")
        _migrate_legal_requirement_titles()
    if "process_code" not in columns:
        _add_column("legal_requirements", "process_code VARCHAR(20) DEFAULT ''")
        _migrate_legal_requirement_process_codes()
    if "merged_into_requirement_id" not in columns:
        _add_column("legal_requirements", "merged_into_requirement_id INTEGER")
    if "parent_requirement_id" not in columns:
        _add_column(
            "legal_requirements",
            "parent_requirement_id INTEGER REFERENCES legal_requirements(id)",
        )
    if "process_inputs" not in columns:
        _add_column("legal_requirements", "process_inputs TEXT DEFAULT ''")
    if "process_outputs" not in columns:
        _add_column("legal_requirements", "process_outputs TEXT DEFAULT ''")
    for column_name, column_sql in {
        "regulation_number": "regulation_number VARCHAR(100) NOT NULL DEFAULT ''",
        "provision": "provision VARCHAR(200) NOT NULL DEFAULT ''",
        "area": "area VARCHAR(150) NOT NULL DEFAULT ''",
        "requirement_summary": "requirement_summary TEXT NOT NULL DEFAULT ''",
        "organization_impact": "organization_impact TEXT NOT NULL DEFAULT ''",
        "responsible_person_id": "responsible_person_id INTEGER",
        "responsible_person_name": "responsible_person_name VARCHAR(150) NOT NULL DEFAULT ''",
        "verification_periodicity": "verification_periodicity VARCHAR(50) NOT NULL DEFAULT ''",
        "last_verification_date": "last_verification_date DATE",
        "next_verification_date": "next_verification_date DATE",
        "compliance_status": "compliance_status VARCHAR(50) NOT NULL DEFAULT ''",
        "note": "note TEXT NOT NULL DEFAULT ''",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }.items():
        if column_name not in columns:
            _add_column("legal_requirements", column_sql)
    _ensure_legal_requirement_parent_index()


def _table_indexes(table_name: str) -> set[str]:
    with _db_engine().connect() as connection:
        indexes = connection.execute(text(f"PRAGMA index_list({table_name})")).fetchall()
        return {index[1] for index in indexes}


def _ensure_index(index_name: str, create_sql: str) -> None:
    with _db_engine().connect() as connection:
        connection.execute(text(create_sql))
        connection.commit()


def _ensure_legal_requirement_parent_index() -> None:
    columns = _table_columns("legal_requirements")
    if not columns or "parent_requirement_id" not in columns:
        return
    index_name = "ix_legal_requirements_parent_requirement_id"
    if index_name in _table_indexes("legal_requirements"):
        return
    _ensure_index(
        index_name,
        (
            "CREATE INDEX ix_legal_requirements_parent_requirement_id "
            "ON legal_requirements(parent_requirement_id)"
        ),
    )


def _migrate_legal_requirement_process_codes() -> None:
    from moduly.pravni_pozadavky.constants import format_process_code, parse_process_code_number

    with _db_engine().connect() as connection:
        rows = connection.execute(
            text("SELECT id, process_code FROM legal_requirements ORDER BY id"),
        ).fetchall()

        max_number = 0
        for _row_id, process_code in rows:
            number = parse_process_code_number(process_code or "")
            if number is not None:
                max_number = max(max_number, number)

        for row_id, process_code in rows:
            if (process_code or "").strip():
                continue
            max_number += 1
            connection.execute(
                text(
                    """
                    UPDATE legal_requirements
                    SET process_code = :process_code
                    WHERE id = :row_id
                    """,
                ),
                {
                    "process_code": format_process_code(max_number),
                    "row_id": row_id,
                },
            )
        connection.commit()


def _migrate_legal_requirement_titles() -> None:
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                UPDATE legal_requirements
                SET title = regulation_name
                WHERE COALESCE(title, '') = ''
                  AND COALESCE(regulation_name, '') != ''
                  AND (
                    legal_document_id IS NULL
                    OR regulation_name != COALESCE(
                      (
                        SELECT legal_documents.title
                        FROM legal_documents
                        WHERE legal_documents.id = legal_requirements.legal_document_id
                      ),
                      ''
                    )
                  )
                """,
            ),
        )
        connection.commit()


def _ensure_hazard_identifications_table() -> None:
    columns = _table_columns("hazard_identifications")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_identification import HazardIdentification

        HazardIdentification.__table__.create(bind=_db_engine(), checkfirst=True)
        return

    if "identification_number" not in columns:
        _add_column(
            "hazard_identifications",
            "identification_number VARCHAR(20) DEFAULT '' NOT NULL",
        )

    _migrate_hazard_identification_numbers()

    columns = _table_columns("hazard_identifications")
    if "title" in columns:
        _remove_hazard_identification_title_column()


def _migrate_hazard_identification_numbers() -> None:
    columns = _table_columns("hazard_identifications")
    if "identification_number" not in columns:
        return

    from datetime import datetime

    from sqlalchemy import or_, select

    from core.database.session import get_session
    from moduly.rizeni_rizik.modely.hazard_identification import HazardIdentification

    year_counters: dict[int, int] = {}
    with get_session() as session:
        for number in session.scalars(select(HazardIdentification.identification_number)):
            if not number or "-" not in number:
                continue
            try:
                year_str, suffix = number.split("-", 1)
                year = int(year_str)
                year_counters[year] = max(year_counters.get(year, 0), int(suffix))
            except ValueError:
                continue

    with get_session() as session:
        stmt = (
            select(HazardIdentification)
            .where(
                or_(
                    HazardIdentification.identification_number == "",
                    HazardIdentification.identification_number.is_(None),
                )
            )
            .order_by(HazardIdentification.created_at, HazardIdentification.id)
        )
        records = list(session.scalars(stmt))
        for record in records:
            year = record.created_at.year if record.created_at else datetime.now().year
            year_counters[year] = year_counters.get(year, 0) + 1
            record.identification_number = f"{year}-{year_counters[year]:04d}"
            session.merge(record)
        if records:
            session.commit()


def _remove_hazard_identification_title_column() -> None:
    columns = _table_columns("hazard_identifications")
    if "title" not in columns:
        return

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE hazard_identifications_new (
                    id INTEGER PRIMARY KEY,
                    identification_number VARCHAR(20) NOT NULL,
                    operation_id INTEGER,
                    operation_name VARCHAR(150) DEFAULT '',
                    workplace_id INTEGER,
                    workplace_name VARCHAR(150) DEFAULT '',
                    workplace_part_id INTEGER,
                    workplace_part_name VARCHAR(150) DEFAULT '',
                    responsible_person_id INTEGER,
                    responsible_person_name VARCHAR(150) DEFAULT '',
                    started_at DATE,
                    status VARCHAR(30) NOT NULL DEFAULT 'draft',
                    note TEXT DEFAULT '',
                    active BOOLEAN DEFAULT 1,
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO hazard_identifications_new (
                    id,
                    identification_number,
                    operation_id,
                    operation_name,
                    workplace_id,
                    workplace_name,
                    workplace_part_id,
                    workplace_part_name,
                    responsible_person_id,
                    responsible_person_name,
                    started_at,
                    status,
                    note,
                    active,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    identification_number,
                    operation_id,
                    operation_name,
                    workplace_id,
                    workplace_name,
                    workplace_part_id,
                    workplace_part_name,
                    responsible_person_id,
                    responsible_person_name,
                    started_at,
                    status,
                    note,
                    active,
                    created_at,
                    updated_at
                FROM hazard_identifications
                """
            )
        )
        connection.execute(text("DROP TABLE hazard_identifications"))
        connection.execute(
            text("ALTER TABLE hazard_identifications_new RENAME TO hazard_identifications")
        )
        connection.commit()


def _ensure_hazard_inventory_items_table() -> None:
    columns = _table_columns("hazard_inventory_items")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_inventory_item import HazardInventoryItem

        HazardInventoryItem.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "source_template_id" not in columns:
        _add_column("hazard_inventory_items", "source_template_id INTEGER")
    if "source_template_version" not in columns:
        _add_column("hazard_inventory_items", "source_template_version INTEGER")


def _migrate_drop_hazard_inventory_relations() -> None:
    """R14: odstranění evidence Souvislostí – pouze DROP tabulky, bez převodů."""
    if not _table_columns("hazard_inventory_relations"):
        return
    with _db_engine().connect() as connection:
        connection.execute(text("DROP TABLE IF EXISTS hazard_inventory_relations"))
        connection.commit()


def _ensure_hazard_events_table() -> None:
    columns = _table_columns("hazard_events")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_event import HazardEvent

        HazardEvent.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "modified" not in columns:
        _add_column("hazard_events", "modified BOOLEAN DEFAULT 0")


def _migrate_hazard_events_drop_identified_hazards() -> None:
    """R12: Událost → přímo Zdroj analýzy; odstranění tabulky identified_hazards."""
    event_columns = _table_columns("hazard_events")
    if not event_columns:
        return

    hazard_columns = _table_columns("identified_hazards")
    needs_event_rebuild = "identified_hazard_id" in event_columns or (
        "inventory_item_id" not in event_columns
    )

    if needs_event_rebuild:
        with _db_engine().connect() as connection:
            if "inventory_item_id" not in event_columns:
                connection.execute(
                    text(
                        "ALTER TABLE hazard_events "
                        "ADD COLUMN inventory_item_id INTEGER NOT NULL DEFAULT 0"
                    )
                )
                connection.commit()

            if "identified_hazard_id" in _table_columns("hazard_events") and hazard_columns:
                connection.execute(
                    text(
                        """
                        UPDATE hazard_events
                        SET inventory_item_id = (
                            SELECT identified_hazards.inventory_item_id
                            FROM identified_hazards
                            WHERE identified_hazards.id = hazard_events.identified_hazard_id
                        )
                        WHERE identified_hazard_id IS NOT NULL
                        """
                    )
                )
                connection.commit()

            connection.execute(
                text(
                    """
                    CREATE TABLE hazard_events_new (
                        id INTEGER PRIMARY KEY,
                        inventory_item_id INTEGER NOT NULL,
                        name VARCHAR(200) NOT NULL,
                        description TEXT DEFAULT '',
                        note TEXT DEFAULT '',
                        modified BOOLEAN DEFAULT 0,
                        active BOOLEAN DEFAULT 1,
                        sort_order INTEGER NOT NULL DEFAULT 0,
                        created_at DATETIME,
                        updated_at DATETIME
                    )
                    """
                )
            )
            has_modified = "modified" in event_columns
            if has_modified:
                connection.execute(
                    text(
                        """
                        INSERT INTO hazard_events_new (
                            id,
                            inventory_item_id,
                            name,
                            description,
                            note,
                            modified,
                            active,
                            sort_order,
                            created_at,
                            updated_at
                        )
                        SELECT
                            id,
                            inventory_item_id,
                            name,
                            description,
                            note,
                            COALESCE(modified, 0),
                            active,
                            sort_order,
                            created_at,
                            updated_at
                        FROM hazard_events
                        """
                    )
                )
            else:
                connection.execute(
                    text(
                        """
                        INSERT INTO hazard_events_new (
                            id,
                            inventory_item_id,
                            name,
                            description,
                            note,
                            modified,
                            active,
                            sort_order,
                            created_at,
                            updated_at
                        )
                        SELECT
                            id,
                            inventory_item_id,
                            name,
                            description,
                            note,
                            0,
                            active,
                            sort_order,
                            created_at,
                            updated_at
                        FROM hazard_events
                        """
                    )
                )
            connection.execute(text("DROP TABLE hazard_events"))
            connection.execute(
                text("ALTER TABLE hazard_events_new RENAME TO hazard_events")
            )
            connection.commit()

    # R12 rebuild historicky vynechával sloupec modified – doplnit vždy.
    event_columns = _table_columns("hazard_events")
    if event_columns and "modified" not in event_columns:
        _add_column("hazard_events", "modified BOOLEAN DEFAULT 0")

    if hazard_columns:
        with _db_engine().connect() as connection:
            connection.execute(text("DROP TABLE identified_hazards"))
            connection.commit()


def _ensure_hazard_risk_assessments_table() -> None:
    columns = _table_columns("hazard_risk_assessments")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_risk_assessment import HazardRiskAssessment

        HazardRiskAssessment.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "severity" not in columns:
        _add_column("hazard_risk_assessments", "severity VARCHAR(32) DEFAULT '' NOT NULL")
    if "assessment_status" not in columns:
        _add_column(
            "hazard_risk_assessments",
            "assessment_status VARCHAR(32) DEFAULT 'draft' NOT NULL",
        )
    if "conclusion" not in columns:
        _add_column("hazard_risk_assessments", "conclusion TEXT DEFAULT '' NOT NULL")
    if "completed_at" not in columns:
        _add_column("hazard_risk_assessments", "completed_at DATETIME")
    if "exposed_group_id" not in columns:
        _add_column("hazard_risk_assessments", "exposed_group_id INTEGER")
    if "modified" not in columns:
        _add_column("hazard_risk_assessments", "modified BOOLEAN DEFAULT 0")
    # consequence se přidává jen pro staré DB před R20c migrací
    if "consequence" not in columns and not _table_exists(
        "hazard_risk_assessment_exposed_groups",
    ):
        _add_column("hazard_risk_assessments", "consequence TEXT DEFAULT '' NOT NULL")
    _migrate_hazard_risk_assessment_exposed_group_ids()


def _ensure_hazard_risk_assessment_exposed_groups_table() -> None:
    columns = _table_columns("hazard_risk_assessment_exposed_groups")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_risk_assessment_exposed_group import (
            HazardRiskAssessmentExposedGroup,
        )

        HazardRiskAssessmentExposedGroup.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
    _ensure_index(
        "idx_hazard_risk_assessment_groups_assessment",
        """
        CREATE INDEX IF NOT EXISTS idx_hazard_risk_assessment_groups_assessment
        ON hazard_risk_assessment_exposed_groups (assessment_id)
        """,
    )


def _migrate_exposed_target_source_type_columns() -> None:
    """RISK-UX-6: source_type na vazebních tabulkách ohrožených skupin."""
    for table_name in (
        "hazard_risk_assessment_exposed_groups",
        "hazard_library_template_assessment_exposed_groups",
    ):
        columns = _table_columns(table_name)
        if not columns:
            continue
        if "source_type" not in columns:
            _add_column(
                table_name,
                "source_type VARCHAR(32) NOT NULL DEFAULT 'hazard_group'",
            )
        with _db_engine().connect() as connection:
            connection.execute(
                text(
                    f"""
                    UPDATE {table_name}
                    SET source_type = 'hazard_group'
                    WHERE source_type IS NULL OR TRIM(source_type) = ''
                    """
                ),
            )
            connection.commit()


def _migrate_hazard_risk_assessment_groups_and_drop_consequence() -> None:
    """R20c: M:N skupiny + odstranění consequence."""
    assessment_columns = _table_columns("hazard_risk_assessments")
    if not assessment_columns:
        return
    if not _table_exists("hazard_risk_assessment_exposed_groups"):
        return

    with _db_engine().connect() as connection:
        if "exposed_group_id" in assessment_columns:
            connection.execute(
                text(
                    """
                    INSERT INTO hazard_risk_assessment_exposed_groups (
                        assessment_id,
                        exposed_group_id,
                        sort_order
                    )
                    SELECT
                        a.id,
                        a.exposed_group_id,
                        1
                    FROM hazard_risk_assessments AS a
                    WHERE a.exposed_group_id IS NOT NULL
                      AND NOT EXISTS (
                          SELECT 1
                          FROM hazard_risk_assessment_exposed_groups AS g
                          WHERE g.assessment_id = a.id
                      )
                    """
                ),
            )
            connection.commit()

        if "consequence" not in assessment_columns:
            return

        connection.execute(
            text(
                """
                CREATE TABLE hazard_risk_assessments_r20c (
                    id INTEGER NOT NULL PRIMARY KEY,
                    hazard_event_id INTEGER NOT NULL,
                    exposed_group_id INTEGER,
                    exposed_group VARCHAR(200) NOT NULL DEFAULT '',
                    severity VARCHAR(32) NOT NULL DEFAULT '',
                    note TEXT DEFAULT '',
                    assessment_status VARCHAR(32) NOT NULL DEFAULT 'draft',
                    conclusion TEXT DEFAULT '',
                    completed_at DATETIME,
                    active BOOLEAN DEFAULT 1,
                    modified BOOLEAN DEFAULT 0,
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            ),
        )
        connection.execute(
            text(
                """
                INSERT INTO hazard_risk_assessments_r20c (
                    id,
                    hazard_event_id,
                    exposed_group_id,
                    exposed_group,
                    severity,
                    note,
                    assessment_status,
                    conclusion,
                    completed_at,
                    active,
                    modified,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    hazard_event_id,
                    exposed_group_id,
                    COALESCE(exposed_group, ''),
                    COALESCE(severity, ''),
                    COALESCE(note, ''),
                    COALESCE(assessment_status, 'draft'),
                    COALESCE(conclusion, ''),
                    completed_at,
                    COALESCE(active, 1),
                    COALESCE(modified, 0),
                    created_at,
                    updated_at
                FROM hazard_risk_assessments
                """
            ),
        )
        connection.execute(text("DROP TABLE hazard_risk_assessments"))
        connection.execute(
            text(
                "ALTER TABLE hazard_risk_assessments_r20c "
                "RENAME TO hazard_risk_assessments"
            ),
        )
        connection.commit()


def _ensure_exposed_groups_table() -> None:
    columns = _table_columns("exposed_groups")
    if not columns:
        from moduly.nastaveni.modely.exposed_group import ExposedGroup

        ExposedGroup.__table__.create(bind=_db_engine(), checkfirst=True)
    _seed_exposed_groups()


DEFAULT_EXPOSED_GROUPS = (
    "Zaměstnanci daného pracoviště",
    "Dodavatelé",
)


def _seed_exposed_groups() -> None:
    """Vloží výchozí položky pouze do prázdné tabulky."""
    with _db_engine().connect() as connection:
        existing_count = connection.execute(
            text("SELECT COUNT(*) FROM exposed_groups"),
        ).scalar_one()
        if existing_count:
            return

        now = datetime.now()
        for index, name in enumerate(DEFAULT_EXPOSED_GROUPS, start=1):
            connection.execute(
                text(
                    """
                    INSERT INTO exposed_groups
                        (name, note, active, sort_order, created_at, updated_at)
                    VALUES
                        (:name, '', 1, :sort_order, :created_at, :updated_at)
                    """,
                ),
                {
                    "name": name,
                    "sort_order": index,
                    "created_at": now,
                    "updated_at": now,
                },
            )
        connection.commit()


def _ensure_hazard_source_categories_table() -> None:
    columns = _table_columns("hazard_source_categories")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_source_category import HazardSourceCategory

        HazardSourceCategory.__table__.create(bind=_db_engine(), checkfirst=True)
    _seed_and_migrate_hazard_source_categories()


def _seed_and_migrate_hazard_source_categories() -> None:
    """Založí výchozí kategorie a přejmenuje legacy názvy podle kódu (UX-RISK-3)."""
    from moduly.rizeni_rizik.constants import (
        DEFAULT_HAZARD_SOURCE_CATEGORIES,
        LEGACY_HAZARD_SOURCE_CATEGORY_NAMES,
    )

    now = datetime.now()
    with _db_engine().connect() as connection:
        for code, name, description, sort_order in DEFAULT_HAZARD_SOURCE_CATEGORIES:
            existing = connection.execute(
                text(
                    """
                    SELECT id, name FROM hazard_source_categories
                    WHERE code = :code
                    """
                ),
                {"code": code},
            ).mappings().first()
            if existing is None:
                connection.execute(
                    text(
                        """
                        INSERT INTO hazard_source_categories
                            (code, name, description, sort_order, active, created_at, updated_at)
                        VALUES
                            (:code, :name, :description, :sort_order, 1, :created_at, :updated_at)
                        """
                    ),
                    {
                        "code": code,
                        "name": name,
                        "description": description,
                        "sort_order": sort_order,
                        "created_at": now,
                        "updated_at": now,
                    },
                )
                continue

            legacy_name = LEGACY_HAZARD_SOURCE_CATEGORY_NAMES.get(code, "")
            current_name = (existing["name"] or "").strip()
            if current_name == name:
                continue
            if current_name.casefold() == legacy_name.casefold():
                connection.execute(
                    text(
                        """
                        UPDATE hazard_source_categories
                        SET name = :name,
                            description = CASE
                                WHEN TRIM(COALESCE(description, '')) = '' THEN :description
                                ELSE description
                            END,
                            sort_order = :sort_order,
                            updated_at = :updated_at
                        WHERE code = :code
                        """
                    ),
                    {
                        "code": code,
                        "name": name,
                        "description": description,
                        "sort_order": sort_order,
                        "updated_at": now,
                    },
                )
        connection.commit()


def _migrate_hazard_risk_assessment_exposed_group_ids() -> None:
    columns = _table_columns("hazard_risk_assessments")
    if "exposed_group_id" not in columns:
        return

    from moduly.nastaveni.sluzby.exposed_group_service import exposed_group_service

    with _db_engine().connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT id, exposed_group
                FROM hazard_risk_assessments
                WHERE exposed_group_id IS NULL
                  AND trim(exposed_group) != ''
                """,
            ),
        ).fetchall()
        if not rows:
            return

    for row_id, group_text in rows:
        group = exposed_group_service.find_or_create_for_migration(str(group_text))
        with _db_engine().connect() as connection:
            connection.execute(
                text(
                    """
                    UPDATE hazard_risk_assessments
                    SET exposed_group_id = :group_id
                    WHERE id = :assessment_id
                    """,
                ),
                {"group_id": group.id, "assessment_id": row_id},
            )
            connection.commit()


def _ensure_hazard_existing_measures_table() -> None:
    columns = _table_columns("hazard_existing_measures")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_existing_measure import HazardExistingMeasure

        HazardExistingMeasure.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "modified" not in columns:
        _add_column("hazard_existing_measures", "modified BOOLEAN DEFAULT 0")


def _ensure_hazard_existing_measure_exposed_groups_table() -> None:
    columns = _table_columns("hazard_existing_measure_exposed_groups")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_existing_measure_exposed_group import (
            HazardExistingMeasureExposedGroup,
        )

        HazardExistingMeasureExposedGroup.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
    _ensure_index(
        "idx_hazard_existing_measure_groups_measure",
        """
        CREATE INDEX IF NOT EXISTS idx_hazard_existing_measure_groups_measure
        ON hazard_existing_measure_exposed_groups (measure_id)
        """,
    )
    _ensure_index(
        "idx_hazard_existing_measure_groups_unique",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_hazard_existing_measure_groups_unique
        ON hazard_existing_measure_exposed_groups (
            measure_id, source_type, exposed_group_id
        )
        """,
    )


def _ensure_hazard_required_measures_table() -> None:
    columns = _table_columns("hazard_required_measures")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_required_measure import HazardRequiredMeasure

        HazardRequiredMeasure.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "modified" not in columns:
        _add_column("hazard_required_measures", "modified BOOLEAN DEFAULT 0")
    if "title" not in columns:
        _add_column("hazard_required_measures", "title TEXT DEFAULT ''")
        with _db_engine().connect() as connection:
            # RISK-REVIEW-2: dřívější description = Název → title (description ponecháme)
            connection.execute(
                text(
                    "UPDATE hazard_required_measures "
                    "SET title = description "
                    "WHERE title IS NULL OR TRIM(title) = ''"
                )
            )
            connection.commit()


def _ensure_supplier_risk_tables() -> None:
    company_columns = _table_columns("supplier_risk_companies")
    if not company_columns:
        from moduly.rizeni_rizik.modely.supplier_risk import SupplierRiskCompany

        SupplierRiskCompany.__table__.create(bind=_db_engine(), checkfirst=True)
    document_columns = _table_columns("supplier_risk_documents")
    if not document_columns:
        from moduly.rizeni_rizik.modely.supplier_risk import SupplierRiskDocument

        SupplierRiskDocument.__table__.create(bind=_db_engine(), checkfirst=True)
    _add_column("supplier_risk_documents", "prepared_on DATE")
    _add_column("supplier_risk_documents", "coordination_attachment_id INTEGER")
    _ensure_index(
        "uq_supplier_risk_documents_coordination_attachment",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_supplier_risk_documents_coordination_attachment
        ON supplier_risk_documents (coordination_attachment_id)
        WHERE coordination_attachment_id IS NOT NULL
        """,
    )
    _ensure_index(
        "uq_supplier_risk_companies_ico",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_supplier_risk_companies_ico
        ON supplier_risk_companies (ico)
        WHERE ico IS NOT NULL AND TRIM(ico) <> ''
        """,
    )
    _ensure_index(
        "idx_supplier_risk_documents_company",
        """
        CREATE INDEX IF NOT EXISTS idx_supplier_risk_documents_company
        ON supplier_risk_documents (company_id)
        """,
    )


def _ensure_risk_measure_reviews_table() -> None:
    columns = _table_columns("risk_measure_reviews")
    if not columns:
        from moduly.rizeni_rizik.modely.risk_measure_review import RiskMeasureReview

        RiskMeasureReview.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_risk_measure_review_items_table() -> None:
    columns = _table_columns("risk_measure_review_items")
    if not columns:
        from moduly.rizeni_rizik.modely.risk_measure_review_item import RiskMeasureReviewItem

        RiskMeasureReviewItem.__table__.create(bind=_db_engine(), checkfirst=True)
        return

    if "compliant" not in columns:
        _add_column("risk_measure_review_items", "compliant BOOLEAN DEFAULT 0")
        with _db_engine().connect() as connection:
            connection.execute(
                text(
                    "UPDATE risk_measure_review_items "
                    "SET compliant = 1 WHERE result = 'compliant'"
                )
            )
            connection.commit()
    if "note_number" not in columns:
        _add_column("risk_measure_review_items", "note_number VARCHAR(16) DEFAULT ''")
    if "has_photo" not in columns:
        _add_column("risk_measure_review_items", "has_photo BOOLEAN DEFAULT 0")
    if "resolution" not in columns:
        _add_column(
            "risk_measure_review_items",
            "resolution VARCHAR(32) NOT NULL DEFAULT ''",
        )


def _ensure_hazard_identification_photos_table() -> None:
    columns = _table_columns("hazard_identification_photos")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_identification_photo import (
            HazardIdentificationPhoto,
        )

        HazardIdentificationPhoto.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_hazard_library_templates_table() -> None:
    columns = _table_columns("hazard_library_templates")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template import HazardLibraryTemplate

        HazardLibraryTemplate.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "source_identification_id" not in columns:
        _add_column("hazard_library_templates", "source_identification_id INTEGER")
    if "source_inventory_item_id" not in columns:
        _add_column("hazard_library_templates", "source_inventory_item_id INTEGER")
    if "category" not in columns:
        from moduly.rizeni_rizik.constants import HAZARD_INVENTORY_CATEGORY_EQUIPMENT

        _add_column(
            "hazard_library_templates",
            f"category VARCHAR(32) NOT NULL DEFAULT '{HAZARD_INVENTORY_CATEGORY_EQUIPMENT}'",
        )


def _ensure_hazard_library_template_operations_table() -> None:
    columns = _table_columns("hazard_library_template_operations")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_operation import (
            HazardLibraryTemplateOperation,
        )

        HazardLibraryTemplateOperation.__table__.create(bind=_db_engine(), checkfirst=True)
    _ensure_index(
        "idx_hazard_library_template_operations_unique",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_hazard_library_template_operations_unique
        ON hazard_library_template_operations (template_id, operation_id)
        """,
    )


def _migrate_hazard_library_template_master_catalog() -> None:
    """R17d: položka vzoru → přímo Master zdroj rizika; události navázány na template_id."""
    if _is_hazard_library_master_catalog_migration_complete():
        return

    from moduly.rizeni_rizik.constants import HAZARD_INVENTORY_CATEGORY_EQUIPMENT

    template_columns = _table_columns("hazard_library_templates")
    if not template_columns:
        return

    if "category" not in template_columns:
        _add_column(
            "hazard_library_templates",
            f"category VARCHAR(32) NOT NULL DEFAULT '{HAZARD_INVENTORY_CATEGORY_EQUIPMENT}'",
        )

    items_table_exists = _table_exists("hazard_library_template_items")
    item_to_template: dict[int, int] = {}

    if items_table_exists:
        with _db_engine().connect() as connection:
            templates = connection.execute(
                text("SELECT id FROM hazard_library_templates ORDER BY id")
            ).fetchall()

            for (template_id,) in templates:
                items = connection.execute(
                    text(
                        """
                        SELECT id, category, name, description, active
                        FROM hazard_library_template_items
                        WHERE template_id = :template_id
                        ORDER BY sort_order, id
                        """
                    ),
                    {"template_id": template_id},
                ).fetchall()

                if not items:
                    continue

                first_id, first_category, first_name, first_description, first_active = items[0]
                connection.execute(
                    text(
                        """
                        UPDATE hazard_library_templates
                        SET category = :category,
                            name = :name,
                            description = :description,
                            active = :active
                        WHERE id = :template_id
                        """
                    ),
                    {
                        "category": first_category,
                        "name": first_name,
                        "description": first_description or "",
                        "active": first_active,
                        "template_id": template_id,
                    },
                )
                item_to_template[first_id] = template_id

                for item_id, category, name, description, active in items[1:]:
                    orig = connection.execute(
                        text(
                            """
                            SELECT application_scope, version_number, note,
                                   source_identification_id, source_inventory_item_id,
                                   created_at, updated_at
                            FROM hazard_library_templates
                            WHERE id = :template_id
                            """
                        ),
                        {"template_id": template_id},
                    ).fetchone()
                    assert orig is not None

                    result = connection.execute(
                        text(
                            """
                            INSERT INTO hazard_library_templates (
                                name, category, description, application_scope,
                                version_number, active, note,
                                source_identification_id, source_inventory_item_id,
                                created_at, updated_at
                            )
                            VALUES (
                                :name, :category, :description, :scope,
                                :version, :active, :note,
                                :source_identification_id, :source_inventory_item_id,
                                :created_at, :updated_at
                            )
                            """
                        ),
                        {
                            "name": name,
                            "category": category,
                            "description": description or "",
                            "scope": orig[0],
                            "version": orig[1],
                            "active": active,
                            "note": orig[2] or "",
                            "source_identification_id": orig[3],
                            "source_inventory_item_id": orig[4],
                            "created_at": orig[5],
                            "updated_at": orig[6],
                        },
                    )
                    new_template_id = int(result.lastrowid)
                    item_to_template[item_id] = new_template_id

                    connection.execute(
                        text(
                            """
                            INSERT INTO hazard_library_template_operations (
                                template_id, operation_id
                            )
                            SELECT :new_template_id, operation_id
                            FROM hazard_library_template_operations
                            WHERE template_id = :template_id
                            """
                        ),
                        {
                            "new_template_id": new_template_id,
                            "template_id": template_id,
                        },
                    )

            connection.commit()

    _migrate_hazard_library_template_events_to_template_id(
        item_to_template,
        items_table_exists=items_table_exists,
    )

    if items_table_exists:
        with _db_engine().connect() as connection:
            connection.execute(text("DROP TABLE IF EXISTS hazard_library_template_items"))
            connection.commit()


def _migrate_hazard_library_template_events_to_template_id(
    item_to_template: dict[int, int],
    *,
    items_table_exists: bool,
) -> None:
    event_columns = _table_columns("hazard_library_template_events")
    if not event_columns:
        return

    if "template_id" in event_columns and "template_item_id" not in event_columns:
        return

    if "template_item_id" not in event_columns:
        return

    with _db_engine().connect() as connection:
        if "template_id" not in event_columns:
            connection.execute(
                text("ALTER TABLE hazard_library_template_events ADD COLUMN template_id INTEGER")
            )
            connection.commit()

        if item_to_template:
            for item_id, template_id in item_to_template.items():
                connection.execute(
                    text(
                        """
                        UPDATE hazard_library_template_events
                        SET template_id = :template_id
                        WHERE template_item_id = :item_id
                          AND template_id IS NULL
                        """
                    ),
                    {"template_id": template_id, "item_id": item_id},
                )
        elif items_table_exists:
            connection.execute(
                text(
                    """
                    UPDATE hazard_library_template_events
                    SET template_id = (
                        SELECT template_id
                        FROM hazard_library_template_items
                        WHERE hazard_library_template_items.id =
                            hazard_library_template_events.template_item_id
                    )
                    WHERE template_id IS NULL
                    """
                )
            )

        unresolved = connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM hazard_library_template_events
                WHERE template_id IS NULL
                """
            )
        ).scalar()
        if unresolved:
            connection.commit()
            return

        connection.execute(
            text(
                """
                CREATE TABLE hazard_library_template_events_new (
                    id INTEGER PRIMARY KEY,
                    template_id INTEGER NOT NULL,
                    name VARCHAR(200) NOT NULL,
                    description TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    active BOOLEAN DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO hazard_library_template_events_new (
                    id, template_id, name, description, note, active,
                    sort_order, created_at, updated_at
                )
                SELECT
                    id, template_id, name, description, note, active,
                    sort_order, created_at, updated_at
                FROM hazard_library_template_events
                WHERE template_id IS NOT NULL
                """
            )
        )
        connection.execute(text("DROP TABLE hazard_library_template_events"))
        connection.execute(
            text(
                "ALTER TABLE hazard_library_template_events_new "
                "RENAME TO hazard_library_template_events"
            )
        )
        connection.commit()


def _ensure_hazard_library_template_events_table() -> None:
    columns = _table_columns("hazard_library_template_events")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_event import (
            HazardLibraryTemplateEvent,
        )

        HazardLibraryTemplateEvent.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_hazard_library_template_assessments_table() -> None:
    columns = _table_columns("hazard_library_template_assessments")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_assessment import (
            HazardLibraryTemplateAssessment,
        )

        HazardLibraryTemplateAssessment.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_hazard_library_template_assessment_exposed_groups_table() -> None:
    columns = _table_columns("hazard_library_template_assessment_exposed_groups")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_assessment_exposed_group import (
            HazardLibraryTemplateAssessmentExposedGroup,
        )

        HazardLibraryTemplateAssessmentExposedGroup.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
    _ensure_index(
        "idx_hl_template_assessment_groups_assessment",
        """
        CREATE INDEX IF NOT EXISTS idx_hl_template_assessment_groups_assessment
        ON hazard_library_template_assessment_exposed_groups (assessment_id)
        """,
    )


def _migrate_hazard_library_template_assessment_groups_and_drop_consequence() -> None:
    """R20c: M:N skupiny katalogových posouzení + odstranění consequence."""
    columns = _table_columns("hazard_library_template_assessments")
    if not columns:
        return
    if not _table_exists("hazard_library_template_assessment_exposed_groups"):
        return

    with _db_engine().connect() as connection:
        if "exposed_group_id" in columns:
            connection.execute(
                text(
                    """
                    INSERT INTO hazard_library_template_assessment_exposed_groups (
                        assessment_id,
                        exposed_group_id,
                        sort_order
                    )
                    SELECT
                        a.id,
                        a.exposed_group_id,
                        1
                    FROM hazard_library_template_assessments AS a
                    WHERE a.exposed_group_id IS NOT NULL
                      AND NOT EXISTS (
                          SELECT 1
                          FROM hazard_library_template_assessment_exposed_groups AS g
                          WHERE g.assessment_id = a.id
                      )
                    """
                ),
            )
            connection.commit()

        if "consequence" not in columns:
            return

        # Nullable exposed_group_id
        create_sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = 'hazard_library_template_assessments'"
            ),
        ).scalar()
        normalized = " ".join(str(create_sql or "").upper().split())
        needs_rebuild = (
            "CONSEQUENCE" in normalized
            or "EXPOSED_GROUP_ID INTEGER NOT NULL" in normalized
        )
        if not needs_rebuild:
            return

        connection.execute(
            text(
                """
                CREATE TABLE hazard_library_template_assessments_r20c (
                    id INTEGER NOT NULL PRIMARY KEY,
                    template_event_id INTEGER NOT NULL,
                    exposed_group_id INTEGER,
                    severity VARCHAR(32) NOT NULL DEFAULT '',
                    conclusion TEXT DEFAULT '',
                    note TEXT DEFAULT '',
                    active BOOLEAN DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            ),
        )
        connection.execute(
            text(
                """
                INSERT INTO hazard_library_template_assessments_r20c (
                    id,
                    template_event_id,
                    exposed_group_id,
                    severity,
                    conclusion,
                    note,
                    active,
                    sort_order,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    template_event_id,
                    exposed_group_id,
                    COALESCE(severity, ''),
                    COALESCE(conclusion, ''),
                    COALESCE(note, ''),
                    COALESCE(active, 1),
                    COALESCE(sort_order, 0),
                    created_at,
                    updated_at
                FROM hazard_library_template_assessments
                """
            ),
        )
        connection.execute(text("DROP TABLE hazard_library_template_assessments"))
        connection.execute(
            text(
                "ALTER TABLE hazard_library_template_assessments_r20c "
                "RENAME TO hazard_library_template_assessments"
            ),
        )
        connection.commit()


def _ensure_hazard_library_template_measures_tables() -> None:
    existing_columns = _table_columns("hazard_library_template_existing_measures")
    if not existing_columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_measure import (
            HazardLibraryTemplateExistingMeasure,
        )

        HazardLibraryTemplateExistingMeasure.__table__.create(bind=_db_engine(), checkfirst=True)

    required_columns = _table_columns("hazard_library_template_required_measures")
    if not required_columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_measure import (
            HazardLibraryTemplateRequiredMeasure,
        )

        HazardLibraryTemplateRequiredMeasure.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_hazard_library_template_existing_measure_exposed_groups_table() -> None:
    columns = _table_columns("hazard_library_template_existing_measure_exposed_groups")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_existing_measure_exposed_group import (
            HazardLibraryTemplateExistingMeasureExposedGroup,
        )

        HazardLibraryTemplateExistingMeasureExposedGroup.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
    _ensure_index(
        "idx_hazard_library_existing_measure_groups_measure",
        """
        CREATE INDEX IF NOT EXISTS idx_hazard_library_existing_measure_groups_measure
        ON hazard_library_template_existing_measure_exposed_groups (measure_id)
        """,
    )
    _ensure_index(
        "idx_hazard_library_existing_measure_groups_unique",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_hazard_library_existing_measure_groups_unique
        ON hazard_library_template_existing_measure_exposed_groups (
            measure_id, source_type, exposed_group_id
        )
        """,
    )


EXISTING_MEASURE_RELEVANCE_MIGRATION = "existing_measure_relevance_v1"
REPORTING_CZECH_WORKDAY_MIGRATION = "accident_reporting_czech_workdays_4_3_1"
VERIFY_KIND_SHORT_DPN_MIGRATION = "verify_kind_short_dpn_completion_4_3_1"


def _ensure_data_migration_flags_table() -> None:
    if _table_exists("data_migration_flags"):
        return
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE IF NOT EXISTS data_migration_flags (
                    name VARCHAR(100) NOT NULL PRIMARY KEY,
                    applied_at DATETIME NOT NULL
                )
                """
            )
        )
        connection.commit()


def _data_migration_applied(name: str) -> bool:
    _ensure_data_migration_flags_table()
    with _db_engine().connect() as connection:
        row = connection.execute(
            text("SELECT 1 FROM data_migration_flags WHERE name = :name"),
            {"name": name},
        ).fetchone()
    return row is not None


def _mark_data_migration_applied(name: str) -> None:
    _ensure_data_migration_flags_table()
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                INSERT OR IGNORE INTO data_migration_flags (name, applied_at)
                VALUES (:name, :applied_at)
                """
            ),
            {"name": name, "applied_at": datetime.now()},
        )
        connection.commit()


def run_kniha_urazu_release_4_3_1_updates() -> None:
    """Spustí jednorázové kroky 4.3.1 až po úspěšném dokončení migrace schématu.

    Volá se z konce startu. Když migrace schématu selže, sem se řízení nedostane.
    U existujících dat nejdřív vznikne ověřená úplná záloha. Když se ji nepodaří
    vytvořit nebo ověřit, kroky se nespustí a příznaky se nezapíší. Nová databáze
    bez historických dat se nezálohuje. Kroky samy nic neopakují, jakmile
    mají zapsaný příznak. Evidence aktualizací se zapne až vlastním příznakem
    po své ověřené záloze. Řízené selhání tohoto převodu aplikaci nezastaví
    a původní evidenci ponechá.
    """
    from core.database.release_4_3_1_update_backup import (
        ensure_release_4_3_1_update_backup,
    )

    ensure_release_4_3_1_update_backup()
    _run_reporting_czech_workday_refresh_once()
    _run_verify_kind_short_dpn_completion_once()
    _synchronizovat_ukoly_overeni_druhu_pri_startu()
    _aktivovat_evidenci_aktualizaci_zaznamu()
    _aktivovat_migraci_pece_a_navratu()
    _aktivovat_migraci_nemocenskeho()


def _aktivovat_evidenci_aktualizaci_zaznamu() -> None:
    """Dokončí převod historie. Příznak migrace je jediný spínač nové evidence."""
    import logging

    from moduly.kniha_urazu.sluzby.accident_record_version_migration import (
        MigraceVerziChyba,
        migrovat_historii_verzi_zaznamu,
    )

    try:
        migrovat_historii_verzi_zaznamu()
    except MigraceVerziChyba:
        logging.getLogger(__name__).exception(
            "Migrace evidence aktualizací záznamů se nezdařila. "
            "Původní evidence zůstává v platnosti."
        )


def _aktivovat_migraci_pece_a_navratu() -> None:
    """Přenese vyplněnou péči. Příznak je v téže transakci jako zápis."""
    import logging

    from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
        MigracePeceChyba,
        migrovat_peci_a_navraty,
    )

    try:
        migrovat_peci_a_navraty()
    except MigracePeceChyba:
        logging.getLogger(__name__).exception(
            "Migrace péče a návratu po DPN se nezdařila. "
            "Původní JSON zůstává beze změny."
        )


def _aktivovat_migraci_nemocenskeho() -> None:
    """Přenese jednoznačné podklady k nemocenskému. JSON nemění."""
    import logging

    from moduly.kniha_urazu.sluzby.accident_dpn_nemocenske_evidence import (
        MigraceNemocenskehoChyba,
        migrovat_odeslani_nemocenskeho,
    )

    try:
        migrovat_odeslani_nemocenskeho()
    except MigraceNemocenskehoChyba:
        logging.getLogger(__name__).exception(
            "Migrace podkladů k nemocenskému se nezdařila. "
            "Původní JSON zůstává beze změny."
        )


def _run_verify_kind_short_dpn_completion_once() -> int:
    """Jednou při startu dokončí aktivní úkol ověření druhu u prokazatelně krátké DPN.

    Dokončené a zrušené úkoly se neotevírají. Opakovaný start už flag najde.
    Samotné dokončení je idempotentní a druh úrazu ani data DPN nemění.
    """
    if _data_migration_applied(VERIFY_KIND_SHORT_DPN_MIGRATION):
        return 0
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    updated = accident_service.complete_active_verify_tasks_for_confirmed_short_dpn()
    _mark_data_migration_applied(VERIFY_KIND_SHORT_DPN_MIGRATION)
    return updated


def _synchronizovat_ukoly_overeni_druhu_pri_startu() -> int:
    """Při každém startu porovná uložená období s rozhodným dnem.

    Jednorázový příznak se nepoužívá: probíhající DPN nebo hospitalizace
    může hranici překročit až dalším dnem. Druh úrazu ani uzavření nemění.
    """
    from moduly.kniha_urazu.sluzby.accident_service import accident_service

    return accident_service.synchronizovat_ukoly_overeni_druhu()


def _run_reporting_czech_workday_refresh_once() -> int:
    """Jednou při startu posune termíny aktivních úkolů ohlášení a záznamu.

    Opakovaný start už flag najde a nic nezapisuje. Samotný přepočet je
    idempotentní: stejný termín podruhé nemění a úkol nezdvojuje.
    """
    if _data_migration_applied(REPORTING_CZECH_WORKDAY_MIGRATION):
        return 0
    from moduly.kniha_urazu.sluzby.accident_reporting_task_service import (
        accident_reporting_task_service,
    )

    updated = accident_reporting_task_service.refresh_active_reporting_deadlines()
    _mark_data_migration_applied(REPORTING_CZECH_WORKDAY_MIGRATION)
    return updated


def _run_existing_measure_relevance_backfill_once() -> dict[str, int]:
    """Jednorázová migrace – prázdná relevance po odebrání skupiny se znovu nedoplňuje."""
    if _data_migration_applied(EXISTING_MEASURE_RELEVANCE_MIGRATION):
        LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL["instance"] = 0
        LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL["catalog"] = 0
        return dict(LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL)
    counts = _backfill_existing_measure_relevance()
    _mark_data_migration_applied(EXISTING_MEASURE_RELEVANCE_MIGRATION)
    return counts


def _backfill_existing_measure_relevance() -> dict[str, int]:
    """Doplní relevanci zásad na všechny skupiny posouzení. Idempotentní.

    Zásada bez jakékoli vazby dostane všechny aktuální skupiny/role
    nadřazeného posouzení. Zásada, která už vazby má, se nemění.
    """
    instance_count = 0
    catalog_count = 0
    if _table_exists("hazard_existing_measures") and _table_exists(
        "hazard_existing_measure_exposed_groups"
    ):
        with _db_engine().connect() as connection:
            result = connection.execute(
                text(
                    """
                    INSERT INTO hazard_existing_measure_exposed_groups (
                        measure_id,
                        exposed_group_id,
                        source_type,
                        sort_order
                    )
                    SELECT
                        m.id,
                        g.exposed_group_id,
                        COALESCE(NULLIF(TRIM(g.source_type), ''), 'hazard_group'),
                        g.sort_order
                    FROM hazard_existing_measures AS m
                    JOIN hazard_risk_assessment_exposed_groups AS g
                      ON g.assessment_id = m.hazard_risk_assessment_id
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM hazard_existing_measure_exposed_groups AS r
                        WHERE r.measure_id = m.id
                    )
                    """
                )
            )
            instance_count = int(result.rowcount or 0)
            connection.commit()

    if _table_exists("hazard_library_template_existing_measures") and _table_exists(
        "hazard_library_template_existing_measure_exposed_groups"
    ):
        with _db_engine().connect() as connection:
            result = connection.execute(
                text(
                    """
                    INSERT INTO hazard_library_template_existing_measure_exposed_groups (
                        measure_id,
                        exposed_group_id,
                        source_type,
                        sort_order
                    )
                    SELECT
                        m.id,
                        g.exposed_group_id,
                        COALESCE(NULLIF(TRIM(g.source_type), ''), 'hazard_group'),
                        g.sort_order
                    FROM hazard_library_template_existing_measures AS m
                    JOIN hazard_library_template_assessment_exposed_groups AS g
                      ON g.assessment_id = m.template_assessment_id
                    WHERE NOT EXISTS (
                        SELECT 1
                        FROM hazard_library_template_existing_measure_exposed_groups AS r
                        WHERE r.measure_id = m.id
                    )
                    """
                )
            )
            catalog_count = int(result.rowcount or 0)
            connection.commit()

    LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL["instance"] = instance_count
    LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL["catalog"] = catalog_count
    return dict(LAST_EXISTING_MEASURE_RELEVANCE_BACKFILL)


def _ensure_hazard_library_template_revisions_table() -> None:
    columns = _table_columns("hazard_library_template_revisions")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_revision import (
            HazardLibraryTemplateRevision,
        )

        HazardLibraryTemplateRevision.__table__.create(bind=_db_engine(), checkfirst=True)
    _ensure_index(
        "idx_hazard_library_template_revisions_unique",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_hazard_library_template_revisions_unique
        ON hazard_library_template_revisions (template_id, revision_number)
        """,
    )


def _ensure_professions_tables() -> None:
    profession_columns = _table_columns("professions")
    if not profession_columns:
        from moduly.rizeni_rizik.modely.profession import Profession

        Profession.__table__.create(bind=_db_engine(), checkfirst=True)

    link_columns = _table_columns("profession_exposed_groups")
    if not link_columns:
        from moduly.rizeni_rizik.modely.profession_exposed_group import (
            ProfessionExposedGroup,
        )

        ProfessionExposedGroup.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_profession_exposed_groups_profession",
        """
        CREATE INDEX IF NOT EXISTS idx_profession_exposed_groups_profession
        ON profession_exposed_groups (profession_id)
        """,
    )
    _ensure_index(
        "idx_profession_exposed_groups_group",
        """
        CREATE INDEX IF NOT EXISTS idx_profession_exposed_groups_group
        ON profession_exposed_groups (exposed_group_id)
        """,
    )


def _ensure_pravidla_bezpecne_prace_editions_tables() -> None:
    edition_columns = _table_columns("pravidla_bezpecne_prace_editions")
    if not edition_columns:
        from moduly.rizeni_rizik.modely.pravidla_bezpecne_prace_edition import (
            PravidlaBezpecnePraceEdition,
            PravidlaBezpecnePraceEditionRule,
        )

        PravidlaBezpecnePraceEdition.__table__.create(bind=_db_engine(), checkfirst=True)
        PravidlaBezpecnePraceEditionRule.__table__.create(bind=_db_engine(), checkfirst=True)
    elif "profession_id" not in edition_columns:
        _add_column("pravidla_bezpecne_prace_editions", "profession_id INTEGER")

    rule_columns = _table_columns("pravidla_bezpecne_prace_edition_rules")
    if not rule_columns:
        from moduly.rizeni_rizik.modely.pravidla_bezpecne_prace_edition import (
            PravidlaBezpecnePraceEditionRule,
        )

        PravidlaBezpecnePraceEditionRule.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_pbp_editions_scope_issued",
        """
        CREATE INDEX IF NOT EXISTS idx_pbp_editions_scope_issued
        ON pravidla_bezpecne_prace_editions (
            endangered_group_id,
            operation_id,
            workplace_id,
            workplace_part_id,
            issued_at
        )
        """,
    )
    _ensure_index(
        "idx_pbp_editions_profession_scope_issued",
        """
        CREATE INDEX IF NOT EXISTS idx_pbp_editions_profession_scope_issued
        ON pravidla_bezpecne_prace_editions (
            profession_id,
            operation_id,
            workplace_id,
            workplace_part_id,
            issued_at
        )
        """,
    )


def _ensure_pbp_validation_approvals_table() -> None:
    columns = _table_columns("pbp_validation_approvals")
    if not columns:
        from moduly.rizeni_rizik.modely.pbp_validation_approval import (
            PbpValidationApproval,
        )

        PbpValidationApproval.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_pbp_validation_approvals_measure",
        """
        CREATE INDEX IF NOT EXISTS idx_pbp_validation_approvals_measure
        ON pbp_validation_approvals (measure_id)
        """,
    )


def _ensure_bozp_coordinations_table() -> None:
    columns = _table_columns("bozp_coordinations")
    if not columns:
        from moduly.koordinace_bozp.modely.bozp_coordination import BozpCoordination

        BozpCoordination.__table__.create(bind=_db_engine(), checkfirst=True)
        columns = _table_columns("bozp_coordinations")

    if "valid_from" not in columns:
        _add_column("bozp_coordinations", "valid_from DATE")
    if "valid_to" not in columns:
        _add_column("bozp_coordinations", "valid_to DATE")
    if "emergency_reporting" not in columns:
        _add_column("bozp_coordinations", "emergency_reporting TEXT DEFAULT ''")
    if "accident_reporting" not in columns:
        _add_column("bozp_coordinations", "accident_reporting TEXT DEFAULT ''")
    if "fire_reporting" not in columns:
        _add_column("bozp_coordinations", "fire_reporting TEXT DEFAULT ''")
    if "evacuation_instructions" not in columns:
        _add_column(
            "bozp_coordinations",
            "evacuation_instructions TEXT DEFAULT ''",
        )
    if "work_intent_information_text" not in columns:
        _add_column(
            "bozp_coordinations",
            "work_intent_information_text TEXT DEFAULT ''",
        )
    if "ppe_text" not in columns:
        _add_column("bozp_coordinations", "ppe_text TEXT DEFAULT ''")
    if "workplace_handover_text" not in columns:
        _add_column(
            "bozp_coordinations",
            "workplace_handover_text TEXT DEFAULT ''",
        )
    if "final_provisions_text" not in columns:
        _add_column(
            "bozp_coordinations",
            "final_provisions_text TEXT DEFAULT ''",
        )
    if "ready_at" not in columns:
        _add_column("bozp_coordinations", "ready_at DATETIME")
    if "issued_at" not in columns:
        _add_column("bozp_coordinations", "issued_at DATETIME")
    if "completed_at" not in columns:
        _add_column("bozp_coordinations", "completed_at DATETIME")
    if "archived_at" not in columns:
        _add_column("bozp_coordinations", "archived_at DATETIME")

    # COORDINATION-UX-1: mapování legacy stavů na Rozpracováno / Uzavřeno.
    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                UPDATE bozp_coordinations
                SET status = 'draft'
                WHERE lower(trim(coalesce(status, ''))) IN (
                    'draft', 'in_progress', ''
                )
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE bozp_coordinations
                SET status = 'closed'
                WHERE lower(trim(coalesce(status, ''))) IN (
                    'ready', 'prepared', 'active',
                    'issued', 'published',
                    'completed', 'done',
                    'archived', 'closed'
                )
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE bozp_coordinations
                SET status = 'draft'
                WHERE lower(trim(coalesce(status, ''))) NOT IN (
                    'draft', 'closed'
                )
                """
            )
        )
        connection.commit()

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                UPDATE bozp_coordinations
                SET valid_from = meeting_date
                WHERE valid_from IS NULL
                """
            )
        )
        connection.execute(
            text(
                """
                UPDATE bozp_coordinations
                SET valid_to = date(meeting_date, '+1 year')
                WHERE valid_to IS NULL
                """
            )
        )
        connection.commit()

    _ensure_index(
        "idx_bozp_coordinations_number",
        """
        CREATE INDEX IF NOT EXISTS idx_bozp_coordinations_number
        ON bozp_coordinations (coordination_number)
        """,
    )
    _ensure_index(
        "idx_bozp_coordinations_meeting_date",
        """
        CREATE INDEX IF NOT EXISTS idx_bozp_coordinations_meeting_date
        ON bozp_coordinations (meeting_date)
        """,
    )
    _ensure_index(
        "idx_bozp_coordinations_valid_to",
        """
        CREATE INDEX IF NOT EXISTS idx_bozp_coordinations_valid_to
        ON bozp_coordinations (valid_to)
        """,
    )

    employer_columns = _table_columns("coordination_employers")
    if not employer_columns:
        from moduly.koordinace_bozp.modely.coordination_employer import (
            CoordinationEmployer,
        )

        CoordinationEmployer.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_employers_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_employers_coordination
        ON coordination_employers (coordination_id)
        """,
    )

    participant_columns = _table_columns("coordination_participants")
    if not participant_columns:
        from moduly.koordinace_bozp.modely.coordination_participant import (
            CoordinationParticipant,
        )

        CoordinationParticipant.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_participants_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_participants_employer
        ON coordination_participants (coordination_employer_id)
        """,
    )

    coordinator_columns = _table_columns("coordination_coordinators")
    if not coordinator_columns:
        from moduly.koordinace_bozp.modely.coordination_coordinator import (
            CoordinationCoordinator,
        )

        CoordinationCoordinator.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        _migrate_coordination_coordinators_snapshot_ux_coord_2()

    _ensure_index(
        "idx_coordination_coordinators_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_coordinators_coordination
        ON coordination_coordinators (coordination_id)
        """,
    )

    workplace_link_columns = _table_columns("coordination_workplaces")
    if not workplace_link_columns:
        from moduly.koordinace_bozp.modely.coordination_workplace import (
            CoordinationWorkplace,
        )

        CoordinationWorkplace.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_workplaces_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_workplaces_coordination
        ON coordination_workplaces (coordination_id)
        """,
    )

    activity_columns = _table_columns("coordination_employer_activities")
    if not activity_columns:
        from moduly.koordinace_bozp.modely.coordination_employer_activity import (
            CoordinationEmployerActivity,
        )

        CoordinationEmployerActivity.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_employer_activities_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_employer_activities_employer
        ON coordination_employer_activities (coordination_employer_id)
        """,
    )
    _ensure_index(
        "idx_coordination_employer_activities_workplace",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_employer_activities_workplace
        ON coordination_employer_activities (coordination_workplace_id)
        """,
    )

    measure_columns = _table_columns("coordination_measures")
    if not measure_columns:
        from moduly.koordinace_bozp.modely.coordination_measure import (
            CoordinationMeasure,
        )

        CoordinationMeasure.__table__.create(bind=_db_engine(), checkfirst=True)
        measure_columns = _table_columns("coordination_measures")
    if measure_columns and "template_code" not in measure_columns:
        _add_column("coordination_measures", "template_code VARCHAR(64)")

    _ensure_index(
        "idx_coordination_measures_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_measures_coordination
        ON coordination_measures (coordination_id)
        """,
    )
    _ensure_index(
        "idx_coordination_measures_template",
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_coordination_measures_template
        ON coordination_measures (coordination_id, template_code)
        WHERE template_code IS NOT NULL AND template_code != ''
        """,
    )

    contact_columns = _table_columns("coordination_contacts")
    if not contact_columns:
        from moduly.koordinace_bozp.modely.coordination_contact import (
            CoordinationContact,
        )

        CoordinationContact.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        _migrate_coordination_contacts_employer_ux_coord_12d()

    _ensure_index(
        "idx_coordination_contacts_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_contacts_coordination
        ON coordination_contacts (coordination_id)
        """,
    )
    _ensure_index(
        "idx_coordination_contacts_participant",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_contacts_participant
        ON coordination_contacts (participant_id)
        """,
    )
    _ensure_index(
        "idx_coordination_contacts_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_contacts_employer
        ON coordination_contacts (employer_id)
        """,
    )

    risk_submission_columns = _table_columns("coordination_employer_risk_submissions")
    if not risk_submission_columns:
        from moduly.koordinace_bozp.modely.coordination_employer_risk_submission import (
            CoordinationEmployerRiskSubmission,
            CoordinationRiskSubmissionHistory,
        )

        CoordinationEmployerRiskSubmission.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
        CoordinationRiskSubmissionHistory.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
    else:
        _migrate_coordination_risk_submissions_ux_coord_13()

    history_columns = _table_columns("coordination_risk_submission_history")
    if not history_columns:
        from moduly.koordinace_bozp.modely.coordination_employer_risk_submission import (
            CoordinationRiskSubmissionHistory,
        )

        CoordinationRiskSubmissionHistory.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )

    _ensure_index(
        "idx_coordination_employer_risk_submissions_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_employer_risk_submissions_employer
        ON coordination_employer_risk_submissions (coordination_employer_id)
        """,
    )
    _ensure_index(
        "idx_coordination_risk_submission_history_submission",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_risk_submission_history_submission
        ON coordination_risk_submission_history (submission_id)
        """,
    )

    receipt_columns = _table_columns("coordination_risk_receipts")
    if not receipt_columns:
        from moduly.koordinace_bozp.modely.coordination_risk_receipt import (
            CoordinationRiskReceipt,
            CoordinationRiskReceiptHistory,
        )

        CoordinationRiskReceipt.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )
        CoordinationRiskReceiptHistory.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )

    history_receipt_columns = _table_columns("coordination_risk_receipt_history")
    if not history_receipt_columns:
        from moduly.koordinace_bozp.modely.coordination_risk_receipt import (
            CoordinationRiskReceiptHistory,
        )

        CoordinationRiskReceiptHistory.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )

    _ensure_index(
        "idx_coordination_risk_receipts_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_risk_receipts_employer
        ON coordination_risk_receipts (coordination_employer_id)
        """,
    )
    _ensure_index(
        "idx_coordination_risk_receipt_history_receipt",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_risk_receipt_history_receipt
        ON coordination_risk_receipt_history (receipt_id)
        """,
    )

    attachment_columns = _table_columns("coordination_attachments")
    if not attachment_columns:
        from moduly.koordinace_bozp.modely.coordination_attachment import (
            CoordinationAttachment,
        )

        CoordinationAttachment.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_attachments_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_attachments_coordination
        ON coordination_attachments (coordination_id)
        """,
    )
    _ensure_index(
        "idx_coordination_attachments_employer",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_attachments_employer
        ON coordination_attachments (coordination_employer_id)
        """,
    )

    link_columns = _table_columns("coordination_supplier_risk_links")
    if not link_columns:
        from moduly.koordinace_bozp.modely.coordination_supplier_risk_link import (
            CoordinationSupplierRiskLink,
        )

        CoordinationSupplierRiskLink.__table__.create(
            bind=_db_engine(),
            checkfirst=True,
        )

    pbp_revision_columns = _table_columns("coordination_pbp_revisions")
    if not pbp_revision_columns:
        from moduly.koordinace_bozp.modely.coordination_pbp_revision import (
            CoordinationPbpRevision,
        )

        CoordinationPbpRevision.__table__.create(bind=_db_engine(), checkfirst=True)

    _ensure_index(
        "idx_coordination_pbp_revisions_coordination",
        """
        CREATE INDEX IF NOT EXISTS idx_coordination_pbp_revisions_coordination
        ON coordination_pbp_revisions (coordination_id)
        """,
    )


def _ensure_hazard_library_template_legal_links_table() -> None:
    columns = _table_columns("hazard_library_template_legal_links")
    if not columns:
        from moduly.rizeni_rizik.modely.hazard_library_template_legal_link import (
            HazardLibraryTemplateLegalLink,
        )

        HazardLibraryTemplateLegalLink.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        if "legal_document_id" not in columns:
            _add_column(
                "hazard_library_template_legal_links",
                "legal_document_id INTEGER",
            )
        _migrate_rebuild_hazard_library_template_legal_links_nullable()
        _migrate_hazard_library_template_legal_links_to_documents()
    _ensure_index(
        "idx_hazard_library_template_legal_links_template",
        """
        CREATE INDEX IF NOT EXISTS idx_hazard_library_template_legal_links_template
        ON hazard_library_template_legal_links (template_id)
        """,
    )
    _ensure_index(
        "idx_hazard_library_template_legal_links_document",
        """
        CREATE INDEX IF NOT EXISTS idx_hazard_library_template_legal_links_document
        ON hazard_library_template_legal_links (legal_document_id)
        """,
    )


def _migrate_coordination_risk_submissions_ux_coord_13() -> None:
    """UX-COORD-13: stavy předání, nová pole a remap starých způsobů."""
    columns = _table_columns("coordination_employer_risk_submissions")
    if not columns:
        return
    if "expected_email" not in columns:
        _add_column(
            "coordination_employer_risk_submissions",
            "expected_email VARCHAR(150) DEFAULT ''",
        )
    if "risks_text" not in columns:
        _add_column(
            "coordination_employer_risk_submissions",
            "risks_text TEXT DEFAULT ''",
        )
    if "task_id" not in columns:
        _add_column(
            "coordination_employer_risk_submissions",
            "task_id INTEGER",
        )

    # Remap legacy technical methods → process statuses.
    remap = {
        "not_submitted": "will_send_email",
        "attachment": "stated_at_meeting",
        "email": "email_before_meeting",
        "paper": "will_submit_paper",
        "data_box": "submitted_earlier",
        "other": "submitted_earlier",
    }
    with _db_engine().connect() as connection:
        for old, new in remap.items():
            connection.execute(
                text(
                    """
                    UPDATE coordination_employer_risk_submissions
                    SET submission_method = :new
                    WHERE submission_method = :old
                    """
                ),
                {"old": old, "new": new},
            )
        connection.commit()


def _migrate_coordination_contacts_employer_ux_coord_12d() -> None:
    """UX-COORD-12d: vazba kontaktu na zaměstnavatele + snapshot názvu."""
    columns = _table_columns("coordination_contacts")
    if not columns:
        return
    if "employer_id" not in columns:
        _add_column(
            "coordination_contacts",
            "employer_id INTEGER",
        )
    if "employer_name" not in columns:
        _add_column(
            "coordination_contacts",
            "employer_name VARCHAR(250) DEFAULT ''",
        )


def _migrate_coordination_coordinators_snapshot_ux_coord_2() -> None:
    """UX-COORD-2: snapshot údajů koordinátora + nullable participant/employer."""
    columns = _table_columns("coordination_coordinators")
    if not columns:
        return

    if "full_name" not in columns:
        _add_column(
            "coordination_coordinators",
            "full_name VARCHAR(250) DEFAULT ''",
        )
    if "employer_name" not in columns:
        _add_column(
            "coordination_coordinators",
            "employer_name VARCHAR(250) DEFAULT ''",
        )
    if "role" not in columns:
        _add_column(
            "coordination_coordinators",
            "role VARCHAR(150) DEFAULT ''",
        )
    if "phone" not in columns:
        _add_column(
            "coordination_coordinators",
            "phone VARCHAR(50) DEFAULT ''",
        )
    if "email" not in columns:
        _add_column(
            "coordination_coordinators",
            "email VARCHAR(150) DEFAULT ''",
        )

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                UPDATE coordination_coordinators
                SET
                    full_name = COALESCE(
                        NULLIF(TRIM(full_name), ''),
                        (
                            SELECT COALESCE(p.full_name, '')
                            FROM coordination_participants p
                            WHERE p.id = coordination_coordinators.participant_id
                        ),
                        ''
                    ),
                    role = COALESCE(
                        NULLIF(TRIM(role), ''),
                        (
                            SELECT COALESCE(p.role, '')
                            FROM coordination_participants p
                            WHERE p.id = coordination_coordinators.participant_id
                        ),
                        ''
                    ),
                    phone = COALESCE(
                        NULLIF(TRIM(phone), ''),
                        (
                            SELECT COALESCE(p.phone, '')
                            FROM coordination_participants p
                            WHERE p.id = coordination_coordinators.participant_id
                        ),
                        ''
                    ),
                    email = COALESCE(
                        NULLIF(TRIM(email), ''),
                        (
                            SELECT COALESCE(p.email, '')
                            FROM coordination_participants p
                            WHERE p.id = coordination_coordinators.participant_id
                        ),
                        ''
                    ),
                    employer_name = COALESCE(
                        NULLIF(TRIM(employer_name), ''),
                        (
                            SELECT COALESCE(e.company_name, '')
                            FROM coordination_employers e
                            WHERE e.id = coordination_coordinators.employer_id
                        ),
                        ''
                    )
                WHERE
                    participant_id IS NOT NULL
                    OR employer_id IS NOT NULL
                """
            ),
        )
        connection.commit()

        create_sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = 'coordination_coordinators'"
            ),
        ).scalar()
        if not create_sql:
            return
        normalized = " ".join(str(create_sql).upper().split())
        needs_rebuild = (
            "PARTICIPANT_ID INTEGER NOT NULL" in normalized
            or "EMPLOYER_ID INTEGER NOT NULL" in normalized
        )
        if not needs_rebuild:
            return

        connection.execute(
            text(
                """
                CREATE TABLE coordination_coordinators_ux2 (
                    id INTEGER NOT NULL PRIMARY KEY,
                    coordination_id INTEGER NOT NULL,
                    employer_id INTEGER,
                    participant_id INTEGER,
                    full_name VARCHAR(250) NOT NULL DEFAULT '',
                    employer_name VARCHAR(250) DEFAULT '',
                    role VARCHAR(150) DEFAULT '',
                    phone VARCHAR(50) DEFAULT '',
                    email VARCHAR(150) DEFAULT '',
                    note TEXT DEFAULT '',
                    active BOOLEAN DEFAULT 1,
                    created_at DATETIME,
                    updated_at DATETIME,
                    FOREIGN KEY(coordination_id) REFERENCES bozp_coordinations (id)
                        ON DELETE CASCADE,
                    FOREIGN KEY(employer_id) REFERENCES coordination_employers (id)
                        ON DELETE SET NULL,
                    FOREIGN KEY(participant_id) REFERENCES coordination_participants (id)
                        ON DELETE SET NULL
                )
                """
            ),
        )
        connection.execute(
            text(
                """
                INSERT INTO coordination_coordinators_ux2 (
                    id,
                    coordination_id,
                    employer_id,
                    participant_id,
                    full_name,
                    employer_name,
                    role,
                    phone,
                    email,
                    note,
                    active,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    coordination_id,
                    employer_id,
                    participant_id,
                    COALESCE(full_name, ''),
                    COALESCE(employer_name, ''),
                    COALESCE(role, ''),
                    COALESCE(phone, ''),
                    COALESCE(email, ''),
                    COALESCE(note, ''),
                    COALESCE(active, 1),
                    created_at,
                    updated_at
                FROM coordination_coordinators
                """
            ),
        )
        connection.execute(text("DROP TABLE coordination_coordinators"))
        connection.execute(
            text(
                "ALTER TABLE coordination_coordinators_ux2 "
                "RENAME TO coordination_coordinators"
            ),
        )
        connection.commit()


def _migrate_rebuild_hazard_library_template_legal_links_nullable() -> None:
    """R19b: legal_requirement_id NULLABLE, legal_document_id jako hlavní vazba."""
    columns = _table_columns("hazard_library_template_legal_links")
    if not columns or "legal_document_id" not in columns:
        return
    with _db_engine().connect() as connection:
        create_sql = connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = 'hazard_library_template_legal_links'"
            ),
        ).scalar()
        if not create_sql:
            return
        normalized = " ".join(str(create_sql).upper().split())
        if "LEGAL_REQUIREMENT_ID INTEGER NOT NULL" not in normalized:
            return

        connection.execute(
            text(
                """
                CREATE TABLE hazard_library_template_legal_links_r19b (
                    id INTEGER NOT NULL PRIMARY KEY,
                    template_id INTEGER NOT NULL,
                    legal_document_id INTEGER,
                    legal_requirement_id INTEGER,
                    note TEXT DEFAULT '',
                    active BOOLEAN DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at DATETIME,
                    updated_at DATETIME
                )
                """
            ),
        )
        connection.execute(
            text(
                """
                INSERT INTO hazard_library_template_legal_links_r19b (
                    id,
                    template_id,
                    legal_document_id,
                    legal_requirement_id,
                    note,
                    active,
                    sort_order,
                    created_at,
                    updated_at
                )
                SELECT
                    id,
                    template_id,
                    legal_document_id,
                    legal_requirement_id,
                    COALESCE(note, ''),
                    COALESCE(active, 1),
                    COALESCE(sort_order, 0),
                    created_at,
                    updated_at
                FROM hazard_library_template_legal_links
                """
            ),
        )
        connection.execute(text("DROP TABLE hazard_library_template_legal_links"))
        connection.execute(
            text(
                "ALTER TABLE hazard_library_template_legal_links_r19b "
                "RENAME TO hazard_library_template_legal_links"
            ),
        )
        connection.commit()


def _migrate_hazard_library_template_legal_links_to_documents() -> None:
    """R19b: převod legal_requirement_id → legal_document_id, pokud je jednoznačný."""
    columns = _table_columns("hazard_library_template_legal_links")
    if "legal_document_id" not in columns:
        return
    if not _table_exists("legal_requirements"):
        return

    with _db_engine().connect() as connection:
        connection.execute(
            text(
                """
                UPDATE hazard_library_template_legal_links
                SET legal_document_id = (
                    SELECT legal_requirements.legal_document_id
                    FROM legal_requirements
                    WHERE legal_requirements.id =
                        hazard_library_template_legal_links.legal_requirement_id
                      AND legal_requirements.legal_document_id IS NOT NULL
                )
                WHERE legal_document_id IS NULL
                  AND legal_requirement_id IS NOT NULL
                  AND EXISTS (
                      SELECT 1
                      FROM legal_requirements
                      WHERE legal_requirements.id =
                          hazard_library_template_legal_links.legal_requirement_id
                        AND legal_requirements.legal_document_id IS NOT NULL
                  )
                """
            ),
        )
        connection.commit()



def _ensure_ai_peer_reviews_table() -> None:
    columns = _table_columns("ai_peer_reviews")
    if not columns:
        from core.ai_oponentni.modely.ai_peer_review import AiPeerReview

        AiPeerReview.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "export_id_map_json" not in columns:
        _add_column("ai_peer_reviews", "export_id_map_json TEXT DEFAULT '{}' NOT NULL")
    if "unassigned_count" not in columns:
        _add_column("ai_peer_reviews", "unassigned_count INTEGER DEFAULT 0 NOT NULL")
    if "export_scope" not in columns:
        _add_column("ai_peer_reviews", "export_scope VARCHAR(32) DEFAULT 'full' NOT NULL")
    if "batch_count" not in columns:
        _add_column("ai_peer_reviews", "batch_count INTEGER DEFAULT 1 NOT NULL")
    if "selected_source_count" not in columns:
        _add_column("ai_peer_reviews", "selected_source_count INTEGER DEFAULT 0 NOT NULL")
    if "total_object_count" not in columns:
        _add_column("ai_peer_reviews", "total_object_count INTEGER DEFAULT 0 NOT NULL")
    if "response_loaded_at" not in columns:
        _add_column("ai_peer_reviews", "response_loaded_at DATETIME")
    if "loaded_proposals_count" not in columns:
        _add_column("ai_peer_reviews", "loaded_proposals_count INTEGER DEFAULT 0 NOT NULL")
    if "pending_proposals_count" not in columns:
        _add_column("ai_peer_reviews", "pending_proposals_count INTEGER DEFAULT 0 NOT NULL")


def _ensure_ai_peer_review_batches_table() -> None:
    columns = _table_columns("ai_peer_review_batches")
    if not columns:
        from core.ai_oponentni.modely.ai_peer_review import AiPeerReviewBatch

        AiPeerReviewBatch.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_ai_unassigned_proposals_table() -> None:
    columns = _table_columns("ai_unassigned_proposals")
    if not columns:
        from core.ai_oponentni.modely.ai_unassigned_proposal import AiUnassignedProposal

        AiUnassignedProposal.__table__.create(bind=_db_engine(), checkfirst=True)
        return
    if "proposal_id" not in columns:
        _add_column("ai_unassigned_proposals", "proposal_id VARCHAR(64) DEFAULT '' NOT NULL")
    if "exposed_group_id" not in columns:
        _add_column("ai_unassigned_proposals", "exposed_group_id INTEGER")
    if "payload_json" not in columns:
        _add_column("ai_unassigned_proposals", "payload_json TEXT DEFAULT '{}' NOT NULL")


def _ensure_ai_proposal_packages_table() -> None:
    columns = _table_columns("ai_proposal_packages")
    if not columns:
        from core.ai_oponentni.modely.ai_proposal_package import AiProposalPackageRecord

        AiProposalPackageRecord.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_employee_tables() -> None:
    if not _table_columns("test_employees"):
        from moduly.testy.modely.test_employee import TestEmployee

        TestEmployee.__table__.create(bind=_db_engine(), checkfirst=True)
    _ensure_test_employee_columns()
    if not _table_columns("test_employee_roles"):
        from moduly.testy.modely.test_employee_role import TestEmployeeRole

        TestEmployeeRole.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_employee_columns() -> None:
    """Doplní tituly a oprávnění ke zkoušení, existující řádky nemění."""
    columns = _table_columns("test_employees")
    if not columns:
        return
    if "title_before" not in columns:
        _add_column("test_employees", "title_before VARCHAR(50) DEFAULT ''")
    if "title_after" not in columns:
        _add_column("test_employees", "title_after VARCHAR(50) DEFAULT ''")
    if "may_examine" not in columns:
        _add_column("test_employees", "may_examine BOOLEAN DEFAULT 0")


def _ensure_test_written_question_topics_table() -> None:
    if not _table_columns("test_written_question_topics"):
        from moduly.testy.modely.written_question_topic import WrittenQuestionTopic

        WrittenQuestionTopic.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_written_question_tables() -> None:
    if not _table_columns("test_written_questions"):
        from moduly.testy.modely.written_question import WrittenQuestion

        WrittenQuestion.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_written_question_answers"):
        from moduly.testy.modely.written_question_answer import WrittenQuestionAnswer

        WrittenQuestionAnswer.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_oral_question_tables() -> None:
    if not _table_columns("test_oral_question_topics"):
        from moduly.testy.modely.oral_question_topic import OralQuestionTopic

        OralQuestionTopic.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_oral_questions"):
        from moduly.testy.modely.oral_question import OralQuestion

        OralQuestion.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_definition_tables() -> None:
    if not _table_columns("test_definitions"):
        from moduly.testy.modely.test_definition import TestDefinition

        TestDefinition.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_definition_written_topics"):
        from moduly.testy.modely.test_definition_written_topic import (
            TestDefinitionWrittenTopic,
        )

        TestDefinitionWrittenTopic.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_definition_oral_topics"):
        from moduly.testy.modely.test_definition_oral_topic import TestDefinitionOralTopic

        TestDefinitionOralTopic.__table__.create(bind=_db_engine(), checkfirst=True)


def _ensure_test_exam_tables() -> None:
    from moduly.testy.modely.test_exam import TestExam
    from moduly.testy.modely.test_exam_examiner import TestExamExaminer
    from moduly.testy.modely.test_exam_oral_question import TestExamOralQuestion
    from moduly.testy.modely.test_exam_written_answer import TestExamWrittenAnswer
    from moduly.testy.modely.test_exam_written_choice import TestExamWrittenChoice
    from moduly.testy.modely.test_exam_written_question import TestExamWrittenQuestion

    if not _table_columns("test_exams"):
        TestExam.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        _add_column("test_exams", "written_started_at DATETIME")
        _add_column("test_exams", "written_time_mark DATETIME")
        _add_column("test_exams", "written_finished_at DATETIME")
        _add_column(
            "test_exams",
            "written_finish_reason VARCHAR(20) NOT NULL DEFAULT ''",
        )
        _add_column("test_exams", "written_question_count INTEGER")
        _add_column("test_exams", "written_correct_count INTEGER")
        _add_column("test_exams", "written_incorrect_count INTEGER")
        _add_column("test_exams", "written_unanswered_count INTEGER")
        _add_column("test_exams", "written_allowed_wrong_answers INTEGER")
        _add_column("test_exams", "written_result VARCHAR(20)")
        _add_column("test_exams", "exam_result VARCHAR(20)")
        _add_column("test_exams", "written_evaluated_at DATETIME")
        _add_column("test_exams", "oral_failed_at DATETIME")
        _add_column("test_exams", "written_mode VARCHAR(20)")
        _add_column("test_exams", "signed_protocol_attachment_id INTEGER")
        _add_column(
            "test_exams",
            "written_technical_detail TEXT NOT NULL DEFAULT ''",
        )
        _add_employee_source_column("test_exams")
    if not _table_columns("test_exam_examiners"):
        TestExamExaminer.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        _add_employee_source_column("test_exam_examiners")
    if not _table_columns("test_exam_written_questions"):
        TestExamWrittenQuestion.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_exam_written_answers"):
        TestExamWrittenAnswer.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_exam_oral_questions"):
        TestExamOralQuestion.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_exam_written_choices"):
        TestExamWrittenChoice.__table__.create(bind=_db_engine(), checkfirst=True)
    if not _table_columns("test_exam_validity_tracking"):
        from moduly.testy.modely.test_exam_validity_tracking import (
            TestExamValidityTracking,
        )

        TestExamValidityTracking.__table__.create(bind=_db_engine(), checkfirst=True)
    else:
        _add_employee_source_column("test_exam_validity_tracking")
    _ensure_test_exam_validity_identity()
    _release_exam_employee_foreign_keys()


def _add_employee_source_column(table_name: str) -> None:
    """EMPLOYEE-CENTRAL-6: zdroj employee_id. Existující řádky jsou test_employee.

    Přidá sloupec jen když chybí. Opakované spuštění employee_id, výsledky
    ani snímky nepřepisuje. Pozdější hodnota thp_worker se neresetuje.
    """
    if table_name not in {
        "test_exams",
        "test_exam_examiners",
        "test_exam_validity_tracking",
    }:
        return
    _add_column(
        table_name,
        "employee_source VARCHAR(20) NOT NULL DEFAULT 'test_employee' "
        "CHECK (employee_source IN ('test_employee', 'thp_worker'))",
    )


_EXAM_EMPLOYEE_INDEXES = {
    "test_exams": (
        "CREATE INDEX IF NOT EXISTS ix_test_exams_employee_id "
        "ON test_exams (employee_id)",
        "CREATE INDEX IF NOT EXISTS ix_test_exams_test_definition_id "
        "ON test_exams (test_definition_id)",
    ),
    "test_exam_examiners": (
        "CREATE INDEX IF NOT EXISTS ix_test_exam_examiners_exam_id "
        "ON test_exam_examiners (exam_id)",
    ),
}


# Tabulky, kterým přejmenování test_exams přepsalo cizí klíč na test_exams__kept.
# Další cíle v jejich definici (otázka, odpověď, banka) se nesmí přepisovat.
_EXAM_KEPT_REFERENCE_TABLES = (
    "test_exam_examiners",
    "test_exam_written_questions",
    "test_exam_written_choices",
    "test_exam_oral_questions",
)


def _release_exam_employee_foreign_keys() -> None:
    """EMPLOYEE-CENTRAL-9 a CENTRAL-21: uvolnit employee_id a opravit __kept.

    Všechny úpravy schématu zkoušek proběhnou v jedné transakci. Při chybě
    se vrátí původní definice i řádky. Přejmenování živé tabulky na __kept
    se už nepoužívá, protože SQLite při něm přepíše odkazy potomků.
    """
    with _db_engine().connect() as connection:
        if not _exam_foreign_key_fix_pending(connection):
            return
    _run_schema_transaction(_apply_exam_foreign_key_fixes)


def _exam_foreign_key_fix_pending(connection) -> bool:
    for table_name in ("test_exams", "test_exam_examiners"):
        if _employee_fk_targets_test_employees(connection, table_name):
            return True
    existing = _schema_table_names(connection)
    for table_name in _EXAM_KEPT_REFERENCE_TABLES:
        create_sql = _table_create_sql(connection, table_name)
        if create_sql is None:
            continue
        if _restore_dropped_kept_references(create_sql, existing) != create_sql:
            return True
    return False


def _apply_exam_foreign_key_fixes(connection) -> None:
    for table_name in ("test_exams", "test_exam_examiners"):
        _release_employee_foreign_key_on(connection, table_name)
    for table_name in _EXAM_KEPT_REFERENCE_TABLES:
        _repair_kept_reference_on(connection, table_name)


def _release_employee_foreign_key_on(connection, table_name: str) -> None:
    import re

    if not _employee_fk_targets_test_employees(connection, table_name):
        return
    create_sql = _table_create_sql(connection, table_name)
    if not create_sql:
        return
    existing = _schema_table_names(connection)
    rebuilt = _restore_dropped_kept_references(
        _without_test_employee_fk(create_sql, re),
        existing,
    )
    if rebuilt == create_sql:
        return
    _replace_table_keeping_rows(
        connection,
        table_name,
        rebuilt,
        _table_object_sql(connection, table_name, "index")
        + list(_EXAM_EMPLOYEE_INDEXES.get(table_name, ())),
        _table_object_sql(connection, table_name, "trigger"),
    )


def _repair_kept_reference_on(connection, table_name: str) -> None:
    """Vrátí odkaz na tabulku__kept jen tehdy, když tato tabulka už neexistuje.

    Cíl je tabulka bez přípony. Odkaz na existující tabulku, včetně otázky
    nebo odpovědi, zůstane. Když tabulka__kept pořád existuje, odkaz se
    nemění: data by se mohla přiřadit k jiné tabulce.
    """
    create_sql = _table_create_sql(connection, table_name)
    if not create_sql:
        return
    rebuilt = _restore_dropped_kept_references(
        create_sql,
        _schema_table_names(connection),
    )
    if rebuilt == create_sql:
        return
    _replace_table_keeping_rows(
        connection,
        table_name,
        rebuilt,
        _table_object_sql(connection, table_name, "index"),
        _table_object_sql(connection, table_name, "trigger"),
    )


def _run_schema_transaction(work) -> None:
    """Jedna transakce DDL. Cizí klíče potomků se při přejmenování nemění.

    Ovladač sqlite3 ukládá CREATE TABLE hned, dokud se před ním nepošle
    BEGIN a isolation_level není None. Bez toho by při chybě zůstala
    dočasná tabulka. Pragma i isolation_level se po návratu vrací.
    Produkční engine foreign_keys nezapíná.
    """
    connection = _db_engine().connect()
    dbapi = connection.connection.driver_connection
    previous_isolation = dbapi.isolation_level
    foreign_keys = 0
    legacy = 0
    try:
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
        legacy = connection.execute(text("PRAGMA legacy_alter_table")).scalar()
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("PRAGMA legacy_alter_table=ON")
        connection.commit()
        dbapi.isolation_level = None
        connection.exec_driver_sql("BEGIN")
        try:
            work(connection)
        except Exception:
            connection.exec_driver_sql("ROLLBACK")
            raise
        else:
            connection.exec_driver_sql("COMMIT")
    finally:
        try:
            dbapi.isolation_level = previous_isolation
            foreign_sql = "ON" if int(foreign_keys or 0) else "OFF"
            legacy_sql = "ON" if int(legacy or 0) else "OFF"
            connection.exec_driver_sql(f"PRAGMA foreign_keys={foreign_sql}")
            connection.exec_driver_sql(f"PRAGMA legacy_alter_table={legacy_sql}")
            connection.commit()
        finally:
            connection.close()


def _replace_table_keeping_rows(
    connection,
    table_name: str,
    create_sql: str,
    index_sqls: list[str],
    trigger_sqls: list[str] | tuple[str, ...] = (),
) -> None:
    """Vymění definici tabulky. Živý název se nerenamuje na __kept.

    Nová tabulka se naplní, teprve potom se původní zahodí a nová přejmenuje
    zpět. Potomci po celou dobu dál ukazují na původní jméno.
    """
    temporary = f"{table_name}__fkrepair"
    if _table_create_sql(connection, temporary):
        raise RuntimeError(
            f"Dočasná tabulka {temporary} už existuje. Oprava se nespustila."
        )
    before = _table_fingerprint(connection, table_name)
    connection.exec_driver_sql(_create_table_named(create_sql, temporary))
    connection.exec_driver_sql(
        f'INSERT INTO "{temporary}" SELECT * FROM "{table_name}"'
    )
    if _table_fingerprint(connection, temporary) != before:
        raise RuntimeError(
            f"Oprava tabulky {table_name} by změnila uložené řádky."
        )
    connection.exec_driver_sql(f'DROP TABLE "{table_name}"')
    connection.exec_driver_sql(
        f'ALTER TABLE "{temporary}" RENAME TO "{table_name}"'
    )
    for statement in index_sqls:
        connection.exec_driver_sql(statement)
    for statement in trigger_sqls:
        connection.exec_driver_sql(statement)
    if _table_fingerprint(connection, table_name) != before:
        raise RuntimeError(
            f"Oprava tabulky {table_name} by změnila uložené řádky."
        )


def _table_fingerprint(connection, table_name: str) -> tuple[int, str]:
    import hashlib

    rows = connection.execute(
        text(f'SELECT * FROM "{table_name}" ORDER BY rowid')
    ).fetchall()
    payload = repr(tuple(tuple(row) for row in rows)).encode()
    return len(rows), hashlib.sha256(payload).hexdigest()


def _schema_table_names(connection) -> set[str]:
    rows = connection.execute(
        text("SELECT name FROM sqlite_master WHERE type = 'table'")
    ).fetchall()
    return {str(row[0]) for row in rows}


def _table_create_sql(connection, table_name: str) -> str | None:
    row = connection.execute(
        text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = :table_name"
        ),
        {"table_name": table_name},
    ).scalar()
    return str(row) if row else None


def _table_object_sql(connection, table_name: str, object_type: str) -> list[str]:
    rows = connection.execute(
        text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = :object_type AND tbl_name = :table_name "
            "AND sql IS NOT NULL ORDER BY name"
        ),
        {"object_type": object_type, "table_name": table_name},
    ).fetchall()
    return [str(row[0]) for row in rows]


def _create_table_named(create_sql: str, table_name: str) -> str:
    import re

    updated, count = re.subn(
        r"^(\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)"
        r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|\'[^\']+\'|[A-Za-z_][A-Za-z0-9_]*)',
        lambda match: f'{match.group(1)}"{table_name}"',
        create_sql,
        count=1,
        flags=re.IGNORECASE,
    )
    if count != 1:
        raise RuntimeError(f"Nelze přejmenovat definici tabulky {table_name}.")
    return updated


def _restore_dropped_kept_references(create_sql: str, existing_tables: set[str]) -> str:
    import re

    def replace(match: re.Match[str]) -> str:
        name = match.group(1) or match.group(2) or match.group(3)
        if not name.endswith("__kept"):
            return match.group(0)
        base = name[: -len("__kept")]
        if name in existing_tables or base not in existing_tables:
            return match.group(0)
        return f"REFERENCES {base}"

    return re.sub(
        r"REFERENCES\s+(?:\"([A-Za-z_][A-Za-z0-9_]*)\""
        r"|'([A-Za-z_][A-Za-z0-9_]*)'"
        r"|([A-Za-z_][A-Za-z0-9_]*))",
        replace,
        create_sql,
        flags=re.IGNORECASE,
    )


def _employee_fk_targets_test_employees(connection, table_name: str) -> bool:
    exists = connection.execute(
        text(
            "SELECT 1 FROM sqlite_master "
            "WHERE type = 'table' AND name = :table_name"
        ),
        {"table_name": table_name},
    ).first()
    if exists is None:
        return False
    foreign_keys = connection.execute(
        text(f'PRAGMA foreign_key_list("{table_name}")')
    ).fetchall()
    return any(
        str(row[3]) == "employee_id" and str(row[2]) == "test_employees"
        for row in foreign_keys
    )


def _sqlite_identifier(name: str, re_module) -> str:
    """Platný zápis identifikátoru: holý, uvozovky, zpětné uvozovky i hranaté závorky."""
    escaped = re_module.escape(name)
    return rf'(?:"{escaped}"|`{escaped}`|\[{escaped}\]|{escaped})'


def _split_sql_list(body: str) -> list[str]:
    """Rozdělí seznam definic podle čárek mimo závorky a mimo uvozené názvy."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote: str | None = None
    index = 0
    while index < len(body):
        char = body[index]
        if quote is not None:
            buf.append(char)
            if char == quote:
                if quote == '"' and index + 1 < len(body) and body[index + 1] == '"':
                    buf.append(body[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in {'"', "'", "`"}:
            quote = char
            buf.append(char)
        elif char == "[":
            quote = "]"
            buf.append(char)
        elif char == "(":
            depth += 1
            buf.append(char)
        elif char == ")":
            depth -= 1
            buf.append(char)
        elif char == "," and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(char)
        index += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return [part for part in parts if part]


def _sql_list_span(create_sql: str) -> tuple[int, int] | None:
    """Vrátí rozsah závorek se seznamem sloupců a omezení."""
    depth = 0
    quote: str | None = None
    start: int | None = None
    index = 0
    while index < len(create_sql):
        char = create_sql[index]
        if quote is not None:
            if char == quote:
                if (
                    quote == '"'
                    and index + 1 < len(create_sql)
                    and create_sql[index + 1] == '"'
                ):
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in {'"', "'", "`"}:
            quote = char
        elif char == "[":
            quote = "]"
        elif char == "(":
            if depth == 0:
                start = index
            depth += 1
        elif char == ")" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                return start, index
        index += 1
    return None


def _without_test_employee_fk(create_sql: str, re_module) -> str:
    """Odebere cizí klíč employee_id → test_employees a ostatní definici nechá.

    Názvy mohou být holé i uvozené. Omezení se odstraňuje celé. Ořez samotné
    části REFERENCES by z ``FOREIGN KEY("employee_id")`` nechal neplatný
    fragment a CREATE dočasné tabulky by spadl na čárce.
    """
    span = _sql_list_span(create_sql)
    if span is None:
        return create_sql
    start, end = span
    employee_id = _sqlite_identifier("employee_id", re_module)
    test_employees = _sqlite_identifier("test_employees", re_module)
    identifier = _sqlite_identifier("id", re_module)
    constraint_name = (
        r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_]*)'
    )
    action = (
        r"(?:ON\s+(?:DELETE|UPDATE)\s+(?:CASCADE|RESTRICT|SET\s+NULL|"
        r"SET\s+DEFAULT|NO\s+ACTION)|MATCH\s+\w+|"
        r"NOT\s+DEFERRABLE|DEFERRABLE(?:\s+INITIALLY\s+(?:DEFERRED|IMMEDIATE))?)"
    )
    table_fk = re_module.compile(
        rf"^(?:CONSTRAINT\s+{constraint_name}\s+)?"
        rf"FOREIGN\s+KEY\s*\(\s*{employee_id}\s*\)\s+"
        rf"REFERENCES\s+{test_employees}\s*\(\s*{identifier}\s*\)"
        rf"(?:\s+{action})*\s*$",
        re_module.IGNORECASE,
    )
    inline_references = re_module.compile(
        rf"\s+REFERENCES\s+{test_employees}\s*\(\s*{identifier}\s*\)"
        rf"(?:\s+{action})*",
        re_module.IGNORECASE,
    )
    employee_column = re_module.compile(
        rf"^\s*{employee_id}(?=\s|$)",
        re_module.IGNORECASE,
    )
    changed = False
    kept: list[str] = []
    for part in _split_sql_list(create_sql[start + 1 : end]):
        if table_fk.match(part):
            changed = True
            continue
        if employee_column.match(part):
            stripped = inline_references.sub("", part, count=1)
            if stripped != part:
                changed = True
            kept.append(stripped)
            continue
        kept.append(part)
    if not changed:
        return create_sql
    return (
        create_sql[: start + 1]
        + "\n    "
        + ",\n    ".join(kept)
        + "\n"
        + create_sql[end:]
    )


_VALIDITY_IDENTITY_COLUMNS = (
    "employee_source",
    "employee_id",
    "test_definition_id",
)


def _ensure_test_exam_validity_identity() -> None:
    """EMPLOYEE-CENTRAL-7: jedinečnost zdroje, zaměstnance a testu.

    Stejné employee_id smí patřit oběma evidencím. Cizí klíč na
    test_employees by centrální číslo odkázal na cizí tabulku, proto
    na employee_id nezůstává. Historické řádky se při přestavbě jen
    zkopírují.
    """
    columns = _table_columns("test_exam_validity_tracking")
    if not columns or "employee_source" not in columns:
        return
    with _db_engine().connect() as connection:
        if _validity_identity_is_current(connection):
            return
    with _db_engine().begin() as connection:
        if _validity_identity_is_current(connection):
            return
        connection.execute(
            text("DROP TABLE IF EXISTS test_exam_validity_tracking_new")
        )
        connection.execute(
            text(
                """
                CREATE TABLE test_exam_validity_tracking_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    employee_id INTEGER NOT NULL,
                    employee_source VARCHAR(20) NOT NULL DEFAULT 'test_employee',
                    test_definition_id INTEGER NOT NULL,
                    CONSTRAINT uq_test_exam_validity_tracking_pair
                        UNIQUE (
                            employee_source,
                            employee_id,
                            test_definition_id
                        ),
                    CONSTRAINT ck_test_exam_validity_tracking_employee_source
                        CHECK (
                            employee_source IN ('test_employee', 'thp_worker')
                        ),
                    FOREIGN KEY(test_definition_id)
                        REFERENCES test_definitions (id)
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO test_exam_validity_tracking_new (
                    id,
                    employee_id,
                    employee_source,
                    test_definition_id
                )
                SELECT
                    id,
                    employee_id,
                    employee_source,
                    test_definition_id
                FROM test_exam_validity_tracking
                """
            )
        )
        connection.execute(text("DROP TABLE test_exam_validity_tracking"))
        connection.execute(
            text(
                "ALTER TABLE test_exam_validity_tracking_new "
                "RENAME TO test_exam_validity_tracking"
            )
        )


def _validity_identity_is_current(connection) -> bool:
    indexes = connection.execute(
        text('PRAGMA index_list("test_exam_validity_tracking")')
    ).fetchall()
    unique_keys: list[tuple[str, ...]] = []
    for index in indexes:
        if int(index[2]) != 1:
            continue
        info = connection.execute(
            text(f'PRAGMA index_info("{index[1]}")')
        ).fetchall()
        columns = tuple(str(row[2]) for row in info)
        if columns == ("id",):
            continue
        unique_keys.append(columns)
    if unique_keys != [_VALIDITY_IDENTITY_COLUMNS]:
        return False
    foreign_keys = connection.execute(
        text('PRAGMA foreign_key_list("test_exam_validity_tracking")')
    ).fetchall()
    if any(str(row[3]) == "employee_id" for row in foreign_keys):
        return False
    definition_keys = [
        row
        for row in foreign_keys
        if str(row[3]) == "test_definition_id" and str(row[2]) == "test_definitions"
    ]
    return len(definition_keys) == 1


def _ensure_responsibility_roles_table() -> None:
    columns = _table_columns("responsibility_roles")
    if not columns:
        from moduly.nastaveni.modely.responsibility_role import ResponsibilityRole

        ResponsibilityRole.__table__.create(bind=_db_engine(), checkfirst=True)
    _seed_responsibility_roles()


def _ensure_responsibility_role_cz_isco() -> None:
    """Volitelné CZ-ISCO funkce / role. U existujících záznamů zůstává prázdné.

    Sloupce se jen doplní. Žádný řádek se nevyplňuje ani nepřepisuje
    a opakované spuštění už hotové sloupce nechá být.
    """
    columns = _table_columns("responsibility_roles")
    if not columns:
        return
    if "cz_isco_kod" not in columns:
        _add_column("responsibility_roles", "cz_isco_kod VARCHAR(50)")
    if "cz_isco_nazev" not in columns:
        _add_column("responsibility_roles", "cz_isco_nazev VARCHAR(250)")


def _seed_responsibility_roles() -> None:
    default_roles = [
        ("Vedoucí provozu", ""),
        ("Vedoucí údržby", ""),
        ("Mistr", ""),
        ("OZO BOZP", ""),
        ("Personalista", ""),
    ]
    with _db_engine().connect() as connection:
        existing_count = connection.execute(
            text("SELECT COUNT(*) FROM responsibility_roles"),
        ).scalar_one()
        if existing_count:
            return

        for name, description in default_roles:
            connection.execute(
                text(
                    """
                    INSERT INTO responsibility_roles (name, description, active, created_at)
                    VALUES (:name, :description, 1, :created_at)
                    """,
                ),
                {
                    "name": name,
                    "description": description,
                    "created_at": datetime.now(),
                },
            )
        connection.commit()


def _ensure_legal_requirement_sources_table() -> None:
    columns = _table_columns("legal_requirement_sources")
    if not columns:
        from moduly.pravni_pozadavky.modely.legal_requirement_source import LegalRequirementSource

        LegalRequirementSource.__table__.create(bind=_db_engine(), checkfirst=True)
        _migrate_legal_requirement_sources()


def _migrate_legal_requirement_sources() -> None:
    requirement_columns = _table_columns("legal_requirements")
    if not requirement_columns or "source_section_id" not in requirement_columns:
        return

    with _db_engine().connect() as connection:
        existing_count = connection.execute(
            text("SELECT COUNT(*) FROM legal_requirement_sources"),
        ).scalar_one()
        if existing_count:
            return

        connection.execute(
            text(
                """
                INSERT INTO legal_requirement_sources (requirement_id, legal_section_id, sort_order)
                SELECT id, source_section_id, 1
                FROM legal_requirements
                WHERE source_section_id IS NOT NULL
                """,
            ),
        )
        connection.commit()


def _ensure_legal_change_columns() -> None:
    columns = _table_columns("legal_changes")
    if not columns:
        return
    if "legal_check_run_id" not in columns:
        _add_column("legal_changes", "legal_check_run_id INTEGER")
    if "new_legal_document_version_id" not in columns:
        _add_column("legal_changes", "new_legal_document_version_id INTEGER")
    if "evaluation_note" not in columns:
        _add_column("legal_changes", 'evaluation_note TEXT DEFAULT ""')
    if "wording_reviewed_fingerprint" not in columns:
        _add_column("legal_changes", 'wording_reviewed_fingerprint TEXT DEFAULT ""')


LEGAL_DOCUMENT_VERSION_SOURCE_ELI_UNIQUE_INDEX = (
    "uq_legal_document_versions_document_source_eli"
)


def _ensure_legal_document_version_columns() -> None:
    columns = _table_columns("legal_document_versions")
    if not columns:
        return
    if "pending_adoption" not in columns:
        _add_column("legal_document_versions", "pending_adoption BOOLEAN DEFAULT 0")
    if "source_eli" not in columns:
        _add_column("legal_document_versions", "source_eli VARCHAR(255)")
    if "future_wording" not in columns:
        _add_column("legal_document_versions", "future_wording BOOLEAN DEFAULT 0")
    _ensure_legal_document_version_source_eli_unique_index()


def _ensure_legal_document_version_source_eli_unique_index() -> None:
    columns = _table_columns("legal_document_versions")
    if not columns or "source_eli" not in columns:
        return
    if LEGAL_DOCUMENT_VERSION_SOURCE_ELI_UNIQUE_INDEX in _table_indexes(
        "legal_document_versions"
    ):
        return
    _ensure_index(
        LEGAL_DOCUMENT_VERSION_SOURCE_ELI_UNIQUE_INDEX,
        (
            f"CREATE UNIQUE INDEX {LEGAL_DOCUMENT_VERSION_SOURCE_ELI_UNIQUE_INDEX} "
            "ON legal_document_versions (legal_document_id, source_eli)"
        ),
    )


def _ensure_legal_change_sections_table() -> None:
    columns = _table_columns("legal_change_sections")
    if not columns:
        from moduly.pravni_pozadavky.modely.legal_change_section import LegalChangeSection

        LegalChangeSection.__table__.create(bind=_db_engine(), checkfirst=True)
        columns = _table_columns("legal_change_sections")
    if not columns:
        return
    if "old_text" not in columns:
        _add_column("legal_change_sections", "old_text TEXT")
    if "new_text" not in columns:
        _add_column("legal_change_sections", "new_text TEXT")


def _ensure_legal_check_run_columns() -> None:
    columns = _table_columns("legal_check_runs")
    if not columns:
        return
    if "started_at" not in columns:
        _add_column("legal_check_runs", "started_at DATETIME")
    if "documents_checked_count" not in columns:
        _add_column("legal_check_runs", "documents_checked_count INTEGER")
    if "changes_found_count" not in columns:
        _add_column("legal_check_runs", "changes_found_count INTEGER")
    if "error_message" not in columns:
        _add_column("legal_check_runs", 'error_message TEXT DEFAULT ""')


def _ensure_legal_document_columns() -> None:
    columns = _table_columns("legal_documents")
    if not columns:
        return
    # Stejné typy jako LegalDocument. Konstantní výchozí hodnoty jen u sloupců,
    # které model takto definuje. Číslo, rok a data účinnosti se nedopočítávají.
    additions = {
        "number": "number VARCHAR(100) NOT NULL DEFAULT ''",
        "year": "year INTEGER",
        "short_title": "short_title VARCHAR(150) NOT NULL DEFAULT ''",
        "valid_from": "valid_from DATE",
        "valid_to": "valid_to DATE",
        "effective_from": "effective_from DATE",
        "effective_to": "effective_to DATE",
        "source_url": "source_url VARCHAR(500) NOT NULL DEFAULT ''",
        "local_file_path": "local_file_path VARCHAR(500) NOT NULL DEFAULT ''",
        "note": "note TEXT NOT NULL DEFAULT ''",
        "active": "active BOOLEAN NOT NULL DEFAULT 1",
        "included_in_processes": "included_in_processes BOOLEAN DEFAULT 0",
        "created_at": "created_at DATETIME",
        "updated_at": "updated_at DATETIME",
    }
    for column_name, column_sql in additions.items():
        if column_name not in columns:
            _add_column("legal_documents", column_sql)


def _migrate_legal_document_types() -> None:
    columns = _table_columns("legal_documents")
    if not columns or "document_type" not in columns:
        return

    from moduly.pravni_pozadavky.legal_document_type_utils import detect_document_type_from_text

    with _db_engine().connect() as connection:
        rows = connection.execute(
            text("SELECT id, title, document_type FROM legal_documents"),
        ).fetchall()
        for document_id, title, current_type in rows:
            detected_type = detect_document_type_from_text(title or "")
            if detected_type != (current_type or "").strip():
                connection.execute(
                    text("UPDATE legal_documents SET document_type = :document_type WHERE id = :id"),
                    {"document_type": detected_type, "id": document_id},
                )
        connection.commit()


def _normalize_task_status_values() -> None:
    columns = _table_columns("tasks")
    if "status" not in columns:
        return
    with _db_engine().connect() as connection:
        connection.execute(text("UPDATE tasks SET status = 'Aktivní' WHERE status IS NULL OR status = ''"))
        connection.commit()


def _normalize_meeting_status_values() -> None:
    """AGENDA-EVENT-UX-7: historické Proběhlo → Uzavřeno."""
    columns = _table_columns("meetings")
    if "status" not in columns:
        return
    with _db_engine().connect() as connection:
        connection.execute(
            text("UPDATE meetings SET status = :closed WHERE status = :held"),
            {"closed": "Uzavřeno", "held": "Proběhlo"},
        )
        connection.commit()


def _normalize_accident_legacy_values() -> None:
    columns = _table_columns("accidents")

    legacy_defaults = [
        "employee_first_name",
        "employee_last_name",
        "employee_personal_number",
        "injury_type",
        "injured_body_part",
        "description",
        "measures_summary",
    ]

    with _db_engine().connect() as connection:
        for column in legacy_defaults:
            if column in columns:
                connection.execute(text(f"UPDATE accidents SET {column} = '' WHERE {column} IS NULL"))
        connection.commit()
