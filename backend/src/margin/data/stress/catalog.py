"""Catalog of common primary care problems used to build synthetic encounters.

Each problem has an ICD-10-CM code, an MDM problem kind, and phrase variants for
each SOAP section. Each plan option carries its own MDM risk level and the data
items (tests ordered or reviewed, etc.) it implies, so a generated note's gold
E/M level can be computed from exactly what was rendered into the text.

`family` groups codes that must not appear together in one encounter
(for example N39.0 and N10, or E11.9 and E11.65), and keeps an injected
"unsupported" code from being a near-duplicate of a documented one.

All content is synthetic and written for this project.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from margin.data.mdm import DataKind as D
from margin.data.mdm import MDMLevel as R
from margin.data.mdm import ProblemKind as K


@dataclass(frozen=True)
class DataItem:
    kind: str
    name: str  # unique key for category-1 counting
    text: str  # sentence rendered into the note


@dataclass(frozen=True)
class PlanOption:
    text: str
    risk: R
    data: tuple[DataItem, ...] = ()


@dataclass(frozen=True)
class ProblemDef:
    code: str
    description: str
    kind: str
    family: str
    chief_complaint: str
    hpi: tuple[str, ...]
    assessment: tuple[str, ...]
    plans: tuple[PlanOption, ...]
    exam: dict[str, tuple[str, ...]] = field(default_factory=dict)
    vitals: dict[str, tuple[float, float]] = field(default_factory=dict)
    pmh: str = ""  # past medical history phrase (chronic only)
    medication: str = ""  # home medication line (chronic only)
    # Kind to use instead when the patient is at high risk of complications from this
    # problem (see Encounter.problem_kind). None: the kind never depends on the patient.
    high_risk_kind: str | None = None

    @property
    def is_chronic(self) -> bool:
        return self.kind in K.CHRONIC

    @property
    def most_severe_kind(self) -> str:
        return self.high_risk_kind or self.kind


@dataclass(frozen=True)
class HistoryOnlyDef:
    """A condition that appears only in PMH and the medication list."""

    code: str
    description: str
    family: str
    pmh: str
    medication: str


# ---------------------------------------------------------------------------
# Reusable data items
# ---------------------------------------------------------------------------

A1C_OK = DataItem(D.TEST_REVIEWED, "a1c", "Hemoglobin A1c from last month reviewed: 6.8%.")
A1C_HIGH = DataItem(D.TEST_REVIEWED, "a1c", "Hemoglobin A1c from last week reviewed: 9.4%, up from 7.6% six months ago.")
LIPIDS = DataItem(D.TEST_REVIEWED, "lipid_panel", "Lipid panel reviewed: LDL 94 mg/dL, HDL 48 mg/dL, triglycerides 140 mg/dL.")
TSH = DataItem(D.TEST_REVIEWED, "tsh", "TSH from two weeks ago reviewed: 2.1 mIU/L.")
BMP_ORDER = DataItem(D.TEST_ORDERED, "bmp", "Ordered basic metabolic panel.")
CMP_ORDER = DataItem(D.TEST_ORDERED, "cmp", "Ordered comprehensive metabolic panel.")
MICROALB_ORDER = DataItem(D.TEST_ORDERED, "urine_microalbumin", "Ordered urine albumin-to-creatinine ratio.")
UA_ORDER = DataItem(D.TEST_ORDERED, "urinalysis", "Urinalysis ordered in clinic: positive leukocyte esterase and nitrites.")
UCX_ORDER = DataItem(D.TEST_ORDERED, "urine_culture", "Urine culture ordered.")
STREP_ORDER = DataItem(D.TEST_ORDERED, "rapid_strep", "Rapid strep antigen test ordered in clinic: negative.")
FLU_ORDER = DataItem(D.TEST_ORDERED, "rapid_flu", "Rapid influenza A/B test ordered in clinic: positive for influenza A.")
ANKLE_XR = DataItem(D.TEST_ORDERED, "ankle_xray", "Ordered right ankle X-ray, 3 views.")
CBC_ORDER = DataItem(D.TEST_ORDERED, "cbc", "Ordered CBC with differential.")
TROPONIN_ORDER = DataItem(D.TEST_ORDERED, "troponin", "Ordered stat troponin.")
CARDS_NOTE = DataItem(D.EXTERNAL_NOTES, "outside_cardiology_note", "Reviewed outside cardiology note and stress test report from last year.")
CXR_INTERP = DataItem(
    D.INDEPENDENT_INTERPRETATION,
    "chest_xray_interp",
    "Independently reviewed chest X-ray images from urgent care yesterday: hyperinflation, no focal consolidation.",
)
CARDS_DISCUSS = DataItem(D.EXTERNAL_DISCUSSION, "cardiology_call", "Discussed management by phone with the on-call cardiologist.")
PULM_DISCUSS = DataItem(D.EXTERNAL_DISCUSSION, "pulmonology_call", "Discussed management by phone with the patient's pulmonologist.")


# ---------------------------------------------------------------------------
# Minor-complaint visits: self-limited or minor problems, plus seasonal allergic
# rhinitis (an acute uncomplicated illness under AMA rules; see its entry)
# ---------------------------------------------------------------------------

MINOR = (
    ProblemDef(
        code="H61.21",
        description="Impacted cerumen, right ear",
        kind=K.MINOR,
        family="cerumen",
        chief_complaint="muffled hearing in the right ear",
        hpi=(
            "Reports muffled hearing and fullness in the right ear for about one week. No ear pain, drainage, or fever.",
            "Notes decreased hearing in the right ear since last week. Denies pain, dizziness, or discharge.",
        ),
        exam={"HEENT": ("Right ear canal occluded by cerumen; tympanic membrane not visualized. Left canal and TM normal.",)},
        assessment=("Impacted cerumen, right ear.", "Right ear cerumen impaction."),
        plans=(
            PlanOption("Recommend OTC carbamide peroxide drops twice daily for 4 days. Return if hearing does not improve.", R.LOW),
            PlanOption("Use OTC ear-wax softening drops for several days, then gentle warm water irrigation at home.", R.LOW),
        ),
    ),
    ProblemDef(
        code="L30.9",
        description="Dermatitis, unspecified",
        kind=K.MINOR,
        family="dermatitis",
        chief_complaint="itchy rash on the forearm",
        hpi=(
            "Reports an itchy rash on the left forearm for 5 days, started after yard work. No fever, spreading, or new medications.",
            "Has had a pruritic patch on the left forearm for about a week. No drainage, pain, or systemic symptoms.",
        ),
        exam={"Skin": ("Erythematous, mildly scaly patch on left forearm, about 4 cm. No vesicles, warmth, or drainage.",)},
        assessment=("Dermatitis of left forearm, likely irritant.", "Localized dermatitis, left forearm."),
        plans=(
            PlanOption("OTC hydrocortisone 1% cream twice daily for up to 7 days. Avoid suspected irritant.", R.LOW),
            PlanOption("Reassurance. Fragrance-free moisturizer and avoidance of irritant. Return if spreading.", R.STRAIGHTFORWARD),
        ),
    ),
    ProblemDef(
        code="S50.861A",
        description="Insect bite (nonvenomous) of right forearm, initial encounter",
        kind=K.MINOR,
        family="insect_bite",
        chief_complaint="bug bite on the right forearm",
        hpi=(
            "Noticed an itchy bump on the right forearm two days ago after being outdoors. No fever, streaking, or spreading redness.",
            "Reports an insect bite on the right forearm from the weekend, itchy but not painful. No systemic symptoms.",
        ),
        exam={"Skin": ("Small erythematous papule with central punctum on right forearm. No streaking, fluctuance, or warmth.",)},
        assessment=("Insect bite, right forearm, without signs of infection.",),
        plans=(
            PlanOption("Cool compresses and OTC cetirizine 10 mg daily as needed for itching. Return for spreading redness or fever.", R.LOW),
        ),
    ),
    # Acute, uncomplicated illness, not a minor problem: the 2021 AMA E/M definition
    # ("a recent or new short-term problem with low risk of morbidity for which
    # treatment is considered ... Examples may include cystitis, allergic rhinitis,
    # or a simple sprain") names allergic rhinitis. It stays in this pool (the
    # minor-complaint visit) so the seeded sampling order doesn't change.
    ProblemDef(
        code="J30.2",
        description="Other seasonal allergic rhinitis",
        kind=K.ACUTE_UNCOMPLICATED,
        family="allergic_rhinitis",
        chief_complaint="sneezing and runny nose",
        hpi=(
            "Reports sneezing, itchy eyes, and clear rhinorrhea for two weeks, similar to past springs. No fever or facial pain.",
            "Has seasonal sneezing and nasal congestion that started with the pollen season. No fever or cough.",
        ),
        exam={"HEENT": ("Pale, boggy nasal turbinates with clear discharge. Mild conjunctival injection. Oropharynx clear.",)},
        assessment=("Seasonal allergic rhinitis.",),
        plans=(
            PlanOption("Start OTC loratadine 10 mg daily and saline nasal rinses during pollen season.", R.LOW),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Acute uncomplicated illness or injury
# ---------------------------------------------------------------------------

ACUTE = (
    # Self-limited or minor, not acute uncomplicated. 2021 AMA E/M: a self-limited or
    # minor problem "runs a definite and prescribed course, is transient in nature, and
    # is not likely to permanently alter health status"; a normally self-limited problem
    # is acute uncomplicated only when it "is not resolving consistent with a definite
    # and prescribed course". This URI is resolving as expected with supportive care.
    # It stays in the acute-visit pool so the seeded sampling order doesn't change.
    ProblemDef(
        code="J06.9",
        description="Acute upper respiratory infection, unspecified",
        kind=K.MINOR,
        family="uri",
        chief_complaint="cold symptoms",
        hpi=(
            "Reports 4 days of nasal congestion, sore throat, and mild cough. Low-grade temperatures at home, now resolved. Eating and drinking well.",
            "Has had runny nose, sneezing, and scratchy throat for 3 days. No shortness of breath or high fevers.",
        ),
        exam={"HEENT": ("Mild nasal mucosal edema with clear rhinorrhea. Oropharynx mildly erythematous without exudate.",)},
        assessment=("Acute viral upper respiratory infection.",),
        plans=(
            PlanOption("Supportive care with fluids and rest. OTC acetaminophen as needed. Return if symptoms persist beyond 10 days.", R.LOW),
        ),
    ),
    ProblemDef(
        code="J02.9",
        description="Acute pharyngitis, unspecified",
        kind=K.ACUTE_UNCOMPLICATED,
        family="pharyngitis",
        chief_complaint="sore throat",
        hpi=(
            "Reports sore throat for 2 days with pain on swallowing. Mild cough. No high fever or rash.",
            "Has had a painful throat since yesterday. Tolerating liquids. No drooling or voice change.",
        ),
        exam={"HEENT": ("Pharynx erythematous without tonsillar exudate. No uvular deviation. Small, nontender anterior cervical nodes.",)},
        assessment=("Acute pharyngitis, likely viral.",),
        plans=(
            PlanOption("Warm salt water gargles and OTC ibuprofen as needed. No antibiotics indicated.", R.LOW, (STREP_ORDER,)),
        ),
    ),
    ProblemDef(
        code="N39.0",
        description="Urinary tract infection, site not specified",
        kind=K.ACUTE_UNCOMPLICATED,
        family="uti",
        chief_complaint="burning with urination",
        hpi=(
            "Reports 2 days of dysuria, urinary frequency, and urgency. No fever, flank pain, or vomiting.",
            "Has burning with urination and frequency since yesterday. Denies fever, back pain, or nausea.",
        ),
        exam={"Abdomen": ("Mild suprapubic tenderness. No costovertebral angle tenderness.",)},
        assessment=("Acute uncomplicated urinary tract infection.",),
        plans=(
            PlanOption("Start nitrofurantoin 100 mg twice daily for 5 days. Increase fluids.", R.MODERATE, (UA_ORDER, UCX_ORDER)),
        ),
    ),
    ProblemDef(
        code="J01.90",
        description="Acute sinusitis, unspecified",
        kind=K.ACUTE_UNCOMPLICATED,
        family="sinusitis",
        chief_complaint="sinus pressure",
        hpi=(
            "Reports 12 days of nasal congestion, facial pressure, and thick nasal discharge that has not improved.",
            "Has had sinus congestion and maxillary pressure for nearly two weeks without improvement. No vision change.",
        ),
        exam={"HEENT": ("Maxillary sinus tenderness bilaterally. Purulent nasal discharge. Oropharynx with postnasal drainage.",)},
        assessment=("Acute sinusitis.", "Acute rhinosinusitis, persistent symptoms beyond 10 days."),
        plans=(
            PlanOption("Start amoxicillin-clavulanate 875 mg twice daily for 7 days. Saline irrigation.", R.MODERATE),
            PlanOption("Saline irrigation and OTC fluticasone nasal spray daily. Return if worsening.", R.LOW),
        ),
    ),
    ProblemDef(
        code="S93.401A",
        description="Sprain of unspecified ligament of right ankle, initial encounter",
        kind=K.ACUTE_UNCOMPLICATED,
        family="ankle_sprain",
        chief_complaint="right ankle injury",
        hpi=(
            "Rolled the right ankle stepping off a curb yesterday. Able to bear weight with pain. No numbness.",
            "Twisted the right ankle playing basketball two days ago. Swelling on the outer ankle. Walking with a limp.",
        ),
        exam={"Musculoskeletal": ("Mild swelling and tenderness over right lateral ankle ligaments. No bony tenderness at malleoli. Neurovascularly intact.",)},
        assessment=("Right ankle sprain.", "Lateral ankle sprain, right."),
        plans=(
            PlanOption("Rest, ice, compression, elevation. Ankle brace. OTC ibuprofen 400 mg every 6 hours as needed.", R.LOW),
            PlanOption("Rest, ice, compression, elevation. OTC ibuprofen as needed. Weight bearing as tolerated.", R.LOW, (ANKLE_XR,)),
        ),
    ),
    ProblemDef(
        code="M54.50",
        description="Low back pain, unspecified",
        kind=K.ACUTE_UNCOMPLICATED,
        family="low_back_pain",
        chief_complaint="low back pain",
        hpi=(
            "Reports low back pain for 5 days after lifting boxes. No leg weakness, numbness, or bowel or bladder changes.",
            "Has had aching lower back pain since moving furniture last week. No radiation, fever, or urinary symptoms.",
        ),
        exam={"Musculoskeletal": ("Paraspinal lumbar tenderness. Negative straight leg raise bilaterally. Strength and reflexes normal.",)},
        assessment=("Acute mechanical low back pain without red flags.",),
        plans=(
            PlanOption("OTC naproxen 220 mg twice daily with food, heat, and home stretching. Stay active.", R.LOW),
            PlanOption("Cyclobenzaprine 5 mg at bedtime as needed for 7 days. Heat and home stretching.", R.MODERATE),
        ),
    ),
    ProblemDef(
        code="J20.9",
        description="Acute bronchitis, unspecified",
        kind=K.ACUTE_UNCOMPLICATED,
        family="bronchitis",
        chief_complaint="cough",
        hpi=(
            "Reports productive cough for 8 days following a cold. No fever, chest pain, or shortness of breath.",
            "Has had a lingering cough with clear sputum for a week. Afebrile. No wheezing at home.",
        ),
        exam={"Respiratory": ("Scattered rhonchi that clear with cough. No wheezes or crackles. Normal work of breathing.",)},
        assessment=("Acute bronchitis, likely viral.",),
        plans=(
            PlanOption("Supportive care, honey, and OTC dextromethorphan as needed. Antibiotics not indicated.", R.LOW),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Acute illness with systemic symptoms
# ---------------------------------------------------------------------------

ACUTE_SYSTEMIC = (
    # Acute uncomplicated by default; acute with systemic symptoms for a high-risk patient.
    # 2021 AMA E/M: an acute illness with systemic symptoms "has a high risk of morbidity
    # without treatment"; for "systemic general symptoms, such as fever, body aches, or
    # fatigue in a minor illness that may be treated to alleviate symptoms, shorten the
    # course of illness, or to prevent complications", use self-limited/minor or acute
    # uncomplicated. High risk follows the CDC's groups at higher risk of flu
    # complications (FLU_HIGH_RISK_AGE, FLU_HIGH_RISK_CODES).
    ProblemDef(
        code="J11.1",
        description="Influenza due to unidentified influenza virus with other respiratory manifestations",
        kind=K.ACUTE_UNCOMPLICATED,
        high_risk_kind=K.ACUTE_SYSTEMIC,
        family="influenza",
        chief_complaint="fever and body aches",
        hpi=(
            "Abrupt onset yesterday of fever to 102.4 F, chills, myalgias, headache, and dry cough. Fatigued and missing work.",
            "Reports high fevers, body aches, and cough starting 36 hours ago. Several coworkers have been sick.",
        ),
        exam={"General": ("Appears fatigued, mildly ill.",), "HEENT": ("Mild pharyngeal erythema. No exudate.",)},
        vitals={"temp": (100.8, 102.2), "hr": (96, 108)},
        assessment=("Influenza with systemic symptoms.", "Influenza-like illness with fever and myalgias."),
        plans=(
            PlanOption("Start oseltamivir 75 mg twice daily for 5 days. Fluids, rest, acetaminophen for fever.", R.MODERATE, (FLU_ORDER,)),
        ),
    ),
    ProblemDef(
        code="L03.115",
        description="Cellulitis of right lower limb",
        kind=K.ACUTE_SYSTEMIC,
        family="cellulitis",
        chief_complaint="red, painful right leg",
        hpi=(
            "Reports 3 days of spreading redness and pain on the right lower leg with chills and a temperature of 100.9 F last night.",
            "Has a warm, painful area on the right shin that has grown since a scrape last week. Felt feverish and achy.",
        ),
        exam={"Skin": ("Right anterior lower leg with 8 x 6 cm area of warm, tender erythema. No fluctuance or crepitus. Borders marked.",)},
        vitals={"temp": (100.2, 101.0), "hr": (92, 102)},
        assessment=("Cellulitis of right lower leg with systemic symptoms.",),
        plans=(
            PlanOption("Start cephalexin 500 mg four times daily for 7 days. Elevate leg. Recheck in 48 hours.", R.MODERATE, (CBC_ORDER,)),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Stable chronic illness
# ---------------------------------------------------------------------------

CHRONIC_STABLE = (
    ProblemDef(
        code="I10",
        description="Essential (primary) hypertension",
        kind=K.CHRONIC_STABLE,
        family="hypertension",
        chief_complaint="blood pressure follow-up",
        hpi=(
            "Hypertension: home readings average 126/78. Taking lisinopril daily without side effects.",
            "Blood pressure well controlled per home log. No headaches, chest pain, or dizziness on lisinopril.",
        ),
        vitals={"sbp": (122, 132), "dbp": (74, 82)},
        assessment=("Essential hypertension, well controlled.", "Hypertension, at goal."),
        plans=(
            PlanOption("Continue lisinopril 10 mg daily. Continue low-sodium diet.", R.MODERATE),
            PlanOption("Continue lisinopril 10 mg daily.", R.MODERATE, (BMP_ORDER,)),
        ),
        pmh="Hypertension",
        medication="Lisinopril 10 mg daily",
    ),
    ProblemDef(
        code="E11.9",
        description="Type 2 diabetes mellitus without complications",
        kind=K.CHRONIC_STABLE,
        family="diabetes",
        chief_complaint="diabetes follow-up",
        hpi=(
            "Type 2 diabetes: checks fasting sugars, mostly 110-130. No hypoglycemia. Taking metformin consistently.",
            "Diabetes is stable on metformin. Denies polyuria, polydipsia, or low blood sugars.",
        ),
        exam={"Extremities": ("Monofilament sensation intact bilaterally. No foot ulcers.",)},
        assessment=("Type 2 diabetes mellitus, controlled, without complications.",),
        plans=(
            PlanOption("Continue metformin 1000 mg twice daily. Repeat A1c in 3 months.", R.MODERATE, (A1C_OK,)),
            PlanOption("Continue metformin 1000 mg twice daily.", R.MODERATE, (A1C_OK, MICROALB_ORDER)),
        ),
        pmh="Type 2 diabetes mellitus",
        medication="Metformin 1000 mg twice daily",
    ),
    ProblemDef(
        code="E78.5",
        description="Hyperlipidemia, unspecified",
        kind=K.CHRONIC_STABLE,
        family="hyperlipidemia",
        chief_complaint="cholesterol follow-up",
        hpi=(
            "Hyperlipidemia: taking atorvastatin nightly. No muscle aches.",
            "Cholesterol managed with atorvastatin. Tolerating well without myalgias.",
        ),
        assessment=("Hyperlipidemia, at goal on statin.",),
        plans=(
            PlanOption("Continue atorvastatin 20 mg nightly.", R.MODERATE, (LIPIDS,)),
        ),
        pmh="Hyperlipidemia",
        medication="Atorvastatin 20 mg nightly",
    ),
    ProblemDef(
        code="E03.9",
        description="Hypothyroidism, unspecified",
        kind=K.CHRONIC_STABLE,
        family="hypothyroidism",
        chief_complaint="thyroid follow-up",
        hpi=(
            "Hypothyroidism: energy is good, no weight changes, taking levothyroxine on an empty stomach.",
            "Thyroid condition stable on levothyroxine. No palpitations, fatigue, or cold intolerance.",
        ),
        exam={"Neck": ("Thyroid not enlarged, no nodules.",)},
        assessment=("Hypothyroidism, euthyroid on replacement.",),
        plans=(
            PlanOption("Continue levothyroxine 75 mcg daily.", R.MODERATE, (TSH,)),
        ),
        pmh="Hypothyroidism",
        medication="Levothyroxine 75 mcg daily",
    ),
    ProblemDef(
        code="K21.9",
        description="Gastro-esophageal reflux disease without esophagitis",
        kind=K.CHRONIC_STABLE,
        family="gerd",
        chief_complaint="reflux follow-up",
        hpi=(
            "GERD: heartburn well controlled on omeprazole. No dysphagia, weight loss, or black stools.",
            "Reflux symptoms rare on daily omeprazole. Denies trouble swallowing.",
        ),
        assessment=("Gastroesophageal reflux disease, controlled.",),
        plans=(
            PlanOption("Continue omeprazole 20 mg daily before breakfast. Avoid late meals.", R.MODERATE),
        ),
        pmh="Gastroesophageal reflux disease",
        medication="Omeprazole 20 mg daily",
    ),
    ProblemDef(
        code="F41.1",
        description="Generalized anxiety disorder",
        kind=K.CHRONIC_STABLE,
        family="anxiety",
        chief_complaint="anxiety follow-up",
        hpi=(
            "Generalized anxiety: feels well controlled on sertraline. GAD-7 today is 4. Sleeping well.",
            "Anxiety symptoms stable on sertraline. Using breathing exercises. GAD-7 today is 5.",
        ),
        exam={"Psychiatric": ("Calm, linear thought process, appropriate affect.",)},
        assessment=("Generalized anxiety disorder, stable.",),
        plans=(
            PlanOption("Continue sertraline 50 mg daily. Continue therapy as scheduled.", R.MODERATE),
        ),
        pmh="Generalized anxiety disorder",
        medication="Sertraline 50 mg daily",
    ),
    ProblemDef(
        code="J45.909",
        description="Unspecified asthma, uncomplicated",
        kind=K.CHRONIC_STABLE,
        family="asthma",
        chief_complaint="asthma follow-up",
        hpi=(
            "Asthma: uses albuterol less than twice a week. No night awakenings or ED visits.",
            "Asthma well controlled. Rare rescue inhaler use, no nocturnal symptoms.",
        ),
        assessment=("Asthma, well controlled.",),
        plans=(
            PlanOption("Continue albuterol HFA 2 puffs every 4-6 hours as needed. Asthma action plan reviewed.", R.MODERATE),
        ),
        pmh="Asthma",
        medication="Albuterol HFA as needed",
    ),
    ProblemDef(
        code="M17.11",
        description="Unilateral primary osteoarthritis, right knee",
        kind=K.CHRONIC_STABLE,
        family="knee_oa",
        chief_complaint="right knee pain follow-up",
        hpi=(
            "Right knee osteoarthritis: stiffness in the morning, manageable with acetaminophen and walking.",
            "Right knee arthritis pain is stable. Walks 20 minutes daily. No locking or giving way.",
        ),
        exam={"Musculoskeletal": ("Right knee with mild crepitus, no effusion. Full range of motion.",)},
        assessment=("Primary osteoarthritis of right knee, stable.",),
        plans=(
            PlanOption("Continue OTC acetaminophen 650 mg up to three times daily as needed and quadriceps strengthening.", R.LOW),
        ),
        pmh="Osteoarthritis, right knee",
        medication="Acetaminophen 650 mg as needed",
    ),
)


# ---------------------------------------------------------------------------
# Chronic illness with exacerbation or progression
# ---------------------------------------------------------------------------

CHRONIC_EXACERBATION = (
    ProblemDef(
        code="E11.65",
        description="Type 2 diabetes mellitus with hyperglycemia",
        kind=K.CHRONIC_EXACERBATION,
        family="diabetes",
        chief_complaint="rising blood sugars",
        hpi=(
            "Type 2 diabetes: fasting sugars now 180-220 over the past two months. Reports increased thirst. Taking metformin.",
            "Blood sugars have been running high, often above 200. More frequent urination. Adherent to metformin.",
        ),
        exam={"Extremities": ("Monofilament sensation intact bilaterally. No foot ulcers.",)},
        assessment=("Type 2 diabetes mellitus with hyperglycemia, worsening control.",),
        plans=(
            PlanOption("Continue metformin 1000 mg twice daily and add empagliflozin 10 mg daily. Diabetes education referral.", R.MODERATE, (A1C_HIGH, CMP_ORDER)),
            PlanOption("Add empagliflozin 10 mg daily to metformin. Recheck in 6 weeks.", R.MODERATE, (A1C_HIGH,)),
        ),
        pmh="Type 2 diabetes mellitus",
        medication="Metformin 1000 mg twice daily",
    ),
    ProblemDef(
        code="J45.901",
        description="Unspecified asthma with (acute) exacerbation",
        kind=K.CHRONIC_EXACERBATION,
        family="asthma",
        chief_complaint="asthma flare",
        hpi=(
            "Asthma: 4 days of increased wheezing and chest tightness after a cold. Using albuterol 4-5 times daily. Waking at night.",
            "Asthma symptoms worsening this week with cough and wheeze. Rescue inhaler several times a day.",
        ),
        exam={"Respiratory": ("Scattered expiratory wheezes bilaterally. Mildly prolonged expiration. Speaking full sentences.",)},
        vitals={"spo2": (95, 97), "hr": (88, 100)},
        assessment=("Asthma with acute exacerbation, mild to moderate.",),
        plans=(
            PlanOption("Prednisone 40 mg daily for 5 days. Start budesonide-formoterol 160/4.5 two puffs twice daily. Albuterol as needed.", R.MODERATE),
        ),
        pmh="Asthma",
        medication="Albuterol HFA as needed",
    ),
    ProblemDef(
        code="I10",
        description="Essential (primary) hypertension",
        kind=K.CHRONIC_EXACERBATION,
        family="hypertension",
        chief_complaint="high blood pressure readings",
        hpi=(
            "Hypertension: home readings averaging 152/96 over the past month despite taking lisinopril daily. No chest pain or vision changes.",
            "Blood pressure has been running above goal at home, mostly 150s/90s, on lisinopril. Asymptomatic.",
        ),
        vitals={"sbp": (148, 158), "dbp": (92, 98)},
        assessment=("Essential hypertension, uncontrolled.", "Hypertension, above goal on current therapy."),
        plans=(
            PlanOption("Increase lisinopril to 20 mg daily. Recheck blood pressure in 4 weeks.", R.MODERATE, (BMP_ORDER,)),
            PlanOption("Add amlodipine 5 mg daily to lisinopril 10 mg. Recheck in 4 weeks.", R.MODERATE),
        ),
        pmh="Hypertension",
        medication="Lisinopril 10 mg daily",
    ),
    ProblemDef(
        code="F32.A",
        description="Depression, unspecified",
        kind=K.CHRONIC_EXACERBATION,
        family="depression",
        chief_complaint="worsening mood",
        hpi=(
            "Depression: mood worse over the past month with low energy and poor sleep. PHQ-9 today is 14, up from 7. Denies suicidal ideation.",
            "Reports increased sadness and loss of interest since the fall. PHQ-9 is 15. No thoughts of self-harm.",
        ),
        exam={"Psychiatric": ("Flat affect, linear thoughts, no suicidal ideation.",)},
        assessment=("Depression, worsening.",),
        plans=(
            PlanOption("Increase sertraline from 50 mg to 100 mg daily. Referral to behavioral health. Safety plan reviewed.", R.MODERATE),
        ),
        pmh="Depression",
        medication="Sertraline 50 mg daily",
    ),
)


# ---------------------------------------------------------------------------
# High complexity: severe exacerbation, or threat to life or bodily function
# ---------------------------------------------------------------------------

HIGH = (
    ProblemDef(
        code="J44.1",
        description="Chronic obstructive pulmonary disease with (acute) exacerbation",
        kind=K.CHRONIC_SEVERE,
        family="copd",
        chief_complaint="worsening shortness of breath",
        hpi=(
            "COPD: 3 days of markedly increased dyspnea, sputum change to green, and wheezing. Short of breath walking across the room.",
            "Breathing much worse over several days, unable to finish sentences at home. Increased sputum. Using nebulizer every 2 hours.",
        ),
        exam={
            "General": ("Mild respiratory distress, speaking in short phrases.",),
            "Respiratory": ("Diffuse expiratory wheezes, diminished breath sounds at bases, accessory muscle use.",),
        },
        vitals={"spo2": (87, 89), "hr": (104, 114), "rr": (24, 28)},
        assessment=("Severe acute exacerbation of COPD with hypoxemia.",),
        plans=(
            PlanOption(
                "Decision regarding hospitalization: given hypoxemia and work of breathing, recommended admission. Arranged direct transfer to the emergency department. Duoneb given in clinic.",
                R.HIGH,
                (CXR_INTERP, PULM_DISCUSS),
            ),
            PlanOption(
                "Decision regarding hospitalization: discussed admission versus close outpatient management. Patient agreed to emergency department transfer for evaluation.",
                R.HIGH,
                (CXR_INTERP,),
            ),
        ),
        pmh="COPD",
        medication="Tiotropium inhaler daily",
    ),
    ProblemDef(
        code="N10",
        description="Acute pyelonephritis",
        kind=K.ACUTE_THREAT,
        family="uti",
        chief_complaint="fever and flank pain",
        hpi=(
            "Reports 2 days of dysuria followed by fever to 102.8 F, right flank pain, and vomiting. Unable to keep fluids down since last night.",
            "Developed shaking chills, right-sided back pain, and repeated vomiting today after several days of urinary burning.",
        ),
        exam={
            "General": ("Appears ill, uncomfortable.",),
            "Abdomen": ("Right costovertebral angle tenderness. Mild suprapubic tenderness. No peritoneal signs.",),
        },
        vitals={"temp": (101.8, 102.9), "hr": (108, 118), "sbp": (98, 106), "dbp": (58, 66)},
        assessment=("Acute pyelonephritis with vomiting and tachycardia, concern for early sepsis.",),
        plans=(
            PlanOption(
                "Decision regarding hospitalization: unable to tolerate oral antibiotics; referred to the emergency department for IV antibiotics and fluids, likely admission.",
                R.HIGH,
                (UA_ORDER, UCX_ORDER, CBC_ORDER),
            ),
        ),
    ),
    ProblemDef(
        code="R07.9",
        description="Chest pain, unspecified",
        kind=K.ACUTE_THREAT,
        family="chest_pain",
        chief_complaint="chest pain",
        hpi=(
            "Reports pressure-like chest pain for 2 hours this morning radiating to the left arm with sweating. Pain now 3/10.",
            "Developed substernal chest tightness while climbing stairs today, lasting 20 minutes, with shortness of breath.",
        ),
        exam={"General": ("Anxious, diaphoretic.",)},
        vitals={"hr": (96, 108)},
        assessment=("Chest pain, concerning for acute coronary syndrome.",),
        plans=(
            PlanOption(
                "Aspirin 325 mg chewed in clinic. Decision regarding hospitalization: transfer to the emergency department by ambulance for evaluation of possible acute coronary syndrome.",
                R.HIGH,
                (CARDS_NOTE, CARDS_DISCUSS, TROPONIN_ORDER),
            ),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Conditions that appear only in history (PMH + medication list)
# ---------------------------------------------------------------------------

HISTORY_ONLY = tuple(
    HistoryOnlyDef(p.code, p.description, p.family, p.pmh, p.medication) for p in CHRONIC_STABLE
) + (
    HistoryOnlyDef("G47.33", "Obstructive sleep apnea (adult) (pediatric)", "osa", "Obstructive sleep apnea", "CPAP nightly"),
    HistoryOnlyDef("M81.0", "Age-related osteoporosis without current pathological fracture", "osteoporosis", "Osteoporosis", "Alendronate 70 mg weekly"),
    HistoryOnlyDef("E55.9", "Vitamin D deficiency, unspecified", "vitamin_d", "Vitamin D deficiency", "Vitamin D3 2000 IU daily"),
    HistoryOnlyDef("K58.9", "Irritable bowel syndrome without diarrhea", "ibs", "Irritable bowel syndrome", "Dicyclomine 10 mg as needed"),
)

# CDC, "People at Higher Risk of Flu Complications": adults 65 and older, and people
# with conditions such as asthma, chronic lung disease (COPD), or diabetes. Only the
# catalog conditions on that list are included (hypertension alone, hyperlipidemia,
# hypothyroidism, GERD, OSA, etc. are not).
FLU_HIGH_RISK_AGE = 65
FLU_HIGH_RISK_CODES = frozenset({"E11.9", "E11.65", "J45.909", "J45.901", "J44.1"})

ALL_PROBLEMS: tuple[ProblemDef, ...] = MINOR + ACUTE + ACUTE_SYSTEMIC + CHRONIC_STABLE + CHRONIC_EXACERBATION + HIGH

DESCRIPTIONS: dict[str, str] = {p.code: p.description for p in ALL_PROBLEMS} | {
    h.code: h.description for h in HISTORY_ONLY
}
FAMILY_BY_CODE: dict[str, str] = {p.code: p.family for p in ALL_PROBLEMS} | {h.code: h.family for h in HISTORY_ONLY}
