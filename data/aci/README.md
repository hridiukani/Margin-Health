# ACI-Bench dataset

This is Margin's headline benchmark: 207 clinical visit notes from ACI-Bench, each paired with a reference coding and a submitted claim.

## Source and license

- **Corpus:** ACI-Bench, https://github.com/wyim/aci-bench, pinned to commit `b909b2bb9cf1d19de08df15cddde7bd0179665e4` (`data/challenge_data`, all five splits).
- **License:** Creative Commons Attribution 4.0 (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/
- **Citation:** Yim W, Fu Y, Ben Abacha A, Snider N, Lin T, Yetisgen M. *ACI-BENCH: a Novel Ambient Clinical Intelligence Dataset for Benchmarking Automatic Visit Note Generation.* Nature Scientific Data, 2023. https://www.nature.com/articles/s41597-023-02487-3
- **No real patient data:** the paper says the encounters were role-played (a doctor with a volunteer patient) or written by medical annotators for demonstration purposes, with imaginary EHR details. Domain experts (medical scribes or physicians) checked and rewrote the notes.

## Changes from the source

- The note text is copied verbatim and never edited. Encounter IDs (`D2N001`–`D2N207`) are kept as `note_id`.
- The dialogues are dropped.
- Reference codings, review status, and submitted claims are Margin's own additions.

## Files

| File | Contents |
| --- | --- |
| `source_notes.jsonl` | Extracted notes with source IDs, split, and subset |
| `reference_coding.jsonl` | LLM-drafted reference coding with supporting quotes; `verified` flips to true after human review |
| `notes.jsonl` | Notes plus submitted claims (shared schema) |
| `labels.jsonl` | Gold labels (shared schema) |
| `raw/` | Downloaded CSVs (gitignored) |
