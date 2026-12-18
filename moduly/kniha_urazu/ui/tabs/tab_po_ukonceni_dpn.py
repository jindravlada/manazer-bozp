from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.widgets.no_wheel_guards import NoWheelSpinBox
from core.widgets.nullable_date_edit import NullableDateEdit
from moduly.kniha_urazu.sluzby.accident_dpn_care_periods import (
    KATEGORIE_PRACE,
    RIZIKO_JE,
    RIZIKO_NENI,
    NavratObdobiPece,
    SpolecneUdajePece,
    nacist_evidenci_pece,
    stavy_rezu_pece,
    texty_duvodu_prohlidky,
)
from moduly.kniha_urazu.sluzby.accident_episode_service import (
    ZDROJ_PRVOTNI,
    accident_episode_service,
)
from moduly.kniha_urazu.ui.tabs.blok_pece_obdobi import (
    TEXT_HISTORIE,
    TEXT_NAVZUJE_DALSI,
    TEXT_NELZE,
    TEXT_POKRACOVANI,
    TEXT_PROBIHA,
    TEXT_SOUCAST,
    BlokPeceObdobi,
    ceske_datum,
)
from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import RozbalovaciBlok
from moduly.kniha_urazu.sluzby.accident_dpn_care import (
    CARE_CATEGORY_1_NO_RISK,
    CARE_DPN_OVER_8_WEEKS,
    CARE_EXAM_DATE,
    CARE_EXAM_DEADLINE,
    CARE_EXAM_REASON,
    CARE_EXAM_RESULT,
    CARE_FITNESS_CHANGE_PRESUMED,
    CARE_RETURN_DATE,
    CARE_RETURN_MODE,
    CARE_SEVERE_CONSEQUENCES,
    CARE_UNCONSCIOUSNESS_OR_SEVERE_HARM,
    EXAM_REQUIRED_NO,
    EXAM_REQUIRED_YES,
    EXAM_RESULTS,
    RETURN_MODES,
    empty_dpn_care_return,
    evaluate_dpn_care_return,
    exam_details_relevant,
    return_date_relevant,
)
from moduly.kniha_urazu.sluzby.accident_reporting_obligations import (
    DPN_RECORD_UPDATE_PORTAL_DATE,
    DPN_RECORD_UPDATE_PORTAL_DONE,
    DPN_RECORD_UPDATE_SIGNED_DATE,
    DPN_RECORD_UPDATE_SIGNED_DONE,
    BEZ_ZMENY_AKTUALIZACE_ZAZNAMU,
    empty_dpn_record_update,
    is_dpn_ended,
    normalize_dpn_record_update,
    parse_saved_date,
)
from moduly.kniha_urazu.sluzby.accident_dpn_responsibility import (
    PERCENT_MAX,
    PERCENT_MIN,
    RESP_NOTE,
    RESP_PROPOSED_PERCENT,
    RESP_RECOGNIZED_PERCENT,
    empty_dpn_employer_responsibility,
    normalize_dpn_employer_responsibility,
    reduction_percent,
)


TAB_PO_UKONCENI_DPN = "Po ukončení DPN"

DPN_NOT_ENDED_MESSAGE = (
    "DPN dosud nebyla ukončena. Povinnosti po ukončení DPN zatím nejsou aktivní."
)

SECTION_AKTUALIZACE_ZAZNAMU = "Aktualizace záznamu o pracovním úrazu"
SECTION_PECE_NAVRA = "Péče a návrat do práce"
SECTION_EXAM_EVALUATION = "Vyhodnocení mimořádné pracovnělékařské prohlídky"
SECTION_ROZSAH_NAHRADY = "Rozsah náhrady pracovního úrazu"
SECTION_MIRA_ODPOVEDNOSTI = SECTION_ROZSAH_NAHRADY

SECTION_TITLES = (
    SECTION_AKTUALIZACE_ZAZNAMU,
    SECTION_PECE_NAVRA,
    SECTION_ROZSAH_NAHRADY,
)

OVERVIEW_SOURCE_HINT = (
    "Aktualizaci na Portálu SÚIP evidujte v Ohlašovací povinnosti. "
    "Podepsaný aktualizovaný záznam evidujte zde."
)

EXAM_NO_HEALTH_HINT = (
    "Označte jen důvody mimořádné prohlídky. "
    "Diagnózy a jiné zdravotní údaje se sem nezadávají."
)

TEXT_SPOLECNE_UDAJE = (
    "Kategorie práce a profesní riziko jsou společný výchozí údaj. "
    "U každého období DPN je lze nastavit individuálně. "
    "Ostatní důvody prohlídky platí pro celý úraz."
)

SOUHRN_NENI_VYZHADOVANA = "Mimořádná pracovnělékařská prohlídka není vyžadována."
SOUHRN_VSE_SPLNENO = "Všechny požadované mimořádné prohlídky byly provedeny."
SOUHRN_NELZE = "Délku přerušení nelze spočítat. Povinnost prohlídky se neodvozuje."
SOUHRN_PROBIHA = "DPN probíhá. Povinnost mimořádné prohlídky zatím nevzniká."


def _styl_souhrnu(druh: str) -> str:
    """Stejné stavové barvy jako odznaky bloků, na celou šířku pruhu."""
    barvy = {
        "done": ("#0b5d1e", "#d9f0dd", "#91c79c"),
        "pending": ("#7a4b00", "#fff3cd", "#d6b656"),
        "overdue": ("#842029", "#f8d7da", "#d39a9f"),
        "neutral": ("#334155", "#eef2f6", "#c5d0dc"),
    }
    text, pozadi, okraj = barvy[druh]
    return (
        "font-weight: bold; "
        f"color: {text}; background: {pozadi}; "
        f"border: 1px solid {okraj}; border-radius: 3px; padding: 8px;"
    )


def souhrn_mimoradnych_prohlidek(stavy, rozhodny_den: date | None):
    """Nejzávažnější stav všech období. Zelený verdikt jen při úplném vyhodnocení."""
    if not stavy:
        return None
    if any(not stav.lze_vypocitat for stav in stavy):
        return SOUHRN_NELZE, _styl_souhrnu("neutral")
    nesplnene_po_terminu = False
    nesplnene = 0
    splnene = 0
    probiha = False
    for stav in stavy:
        if stav.probiha:
            probiha = True
            continue
        if not stav.posledni_v_bloku:
            continue
        povinnost = stav.povinnost
        if povinnost is None:
            return SOUHRN_NELZE, _styl_souhrnu("neutral")
        if not povinnost.vyzadovana:
            continue
        if povinnost.splnena:
            splnene += 1
            continue
        nesplnene += 1
        if (
            povinnost.lhuta is not None
            and rozhodny_den is not None
            and povinnost.lhuta < rozhodny_den
        ):
            nesplnene_po_terminu = True
    if nesplnene:
        if nesplnene_po_terminu:
            text = (
                "Mimořádná prohlídka je po termínu. "
                f"Nesplněné prohlídky: {nesplnene}."
            )
            return text, _styl_souhrnu("overdue")
        text = (
            "Mimořádná prohlídka je vyžadována. "
            f"Nesplněné prohlídky: {nesplnene}."
        )
        return text, _styl_souhrnu("pending")
    if probiha:
        return SOUHRN_PROBIHA, _styl_souhrnu("neutral")
    if splnene:
        return SOUHRN_VSE_SPLNENO, _styl_souhrnu("done")
    return SOUHRN_NENI_VYZHADOVANA, _styl_souhrnu("done")

