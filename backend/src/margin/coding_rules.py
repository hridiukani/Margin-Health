"""Coding rules shared by every prompt that levels a visit or assigns ICD-10-CM codes.

The ACI drafting prompt and the review agent prompt both include these, so the
gold labels and the agent are held to identical rules. The E/M level itself is
always computed from the MDM elements by margin.data.mdm, never taken from the model.
"""

MDM_RULES = """Code the visit note as an ESTABLISHED PATIENT OFFICE VISIT (CPT 99212-99215), leveled by medical decision making (MDM) under the 2021 AMA E/M guidelines. Rate each MDM element as one of: straightforward, low, moderate, high.
- problems: number and complexity of problems addressed at this visit.
- data: amount and complexity of data reviewed and analyzed (tests ordered or reviewed, external notes, independent interpretation, discussion with an external physician).
- risk: risk of complications from patient management (e.g. OTC drugs = low, prescription drug management = moderate, decision regarding hospitalization or major surgery = high).
The visit level is the highest level met by at least two of the three elements."""

ICD10_RULES = """ICD-10-CM coding rules:
- Code only conditions the note supports as assessed, monitored, evaluated, or treated at this visit.
- Use the most specific code the documentation supports. Do not invent details.
- Do not code "rule out", "possible", or "suspected" diagnoses; code the documented symptoms instead.
- Do not code signs or symptoms that are integral to a confirmed diagnosis.
- Do not code family history conditions as the patient's own conditions."""
