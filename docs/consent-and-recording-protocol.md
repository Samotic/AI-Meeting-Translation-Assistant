# Team Audio Recording Explicit Consent Form and Protocol

This document defines the mandatory explicit consent form and handling protocol whenever SENG 481 **AI Meeting Translation Assistant** team members choose to record their own voice for ASR/MT evaluation tests.

> **Strict Rule:** Real meeting recordings, non-course conversations, and voices of non-team third parties must **never** be recorded or used. Signed/completed consent forms and audio recordings must **never** be committed to Git.

---

## 1. Explicit Consent and Information Notice (Blank Template)

**Project Name:** SENG 481 — AI Meeting Translation Assistant  
**Data Custodian / Role:** Project Team (Privacy & Deletion Custodian: R6 — Data / Storage / Security)

### Purpose and Scope

1. Audio recordings will be used **solely** to evaluate speech recognition (ASR) and machine translation (MT) accuracy (`WER`, `CER`, `BLEU`) using the artificial meeting sentences in [the synthetic test set](../data/samples/synthetic_meeting_en_tr.json).
2. Recordings will not be used for commercial purposes, model training/fine-tuning redistribution, or shared with third parties outside the project team.
3. No real personal data, passwords, identity numbers, or confidential organizational information may be spoken during recording.

### Voluntariness and Right to Withdraw

- Participation is strictly voluntary; team members who prefer not to record their voice face no negative consequences (evaluation can rely solely on publicly licensed datasets and synthetic text).
- A participant may withdraw their explicit consent at any time without giving a reason; upon withdrawal, all of their audio files and derived copies will be permanently deleted within **24 hours** at the latest.

### Participant Declaration (Completed copies are stored outside the repository)

- [ ] I have read and understood the information above.
- [ ] I give my **explicit consent** for my voice recordings of synthetic test sentences to be used temporarily for SENG 481 project evaluation.
- [ ] I understand that recordings will never be uploaded to Git and will be deleted after evaluation.

| Field | Value |
| --- | --- |
| Participant Name / Pseudonym Code (`spkXX`) | `______________________________` |
| Date | `____ / ____ / 2026` |
| Signature / Digital Confirmation | `______________________________` |

---

## 2. Recording and Deletion Protocol

| Topic | Rule |
| --- | --- |
| **Who may record?** | Only SENG 481 project team members who have approved the explicit consent form above may record their own voice. No external individuals are recorded. |
| **When and what is recorded?** | Only during scheduled evaluation/demo tests, reading the synthetic sentences from `data/samples/synthetic_meeting_en_tr.json` in a quiet environment. Spontaneous real meetings are never recorded. |
| **Format and anonymization** | Recordings use 16 kHz, mono, 16-bit PCM `.wav` format and non-identifying filenames (e.g., `spk01_syn001.wav`). |
| **Where are recordings stored?** | Strictly locally inside the `.gitignore`-protected `data/recordings/` directory. They are **never** uploaded to Git, Pull Requests, issues, or public cloud links. |
| **Who deletes them and when?** | Within **7 days** after evaluation metrics (`WER` / `BLEU` / latency) are recorded (or within **24 hours** if consent is withdrawn), the **R6 custodian** and the team member holding the local files permanently delete all copies under `data/recordings/` and log completion in team notes. |