BANNER_STYLE_DEADLINE_WAIT = (
    "font-weight: bold; color: #5c5c5c; background: #f4f4f4; "
    "border: 1px solid #d0d0d0; border-radius: 3px; padding: 8px;"
)

EXAM_DEADLINE_UNTIL_LABEL = (
    "Mimořádnou pracovnělékařskou prohlídku proveďte nejpozději do:"
)
EXAM_DEADLINE_NEED_RETURN = (
    "Pro stanovení termínu zadejte datum skutečného návratu do práce."
)
TEXT_PROHLIDKA_PROVEDENA = "Mimořádná pracovnělékařská prohlídka provedena."
TEXT_SPLNENO_NASLEDNOU = "Splněno následnou prohlídkou."
TEXT_SPLNENO_V_TERMINU = "Splněno v termínu."
TEXT_SPLNENO_PO_TERMINU = "Splněno po termínu."
TEXT_ZADOST_NASLEDNE = (
    "Žádost o následnou prohlídku musí zahrnovat všechny dosud nevypořádané důvody."
)


def signalizace_terminu_prohlidky(
    *,
    lhuta: date | None,
    provedeno: date | None,
    rozhodny_den: date | None,
    nasledna: date | None = None,
) -> tuple[str, str]:
    """Barva a text termínu uvnitř bloku. Výpočet lhůty nemění.

    Oranžová je nesplněná prohlídka před termínem i v den termínu.
    Červená je nesplněná prohlídka po termínu. Zelená je provedená
    nebo následnou prohlídkou vypořádaná povinnost.
    """
    if provedeno is not None:
        return _text_provedene_prohlidky(lhuta, provedeno), _styl_souhrnu("done")
    if nasledna is not None:
        return _text_nasledne_prohlidky(lhuta, nasledna), _styl_souhrnu("done")
    if lhuta is None:
        return EXAM_DEADLINE_NEED_RETURN, BANNER_STYLE_DEADLINE_WAIT
    text = f"{EXAM_DEADLINE_UNTIL_LABEL}\n{ceske_datum(lhuta)}"
    if rozhodny_den is not None and lhuta < rozhodny_den:
        return text, _styl_souhrnu("overdue")
    return text, _styl_souhrnu("pending")


def _text_nasledne_prohlidky(lhuta: date | None, nasledna: date) -> str:
    radky = [TEXT_SPLNENO_NASLEDNOU]
    if lhuta is None:
        radky.append(f"Následná prohlídka: {ceske_datum(nasledna)}")
        return "\n".join(radky)
    radky.append(f"Termín: {ceske_datum(lhuta)} | Následná prohlídka: {ceske_datum(nasledna)}")
    if nasledna > lhuta:
        radky.append(TEXT_SPLNENO_PO_TERMINU)
    else:
        radky.append(TEXT_SPLNENO_V_TERMINU)
    return "\n".join(radky)


def _text_zadosti_nasledne(stav, stavy) -> str:
    """Text jen u pozdějšího bloku, který může uzavřít starší povinnost."""
    if stav.povinnost is None:
        return ""
    for jiny in stavy:
        if jiny is stav or jiny.povinnost is None:
            continue
        if (jiny.blok_zahajeni, jiny.blok_ukonceni or date.min) >= (
            stav.blok_zahajeni,
            stav.blok_ukonceni or date.min,
        ):
            continue
        if jiny.povinnost.vyzadovana and jiny.povinnost.datum_prohlidky is None:
            return TEXT_ZADOST_NASLEDNE
    return ""


def _text_provedene_prohlidky(lhuta: date | None, provedeno: date) -> str:
    radky = [TEXT_PROHLIDKA_PROVEDENA]
    if lhuta is None:
        radky.append(f"Provedeno: {ceske_datum(provedeno)}")
        return "\n".join(radky)
    radky.append(f"Termín: {ceske_datum(lhuta)} | Provedeno: {ceske_datum(provedeno)}")
    if provedeno > lhuta:
        radky.append(TEXT_SPLNENO_PO_TERMINU)
    else:
        radky.append(TEXT_SPLNENO_V_TERMINU)
    return "\n".join(radky)

RESPONSIBILITY_HINT = (
    "Navržený rozsah náhrady je stanovisko zaměstnavatele před řešením "
    "pojistné události. Skutečně uznaný rozsah je výsledná hodnota použitá "
    "při vypořádání. 100 % znamená plnou náhradu zaměstnanci. "
    "Částky odškodnění se zde neevidují."
)

LABEL_PROPOSED_COMPENSATION = "Navržený rozsah náhrady zaměstnanci:"
LABEL_RECOGNIZED_COMPENSATION = "Skutečně uznaný rozsah náhrady zaměstnanci:"
LABEL_REDUCTION = "Krácení náhrady:"
LABEL_COMPENSATION_NOTE = "Poznámka k rozsahu náhrady:"

PERCENT_EMPTY_VALUE = -1
PERCENT_SUFFIX = " %"


class TabPoUkonceniDpn(QWidget):
    """Poslední záložka spisu úrazu – základ fáze po ukončení DPN."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.zvyrazneny_blok = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        self.info_panel = QFrame()
        self.info_panel.setStyleSheet(
            "QFrame { background: #f4f4f4; border: 1px solid #d0d0d0; border-radius: 6px; }"
        )
        info_layout = QVBoxLayout(self.info_panel)
        info_layout.setContentsMargins(10, 8, 10, 8)

        self.info_label = QLabel(DPN_NOT_ENDED_MESSAGE)
        self.info_label.setObjectName("InfoText")
        self.info_label.setWordWrap(True)
        info_layout.addWidget(self.info_label)

        self.sections_widget = QWidget()
        sections_layout = QVBoxLayout(self.sections_widget)
        sections_layout.setContentsMargins(0, 0, 0, 0)
        sections_layout.setSpacing(10)

        self.section_groups: list[QGroupBox] = []
        self.update_group = self._build_zou_update_section()
        self.section_groups.append(self.update_group)
        sections_layout.addWidget(self.update_group)

        care_group = self._build_care_return_section()
        self.section_groups.append(care_group)
        sections_layout.addWidget(care_group)

        mira_group = self._build_responsibility_section()
        self.section_groups.append(mira_group)
        sections_layout.addWidget(mira_group)

        layout.addWidget(self.info_panel)
        layout.addWidget(self.sections_widget)
        layout.addStretch()

        self._dpn_ended = False
        self._dpn_od = None
        self._dpn_do = None
        self._legacy_exam_reason = ""
        self._synchronizuji = False
        self._prehled = None
        self._rozhodny_den: date | None = None
        self._dalsi_bloky: list[BlokPeceObdobi] = []
        self._koncepty: dict = {}
        self._duvod_prvotni = ""
        self._puvodni_aktualizace_povolena = True
        self.set_dpn_ended(False)

    def _build_zou_update_section(self) -> QGroupBox:
        group = QGroupBox(SECTION_AKTUALIZACE_ZAZNAMU)
        form = QFormLayout(group)

        self.overview_hint = QLabel(OVERVIEW_SOURCE_HINT)
        self.overview_hint.setObjectName("MutedText")
        self.overview_hint.setWordWrap(True)
        form.addRow(self.overview_hint)

        self.portal_suip_done = QCheckBox("provedeno")
        self.portal_suip_date = NullableDateEdit()
        portal_row = QWidget()
        portal_layout = QHBoxLayout(portal_row)
        portal_layout.setContentsMargins(0, 0, 0, 0)
        portal_layout.setSpacing(8)
        portal_layout.addWidget(self.portal_suip_done)
        portal_layout.addWidget(QLabel("datum provedení:"))
        portal_layout.addWidget(self.portal_suip_date, 1)

        self.signed_record_done = QCheckBox("zajištěn")
        self.signed_record_date = NullableDateEdit()
        signed_row = QWidget()
        signed_layout = QHBoxLayout(signed_row)
        signed_layout.setContentsMargins(0, 0, 0, 0)
        signed_layout.setSpacing(8)
        signed_layout.addWidget(self.signed_record_done)
        signed_layout.addWidget(QLabel("datum:"))
        signed_layout.addWidget(self.signed_record_date, 1)

        form.addRow("Aktualizace na Portálu SÚIP:", portal_row)
        form.addRow("Podepsaný aktualizovaný záznam:", signed_row)

        for widget in (self.portal_suip_done, self.portal_suip_date):
            widget.setEnabled(False)
        return group

    def _make_ano_ne_row(self) -> tuple[QWidget, QRadioButton, QRadioButton]:
        ano = QRadioButton("Ano")
        ne = QRadioButton("Ne")
        group = QButtonGroup(self)
        group.addButton(ano)
        group.addButton(ne)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(ano)
        layout.addWidget(ne)
        layout.addStretch()
        ano.toggled.connect(self._refresh_care_relevance)
        ne.toggled.connect(self._refresh_care_relevance)
        return row, ano, ne

    def _build_care_return_section(self) -> QGroupBox:
        group = QGroupBox(SECTION_PECE_NAVRA)
        layout = QVBoxLayout(group)
        layout.setSpacing(10)

        exam_group = QGroupBox(SECTION_EXAM_EVALUATION)
        self._exam_form = QFormLayout(exam_group)

        exam_hint = QLabel(EXAM_NO_HEALTH_HINT)
        exam_hint.setObjectName("MutedText")
        exam_hint.setWordWrap(True)
        self._exam_form.addRow(exam_hint)

        self.shared_care_hint = QLabel(TEXT_SPOLECNE_UDAJE)
        self.shared_care_hint.setObjectName("MutedText")
        self.shared_care_hint.setWordWrap(True)
        self._exam_form.addRow(self.shared_care_hint)

        self.work_category = QComboBox()
        self.work_category.addItem("", "")
        for kategorie in KATEGORIE_PRACE:
            self.work_category.addItem(kategorie, kategorie)
        self._exam_form.addRow("Kategorie práce:", self.work_category)

        self.professional_risk = QComboBox()
        self.professional_risk.addItem("", "")
        self.professional_risk.addItem("Ano", RIZIKO_JE)
        self.professional_risk.addItem("Ne", RIZIKO_NENI)
        self._exam_form.addRow("Profesní riziko:", self.professional_risk)

        (
            self.category_1_row,
            self.category_1_no_risk_ano,
            self.category_1_no_risk_ne,
        ) = self._make_ano_ne_row()
        self._exam_form.addRow(
            "Práce kategorie 1 bez profesního rizika:",
            self.category_1_row,
        )

        (
            self.severe_consequences_row,
            self.severe_consequences_ano,
            self.severe_consequences_ne,
        ) = self._make_ano_ne_row()
        self._exam_form.addRow("Úraz měl těžké následky:", self.severe_consequences_row)

        (
            self.unconsciousness_row,
            self.unconsciousness_ano,
            self.unconsciousness_ne,
        ) = self._make_ano_ne_row()
        self._exam_form.addRow(
            "V souvislosti s úrazem došlo k bezvědomí nebo jiné těžké újmě na zdraví:",
            self.unconsciousness_row,
        )

        (
            self.fitness_change_row,
            self.fitness_change_ano,
            self.fitness_change_ne,
        ) = self._make_ano_ne_row()
        self._exam_form.addRow(
            "Existuje důvodný předpoklad změny nebo ztráty zdravotní způsobilosti:",
            self.fitness_change_row,
        )

        self.exam_summary_banner = QLabel()
        self.exam_summary_banner.setObjectName("ExamSummaryBanner")
        self.exam_summary_banner.setWordWrap(True)
        self.exam_summary_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.exam_summary_banner.setMinimumHeight(36)
        self.exam_summary_banner.hide()

        self._return_date_widget = QWidget()
        self._return_form = QFormLayout(self._return_date_widget)
        self._return_form.setContentsMargins(0, 0, 0, 0)
        self.return_date = NullableDateEdit()
        self._return_form.addRow("Datum skutečného návratu do práce:", self.return_date)

        self._exam_followup_widget = QWidget()
        self._exam_followup_form = QFormLayout(self._exam_followup_widget)
        self._exam_followup_form.setContentsMargins(0, 0, 0, 0)

        self.exam_deadline_panel = QFrame()
        self.exam_deadline_panel.setObjectName("ExamDeadlinePanel")
        self.exam_deadline_label = QLabel()
        self.exam_deadline_label.setObjectName("ExamDeadlineLabel")
        self.exam_deadline_label.setWordWrap(True)
        self.exam_deadline_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.exam_deadline_label.setMinimumHeight(36)
        self.exam_deadline_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        deadline_layout = QVBoxLayout(self.exam_deadline_panel)
        deadline_layout.setContentsMargins(0, 0, 0, 0)
        deadline_layout.addWidget(self.exam_deadline_label)
        self._exam_followup_form.addRow(self.exam_deadline_panel)

        self.exam_date = NullableDateEdit()
        self._exam_followup_form.addRow("Prohlídka provedena dne:", self.exam_date)

        self.exam_result = QComboBox()
        self.exam_result.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.exam_result.addItem("", "")
        for label in EXAM_RESULTS:
            self.exam_result.addItem(label, label)
        self._exam_followup_form.addRow("Výsledek prohlídky:", self.exam_result)

        self._return_mode_widget = QWidget()
        self._return_mode_form = QFormLayout(self._return_mode_widget)
        self._return_mode_form.setContentsMargins(0, 0, 0, 0)
        self.return_mode = QComboBox()
        self.return_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.return_mode.addItem("", "")
        for label in RETURN_MODES:
            self.return_mode.addItem(label, label)
        self._return_mode_form.addRow("Způsob návratu:", self.return_mode)

        self.primary_kategorie = QComboBox()
        self.primary_kategorie.addItem("ze společných údajů", "")
        for kategorie in KATEGORIE_PRACE:
            self.primary_kategorie.addItem(kategorie, kategorie)
        self.primary_riziko = QComboBox()
        self.primary_riziko.addItem("ze společných údajů", "")
        self.primary_riziko.addItem("Ano", RIZIKO_JE)
        self.primary_riziko.addItem("Ne", RIZIKO_NENI)
        override = QWidget()
        override_form = QFormLayout(override)
        override_form.setContentsMargins(0, 0, 0, 0)
        override_form.addRow("Kategorie práce pro toto období:", self.primary_kategorie)
        override_form.addRow("Profesní riziko pro toto období:", self.primary_riziko)

        self.primary_pokracovani = QLabel()
        self.primary_pokracovani.setWordWrap(True)
        self.primary_pokracovani.setObjectName("MutedText")
        self.primary_pokracovani.hide()
        self.primary_historie = QLabel()
        self.primary_historie.setWordWrap(True)
        self.primary_historie.setObjectName("MutedText")
        self.primary_historie.hide()
        self.primary_duvod = QLabel()
        self.primary_duvod.setWordWrap(True)
        self.primary_duvod.setObjectName("MutedText")
        self.primary_duvod.hide()
        self.primary_zadost = QLabel()
        self.primary_zadost.setWordWrap(True)
        self.primary_zadost.setObjectName("MutedText")
        self.primary_zadost.hide()

        self.blok_prvotni = RozbalovaciBlok(
            oznaceni="Období DPN",
            stav="—",
            druh="neutral",
            rozbaleny=True,
        )
        for widget in (
            self.primary_pokracovani,
            self.primary_historie,
            self.primary_duvod,
            self.primary_zadost,
            self._return_date_widget,
            self._exam_followup_widget,
            self._return_mode_widget,
            override,
        ):
            self.blok_prvotni.pridej(widget)

        self._dalsi_obdobi = QWidget()
        self._dalsi_layout = QVBoxLayout(self._dalsi_obdobi)
        self._dalsi_layout.setContentsMargins(0, 0, 0, 0)
        self._dalsi_layout.setSpacing(10)

        layout.addWidget(exam_group)
        layout.addWidget(self.exam_summary_banner)
        layout.addWidget(self.blok_prvotni)
        layout.addWidget(self._dalsi_obdobi)

        self.return_mode.currentIndexChanged.connect(self._refresh_care_relevance)
        self.return_date.dateChanged.connect(self._refresh_care_relevance)
        self.work_category.currentIndexChanged.connect(self._sync_volbu_z_kategorie)
        self.professional_risk.currentIndexChanged.connect(self._sync_volbu_z_kategorie)
        self.category_1_no_risk_ano.toggled.connect(self._sync_kategorii_z_volby)
        self.category_1_no_risk_ne.toggled.connect(self._sync_kategorii_z_volby)
        for widget in (
            self.primary_kategorie,
            self.primary_riziko,
            self.exam_result,
        ):
            widget.currentIndexChanged.connect(self._refresh_care_relevance)
        self.exam_date.dateChanged.connect(self._refresh_care_relevance)
        return group

    def _build_percent_spin(self) -> NoWheelSpinBox:
        spin = NoWheelSpinBox()
        spin.setRange(PERCENT_EMPTY_VALUE, PERCENT_MAX)
        spin.setSpecialValueText(" ")
        spin.setSuffix(PERCENT_SUFFIX)
        spin.setValue(PERCENT_EMPTY_VALUE)
        spin.setMaximumWidth(120)
        return spin

    def _percent_value(self, spin: NoWheelSpinBox) -> int | None:
        value = spin.value()
        if value < PERCENT_MIN:
            return None
        return value

    def _set_percent_value(self, spin: NoWheelSpinBox, value: int | None) -> None:
        if value is None:
            spin.setValue(PERCENT_EMPTY_VALUE)
            return
        spin.setValue(value)

    def _build_percent_with_reduction(
        self, reduction_label: QLabel
    ) -> tuple[QWidget, NoWheelSpinBox, QLabel]:
        spin = self._build_percent_spin()
        caption = QLabel(LABEL_REDUCTION)
        caption.setObjectName("MutedText")
        reduction_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.NoTextInteraction
        )
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(spin)
        layout.addWidget(caption)
        layout.addWidget(reduction_label)
        layout.addStretch()
        return row, spin, caption

    def _build_responsibility_section(self) -> QGroupBox:
        group = QGroupBox(SECTION_ROZSAH_NAHRADY)
        form = QFormLayout(group)
        self._responsibility_form = form

        hint = QLabel(RESPONSIBILITY_HINT)
        hint.setObjectName("MutedText")
        hint.setWordWrap(True)
        form.addRow(hint)

        self.proposed_reduction_label = QLabel()
        self.proposed_reduction_label.setObjectName("ProposedReductionLabel")
        self.recognized_reduction_label = QLabel()
        self.recognized_reduction_label.setObjectName("RecognizedReductionLabel")

        proposed_row, self.proposed_percent, self.proposed_reduction_caption = (
            self._build_percent_with_reduction(self.proposed_reduction_label)
        )
        recognized_row, self.recognized_percent, self.recognized_reduction_caption = (
            self._build_percent_with_reduction(self.recognized_reduction_label)
        )
        self.responsibility_note = QTextEdit()
        self.responsibility_note.setFixedHeight(60)

        form.addRow(LABEL_PROPOSED_COMPENSATION, proposed_row)
        form.addRow(LABEL_RECOGNIZED_COMPENSATION, recognized_row)
        form.addRow(LABEL_COMPENSATION_NOTE, self.responsibility_note)

        self.proposed_percent.valueChanged.connect(self._refresh_reduction_display)
        self.recognized_percent.valueChanged.connect(self._refresh_reduction_display)
        self._refresh_reduction_display()
        return group

    def _reduction_text(self, percent: int | None) -> str:
        reduced = reduction_percent(percent)
        if reduced is None:
            return ""
        return f"{reduced}{PERCENT_SUFFIX}"

    def _refresh_reduction_display(self, *_args) -> None:
        proposed = self._percent_value(self.proposed_percent)
        recognized = self._percent_value(self.recognized_percent)
        self.proposed_reduction_label.setText(self._reduction_text(proposed))
        self.recognized_reduction_label.setText(self._reduction_text(recognized))
        show_proposed = proposed is not None
        show_recognized = recognized is not None
        self.proposed_reduction_caption.setVisible(show_proposed)
        self.proposed_reduction_label.setVisible(show_proposed)
        self.recognized_reduction_caption.setVisible(show_recognized)
        self.recognized_reduction_label.setVisible(show_recognized)

    def set_dpn_ended(self, ended: bool) -> None:
        self._dpn_ended = bool(ended)
        self.info_panel.setVisible(not self._dpn_ended)
        self.sections_widget.setVisible(self._dpn_ended)
        self.sections_widget.setEnabled(self._dpn_ended)
        self._nastav_ovladani_aktualizace()
        self._refresh_care_relevance()

    def nastav_puvodni_aktualizaci(self, povolena: bool) -> None:
        """Původní sekce zůstává jen tam, kde nová evidence aktualizací neplatí."""
        self._puvodni_aktualizace_povolena = bool(povolena)
        self._nastav_ovladani_aktualizace()

    def _nastav_ovladani_aktualizace(self) -> None:
        povolena = self._puvodni_aktualizace_povolena
        self.update_group.setVisible(povolena)
        self.update_group.setEnabled(povolena)
        self.portal_suip_done.setEnabled(False)
        self.portal_suip_date.setEnabled(False)
        zapis = povolena and self._dpn_ended
        self.signed_record_done.setEnabled(zapis)
        self.signed_record_date.setEnabled(zapis)

    def set_from_dpn_do(self, dpn_do) -> None:
        self._dpn_do = dpn_do
        self.set_dpn_ended(is_dpn_ended(dpn_do))

    def set_from_dpn_range(self, dpn_od, dpn_do) -> None:
        self._dpn_od = dpn_od
        self.set_from_dpn_do(dpn_do)

    def is_content_active(self) -> bool:
        return self._dpn_ended

    def visible_care_sequence(self) -> tuple[str, ...]:
        """Pořadí viditelných polí návratu a provedení prohlídky."""
        items: list[str] = []
        if self._return_form.isRowVisible(self.return_date):
            items.append("return_date")
        if not self._exam_followup_widget.isHidden():
            items.extend(["exam_deadline", "exam_date", "exam_result"])
        items.append("return_mode")
        return tuple(items)

    def _ano_ne_value(self, ano: QRadioButton, ne: QRadioButton) -> str:
        if ano.isChecked():
            return EXAM_REQUIRED_YES
        if ne.isChecked():
            return EXAM_REQUIRED_NO
        return ""

    def _set_ano_ne_value(
        self, ano: QRadioButton, ne: QRadioButton, value: str
    ) -> None:
        ano.blockSignals(True)
        ne.blockSignals(True)
        ano.setChecked(value == EXAM_REQUIRED_YES)
        ne.setChecked(value == EXAM_REQUIRED_NO)
        ano.blockSignals(False)
        ne.blockSignals(False)

    def _combo_value(self, combo: QComboBox) -> str:
        data = combo.currentData()
        if isinstance(data, str):
            return data
        return (combo.currentText() or "").strip()

    def _set_combo_value(self, combo: QComboBox, value: str) -> None:
        text = (value or "").strip()
        combo.blockSignals(True)
        for index in range(combo.count()):
            if combo.itemData(index) == text or combo.itemText(index) == text:
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
                return
        combo.setCurrentIndex(0)
        combo.blockSignals(False)

    def _raw_dpn_care_return(self) -> dict:
        return {
            CARE_EXAM_REASON: self._legacy_exam_reason,
            CARE_EXAM_DATE: self.exam_date.get_date(),
            CARE_EXAM_RESULT: self._combo_value(self.exam_result),
            CARE_CATEGORY_1_NO_RISK: self._ano_ne_value(
                self.category_1_no_risk_ano, self.category_1_no_risk_ne
            ),
            CARE_SEVERE_CONSEQUENCES: self._ano_ne_value(
                self.severe_consequences_ano, self.severe_consequences_ne
            ),
            CARE_UNCONSCIOUSNESS_OR_SEVERE_HARM: self._ano_ne_value(
                self.unconsciousness_ano, self.unconsciousness_ne
            ),
            CARE_FITNESS_CHANGE_PRESUMED: self._ano_ne_value(
                self.fitness_change_ano, self.fitness_change_ne
            ),
            CARE_RETURN_DATE: self.return_date.get_date(),
            CARE_RETURN_MODE: self._combo_value(self.return_mode),
        }

    def _refresh_care_relevance(self, *_args) -> None:
        state = self.get_dpn_care_return()
        exam_needed = exam_details_relevant(
            state, dpn_od=self._dpn_od, dpn_do=self._dpn_do
        )
        show_return_date = return_date_relevant(state)
        over_8_weeks = state.get(CARE_DPN_OVER_8_WEEKS) == EXAM_REQUIRED_YES
        active = self._dpn_ended

        self._update_exam_deadline_notice(state)
        self._exam_followup_widget.setVisible(exam_needed)
        self._exam_followup_widget.setEnabled(active and exam_needed)

        self.exam_date.setEnabled(active and exam_needed)
        self.exam_result.setEnabled(active and exam_needed)
        self.return_date.setEnabled(active and show_return_date)
        self.category_1_no_risk_ano.setEnabled(active and over_8_weeks)
        self.category_1_no_risk_ne.setEnabled(active and over_8_weeks)

        self._exam_form.setRowVisible(self.category_1_row, over_8_weeks)
        self._return_form.setRowVisible(self.return_date, show_return_date)
        self._obnov_zahlavi_bloku()

    def _update_exam_deadline_notice(self, state: dict) -> None:
        text, styl = signalizace_terminu_prohlidky(
            lhuta=parse_saved_date(state.get(CARE_EXAM_DEADLINE)),
            provedeno=self.exam_date.get_date(),
            rozhodny_den=self._rozhodny_den,
        )
        self.exam_deadline_label.setText(text)
        self.exam_deadline_label.setStyleSheet(styl)

    def get_dpn_record_update(self):
        if not self._puvodni_aktualizace_povolena:
            return BEZ_ZMENY_AKTUALIZACE_ZAZNAMU
        return {
            DPN_RECORD_UPDATE_SIGNED_DONE: self.signed_record_done.isChecked(),
            DPN_RECORD_UPDATE_SIGNED_DATE: self.signed_record_date.get_date(),
        }

    def load_dpn_record_update(self, state: dict | None) -> None:
        data = normalize_dpn_record_update(state) if state else empty_dpn_record_update()
        self.portal_suip_done.setChecked(bool(data[DPN_RECORD_UPDATE_PORTAL_DONE]))
        self.portal_suip_date.set_date_value(parse_saved_date(data[DPN_RECORD_UPDATE_PORTAL_DATE]))
        self.signed_record_done.setChecked(bool(data[DPN_RECORD_UPDATE_SIGNED_DONE]))
        self.signed_record_date.set_date_value(parse_saved_date(data[DPN_RECORD_UPDATE_SIGNED_DATE]))

    def get_dpn_care_return(self) -> dict:
        return evaluate_dpn_care_return(
            self._raw_dpn_care_return(),
            dpn_od=self._dpn_od,
            dpn_do=self._dpn_do,
        )

    def load_dpn_care_return(self, state: dict | None) -> None:
        data = evaluate_dpn_care_return(
            state if state else empty_dpn_care_return(),
            dpn_od=self._dpn_od,
            dpn_do=self._dpn_do,
        )
        self._legacy_exam_reason = data.get(CARE_EXAM_REASON) or ""
        self.return_mode.blockSignals(True)
        self.return_date.blockSignals(True)
        self._set_ano_ne_value(
            self.category_1_no_risk_ano,
            self.category_1_no_risk_ne,
            data[CARE_CATEGORY_1_NO_RISK],
        )
        self._set_ano_ne_value(
            self.severe_consequences_ano,
            self.severe_consequences_ne,
            data[CARE_SEVERE_CONSEQUENCES],
        )
        self._set_ano_ne_value(
            self.unconsciousness_ano,
            self.unconsciousness_ne,
            data[CARE_UNCONSCIOUSNESS_OR_SEVERE_HARM],
        )
        self._set_ano_ne_value(
            self.fitness_change_ano,
            self.fitness_change_ne,
            data[CARE_FITNESS_CHANGE_PRESUMED],
        )
        self.exam_date.set_date_value(parse_saved_date(data[CARE_EXAM_DATE]))
        self._set_combo_value(self.exam_result, data[CARE_EXAM_RESULT])
        self.return_date.set_date_value(parse_saved_date(data[CARE_RETURN_DATE]))
        self._set_combo_value(self.return_mode, data[CARE_RETURN_MODE])
        self.return_mode.blockSignals(False)
        self.return_date.blockSignals(False)
        self._sync_kategorii_z_volby()
        self._refresh_care_relevance()

    def nacti_ulozenou_evidenci(self, accident_id: int | None) -> None:
        """Tabulka má přednost před JSON, jen když řádek opravdu existuje."""
        if accident_id is None:
            return
        evidence = nacist_evidenci_pece(accident_id)
        if evidence.ma_sdilene:
            if evidence.sdilene.kategorie_prace:
                self._set_combo_value(self.work_category, evidence.sdilene.kategorie_prace)
            if evidence.sdilene.profesni_riziko:
                self._set_combo_value(self.professional_risk, evidence.sdilene.profesni_riziko)
            if evidence.sdilene.tezke_nasledky:
                self._set_ano_ne_value(
                    self.severe_consequences_ano,
                    self.severe_consequences_ne,
                    evidence.sdilene.tezke_nasledky,
                )
            if evidence.sdilene.bezvedomi_nebo_tezka_ujma:
                self._set_ano_ne_value(
                    self.unconsciousness_ano,
                    self.unconsciousness_ne,
                    evidence.sdilene.bezvedomi_nebo_tezka_ujma,
                )
            if evidence.sdilene.predpoklad_zmeny_zpusobilosti:
                self._set_ano_ne_value(
                    self.fitness_change_ano,
                    self.fitness_change_ne,
                    evidence.sdilene.predpoklad_zmeny_zpusobilosti,
                )
            self._sync_volbu_z_kategorie()
        prvotni = next((navrat for navrat in evidence.navraty if navrat.prvotni), None)
        if prvotni is not None:
            self._duvod_prvotni = prvotni.duvod_prohlidky
            self._set_combo_value(self.primary_kategorie, prvotni.kategorie_prace)
            self._set_combo_value(self.primary_riziko, prvotni.profesni_riziko)
            self.return_mode.blockSignals(True)
            self.return_date.blockSignals(True)
            self._set_combo_value(self.return_mode, prvotni.zpusob_navratu)
            self.return_date.set_date_value(prvotni.datum_navratu)
            self.exam_date.set_date_value(prvotni.datum_prohlidky)
            self._set_combo_value(self.exam_result, prvotni.vysledek_prohlidky)
            self.return_mode.blockSignals(False)
            self.return_date.blockSignals(False)
        self._koncepty = {
            ("obdobi", navrat.period_id, navrat.zahajeni): self._navrat_na_slovnik(navrat)
            for navrat in evidence.navraty
            if not navrat.prvotni
        }
        self._refresh_care_relevance()

    def obnov_z_editoru(
        self,
        *,
        accident_id: int | None,
        accident_date,
        dpn_od,
        dpn_do,
        opakovane: list,
        rozhodny_den: date,
    ) -> None:
        """Sestaví bloky podle aktuálního návrhu období. Do databáze nezapisuje."""
        self._rozhodny_den = rozhodny_den
        self._sejmout_dalsi_bloky()
        self._prehled = accident_episode_service.prehled_navrhu_dpn(
            accident_id=accident_id,
            accident_date=accident_date,
            dpn_od=dpn_od,
            dpn_do=dpn_do,
            opakovane=opakovane,
            rozhodny_den=rozhodny_den,
        )
        self._sestav_dalsi_bloky()
        self.set_from_dpn_range(dpn_od, dpn_do)

    def zobraz_obdobi(self, period_id: int | None) -> bool:
        """Rozbalí období a posune na něj záložku. Neznámé období nemění."""
        blok = self._blok_obdobi(period_id)
        self.zvyrazneny_blok = blok
        if blok is None:
            return False
        blok.nastav_rozbaleni(True)
        scroll = self._scroll_oblast()
        if scroll is not None:
            scroll.ensureWidgetVisible(blok, 0, 48)
        return True

    def _blok_obdobi(self, period_id: int | None):
        if period_id is None:
            return self.blok_prvotni
        for blok in self._dalsi_bloky:
            if blok.period_id == period_id:
                return blok
        return None

    def _scroll_oblast(self) -> QScrollArea | None:
        parent = self.parent()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                return parent
            parent = parent.parent()
        return None

    def export_pece(self) -> dict:
        navraty = [self._export_prvotni()]
        navraty.extend(blok.export() for blok in self._dalsi_bloky)
        return {"sdilene": self._export_sdilene(), "navraty": navraty}

    def _export_sdilene(self) -> dict:
        return {
            "kategorie_prace": self._combo_value(self.work_category),
            "profesni_riziko": self._combo_value(self.professional_risk),
            "tezke_nasledky": self._ano_ne_value(
                self.severe_consequences_ano, self.severe_consequences_ne
            ),
            "bezvedomi_nebo_tezka_ujma": self._ano_ne_value(
                self.unconsciousness_ano, self.unconsciousness_ne
            ),
            "predpoklad_zmeny_zpusobilosti": self._ano_ne_value(
                self.fitness_change_ano, self.fitness_change_ne
            ),
        }

    def _export_prvotni(self) -> dict:
        return {
            "prvotni": True,
            "period_id": None,
            "zahajeni": self._dpn_od,
            "datum_navratu": self.return_date.get_date(),
            "zpusob_navratu": self._combo_value(self.return_mode),
            "datum_prohlidky": self.exam_date.get_date(),
            "vysledek_prohlidky": self._combo_value(self.exam_result),
            "duvod_prohlidky": self._duvod_prvotni or self._legacy_exam_reason,
            "kategorie_prace": self._combo_value(self.primary_kategorie),
            "profesni_riziko": self._combo_value(self.primary_riziko),
        }

    def _sync_kategorii_z_volby(self, *_args) -> None:
        if self._synchronizuji:
            return
        self._synchronizuji = True
        if self.category_1_no_risk_ano.isChecked():
            self._set_combo_value(self.work_category, "1")
            self._set_combo_value(self.professional_risk, RIZIKO_NENI)
        elif self.category_1_no_risk_ne.isChecked() and self._je_vyjimka_kategorie():
            self._set_combo_value(self.work_category, "")
            self._set_combo_value(self.professional_risk, "")
        self._synchronizuji = False
        self._refresh_care_relevance()

    def _sync_volbu_z_kategorie(self, *_args) -> None:
        if self._synchronizuji:
            return
        self._synchronizuji = True
        if self._je_vyjimka_kategorie():
            self.category_1_no_risk_ano.setChecked(True)
        elif self._combo_value(self.work_category) or self._combo_value(self.professional_risk):
            self.category_1_no_risk_ne.setChecked(True)
        elif self.category_1_no_risk_ano.isChecked():
            self.category_1_no_risk_ano.setChecked(False)
        self._synchronizuji = False
        self._refresh_care_relevance()

    def _je_vyjimka_kategorie(self) -> bool:
        return (
            self._combo_value(self.work_category) == "1"
            and self._combo_value(self.professional_risk) == RIZIKO_NENI
        )

    def _sejmout_dalsi_bloky(self) -> None:
        for blok in self._dalsi_bloky:
            self._koncepty[blok.klic] = blok.export()

    def _sestav_dalsi_bloky(self) -> None:
        while self._dalsi_layout.count():
            item = self._dalsi_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._dalsi_bloky = []
        if self._prehled is None:
            return
        for obdobi in self._prehled.obdobi:
            if obdobi.zdroj == ZDROJ_PRVOTNI:
                continue
            blok = BlokPeceObdobi(prvotni=False)
            blok.nastav_klic(period_id=obdobi.period_id, zahajeni=obdobi.zahajeni)
            data = self._koncepty.get(blok.klic)
            if data is None:
                data = self._koncepty.get(("obdobi", obdobi.period_id, None), {})
            blok.nacti(data or {})
            blok.zmena.connect(self._refresh_care_relevance)
            self._dalsi_bloky.append(blok)
            self._dalsi_layout.addWidget(blok)

    def _navraty_z_formulare(self) -> tuple[NavratObdobiPece, ...]:
        prvotni = self._export_prvotni()
        polozky = [prvotni, *(blok.export() for blok in self._dalsi_bloky)]
        return tuple(self._slovnik_na_navrat(polozka) for polozka in polozky)

    def _slovnik_na_navrat(self, data: dict) -> NavratObdobiPece:
        return NavratObdobiPece(
            prvotni=bool(data.get("prvotni")),
            period_id=data.get("period_id"),
            zahajeni=data.get("zahajeni"),
            datum_navratu=data.get("datum_navratu"),
            zpusob_navratu=data.get("zpusob_navratu") or "",
            datum_prohlidky=data.get("datum_prohlidky"),
            vysledek_prohlidky=data.get("vysledek_prohlidky") or "",
            duvod_prohlidky=data.get("duvod_prohlidky") or "",
            kategorie_prace=data.get("kategorie_prace") or "",
            profesni_riziko=data.get("profesni_riziko") or "",
        )

    def _navrat_na_slovnik(self, navrat: NavratObdobiPece) -> dict:
        return {
            "prvotni": navrat.prvotni,
            "period_id": navrat.period_id,
            "zahajeni": navrat.zahajeni,
            "datum_navratu": navrat.datum_navratu,
            "zpusob_navratu": navrat.zpusob_navratu,
            "datum_prohlidky": navrat.datum_prohlidky,
            "vysledek_prohlidky": navrat.vysledek_prohlidky,
            "duvod_prohlidky": navrat.duvod_prohlidky,
            "kategorie_prace": navrat.kategorie_prace,
            "profesni_riziko": navrat.profesni_riziko,
        }

    def _sdilene_z_formulare(self) -> SpolecneUdajePece:
        data = self._export_sdilene()
        return SpolecneUdajePece(
            kategorie_prace=data["kategorie_prace"],
            profesni_riziko=data["profesni_riziko"],
            tezke_nasledky=data["tezke_nasledky"],
            bezvedomi_nebo_tezka_ujma=data["bezvedomi_nebo_tezka_ujma"],
            predpoklad_zmeny_zpusobilosti=data["predpoklad_zmeny_zpusobilosti"],
        )

    def _nastav_souhrn_prohlidek(self, souhrn) -> None:
        if souhrn is None:
            self.exam_summary_banner.hide()
            self.exam_summary_banner.setText("")
            return
        text, styl = souhrn
        self.exam_summary_banner.setText(text)
        self.exam_summary_banner.setStyleSheet(styl)
        self.exam_summary_banner.show()

    def _obnov_zahlavi_bloku(self) -> None:
        if self._prehled is None:
            self._nastav_souhrn_prohlidek(None)
            return
        stavy = stavy_rezu_pece(
            self._prehled,
            sdilene=self._sdilene_z_formulare(),
            navraty=self._navraty_z_formulare(),
        )
        self._nastav_souhrn_prohlidek(
            souhrn_mimoradnych_prohlidek(stavy, self._rozhodny_den)
        )
        if not stavy:
            return
        prvotni_je_prvni = bool(
            self._prehled.obdobi and self._prehled.obdobi[0].zdroj == ZDROJ_PRVOTNI
        )
        if prvotni_je_prvni:
            self._nastav_zahlavi_prvotni(stavy[0], not stavy[0].posledni_v_bloku, stavy)
            extra_stavy = stavy[1:]
        else:
            extra_stavy = stavy
        for blok, stav in zip(self._dalsi_bloky, extra_stavy):
            self._nastav_zahlavi_bloku(blok, stav, stavy)

    def _nastav_zahlavi_prvotni(self, stav, navazuje_dalsi: bool, stavy) -> None:
        oznaceni, podrobnosti, odznak, druh = self._text_zahlavi(stav)
        self.blok_prvotni._oznaceni = oznaceni
        self.blok_prvotni._nadpis.setText(
            f"{oznaceni} · {podrobnosti}" if podrobnosti else oznaceni
        )
        self.blok_prvotni.odznak.setText(odznak)
        from moduly.kniha_urazu.zobrazeni_aktualizaci_zaznamu import STYL_STAVU

        self.blok_prvotni.odznak.setStyleSheet(STYL_STAVU[druh])
        pokracovani = ""
        if navazuje_dalsi and stav.blok_delka is not None:
            pokracovani = (
                f"{TEXT_NAVZUJE_DALSI} "
                f"od {ceske_datum(stav.blok_zahajeni)} "
                f"v délce {stav.blok_delka} kalendářních dnů."
            )
        self._nastav_poznamku(self.primary_pokracovani, pokracovani)
        self._nastav_poznamku(
            self.primary_historie,
            self._text_historie(stav),
        )
        self._nastav_poznamku(self.primary_duvod, self._text_duvodu(stav))
        self._nastav_poznamku(self.primary_zadost, _text_zadosti_nasledne(stav, stavy))
        if stav.posledni_v_bloku and stav.povinnost is not None and stav.povinnost.vyzadovana:
            text, styl = signalizace_terminu_prohlidky(
                lhuta=stav.povinnost.lhuta,
                provedeno=stav.povinnost.datum_prohlidky,
                rozhodny_den=self._rozhodny_den,
                nasledna=stav.povinnost.nasledna_prohlidka,
            )
            self.exam_deadline_label.setText(text)
            self.exam_deadline_label.setStyleSheet(styl)

    def _nastav_zahlavi_bloku(self, blok: BlokPeceObdobi, stav, stavy) -> None:
        oznaceni, podrobnosti, odznak, druh = self._text_zahlavi(stav)
        blok.nastav_zahlavi(oznaceni, podrobnosti, odznak, druh)
        pokracovani = ""
        if stav.pokracovani:
            pokracovani = TEXT_POKRACOVANI.format(zacatek=ceske_datum(stav.blok_zahajeni))
            if stav.blok_delka is not None:
                pokracovani += f" Celé přerušení trvá {stav.blok_delka} kalendářních dnů."
        lhuta = ""
        styl = BANNER_STYLE_DEADLINE_WAIT
        if stav.povinnost is not None and stav.povinnost.vyzadovana:
            lhuta, styl = signalizace_terminu_prohlidky(
                lhuta=stav.povinnost.lhuta,
                provedeno=stav.povinnost.datum_prohlidky,
                rozhodny_den=self._rozhodny_den,
                nasledna=stav.povinnost.nasledna_prohlidka,
            )
        blok.nastav_texty(
            pokracovani=pokracovani,
            historie=self._text_historie(stav),
            duvod=self._text_duvodu(stav),
            zadost=_text_zadosti_nasledne(stav, stavy),
            lhuta=lhuta,
            styl_lhuty=styl,
        )

    def _text_zahlavi(self, stav) -> tuple[str, str, str, str]:
        konec = "dosud" if stav.ukonceni is None else ceske_datum(stav.ukonceni)
        oznaceni = f"DPN {ceske_datum(stav.zahajeni)} – {konec}"
        delka = stav.delka_rezu or 0
        podrobnosti = f"{delka} kalendářních dnů"
        if not stav.lze_vypocitat:
            return oznaceni, podrobnosti, "Nelze určit", "neutral"
        if stav.probiha:
            return oznaceni, podrobnosti, "Probíhá", "neutral"
        if not stav.posledni_v_bloku:
            return oznaceni, podrobnosti, "Součást přerušení", "neutral"
        povinnost = stav.povinnost
        if povinnost is None or not povinnost.vyzadovana:
            return oznaceni, podrobnosti, "Není povinná", "done"
        if povinnost.splnena_naslednou:
            return oznaceni, podrobnosti, "Splněno následnou prohlídkou", "done"
        if povinnost.splnena:
            return oznaceni, podrobnosti, "Splněno", "done"
        if (
            povinnost.lhuta is not None
            and self._rozhodny_den is not None
            and povinnost.lhuta < self._rozhodny_den
        ):
            return oznaceni, podrobnosti, "Po termínu", "overdue"
        return oznaceni, podrobnosti, "Povinná", "pending"

    def _text_duvodu(self, stav) -> str:
        if not stav.lze_vypocitat:
            return TEXT_NELZE
        if stav.probiha:
            return TEXT_PROBIHA
        if not stav.posledni_v_bloku:
            return TEXT_SOUCAST
        if stav.povinnost is None:
            return ""
        return "\n".join(texty_duvodu_prohlidky(stav.povinnost, self._sdilene_z_formulare()))

    def _text_historie(self, stav) -> str:
        if stav.historicka_prohlidka_rezu is not None:
            return TEXT_HISTORIE.format(datum=ceske_datum(stav.historicka_prohlidka_rezu))
        if (
            stav.povinnost is not None
            and stav.povinnost.historicka_prohlidka is not None
        ):
            return TEXT_HISTORIE.format(
                datum=ceske_datum(stav.povinnost.historicka_prohlidka)
            )
        return ""

    def _nastav_poznamku(self, label: QLabel, text: str) -> None:
        label.setText(text)
        label.setVisible(bool(text))

    def get_dpn_employer_responsibility(self) -> dict:
        return normalize_dpn_employer_responsibility(
            {
                RESP_PROPOSED_PERCENT: self._percent_value(self.proposed_percent),
                RESP_RECOGNIZED_PERCENT: self._percent_value(self.recognized_percent),
                RESP_NOTE: self.responsibility_note.toPlainText(),
            }
        )

    def load_dpn_employer_responsibility(self, state: dict | None) -> None:
        data = (
            normalize_dpn_employer_responsibility(state)
            if state
            else empty_dpn_employer_responsibility()
        )
        self._set_percent_value(self.proposed_percent, data[RESP_PROPOSED_PERCENT])
        self._set_percent_value(self.recognized_percent, data[RESP_RECOGNIZED_PERCENT])
        self.responsibility_note.setPlainText(data[RESP_NOTE])
        self._refresh_reduction_display()
