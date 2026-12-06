# Evaluation Data and Legal Safety Plan (`data/`)

This directory organizes legally safe data sources for evaluating ASR (English <-> Turkish speech recognition) and MT (translation) in **AI Meeting Translation Assistant**.

> **Core Rules:**
> - Real meeting recordings and real personal data are **never used or committed to the repository**.
> - Only the small, PII-free synthetic text dataset (`data/samples/`) is tracked inside the repository.
> - Large audio/text corpora (`data/raw/`) and consented team recordings (`data/recordings/`) remain excluded from Git via `.gitignore`.

---

## 1. Data Directory Layout

```text
data/
├── README.md                              # Source comparison, licenses, and citations (tracked)
├── samples/
│   ├── synthetic_meeting_en_tr.json       # 40 synthetic EN<->TR meeting sentences (tracked)
│   └── synthetic_meeting_en_tr.csv        # CSV representation of the same test set (tracked)
├── scripts/
│   └── download_open_datasets.py          # Safe download/inspection CLI restricted to data/raw/ (tracked)
├── raw/                                   # Downloaded public datasets (.gitignore - UNTRACKED)
└── recordings/                            # Consented team voice recordings (.gitignore - UNTRACKED)
```

---

## 2. Public Dataset Comparison Table (EN <-> TR)

Licenses below were verified against official project / Hugging Face pages; details requiring verification against a specific split or download portal are explicitly marked **to be verified**.

| Dataset | Source Link | License | Size | EN / TR Support | Reference Transcript / Translation | Suitability for Our Use Case |
| --- | --- | --- | --- | --- | --- | --- |
| **Mozilla Common Voice** (Scripted Speech v27.0) | [commonvoice.mozilla.org](https://commonvoice.mozilla.org/) / [Mozilla Data Collective](https://mozilladatacollective.com/) | **CC0-1.0** (Public Domain) | EN: ~3,796 hours (~2,827 validated hours); TR: ~135.77 hours (~130.22 validated hours, ~2.79 GB archive) | Yes (`en` and `tr` separate subsets) | **Transcript:** Yes<br>**Translation:** No | **Very suitable for ASR (WER/CER).** Cannot evaluate MT alone because it lacks parallel translations. |
| **Google FLEURS** | [huggingface.co/datasets/google/fleurs](https://huggingface.co/datasets/google/fleurs) | **CC BY 4.0** | ~10–12 hours per language (~2,000+ sentences); full 102-language raw download ~350 GB | Yes (`en_us` and `tr_tr`, n-way parallel) | **Transcript:** Yes<br>**Translation:** Yes (FLORES n-way parallel sentences) | **Primary end-to-end (ASR + MT) open benchmark.** Suitable for both EN->TR and TR->EN speech recognition and translation evaluation. |
| **CoVoST 2** | [github.com/facebookresearch/covost](https://github.com/facebookresearch/covost) / [facebook/covost2](https://huggingface.co/datasets/facebook/covost2) | **CC0-1.0** *(third-party community ports **to be verified**)* | `en->tr` train: ~427–430 hours; exact `tr->en` split hours/counts **to be verified** after download | Yes (`en->tr` and `tr->en` bidirectional) | **Transcript:** Yes (Common Voice)<br>**Translation:** Yes | **Suitable for bidirectional speech-to-text translation (ST).** Requires pairing with Mozilla Common Voice audio archives. |
| **FLORES+** (formerly FLORES-200) | [openlanguagedata/flores_plus](https://huggingface.co/datasets/openlanguagedata/flores_plus) | **CC BY-SA 4.0** *(gated Hugging Face terms)* | `dev`: 997 sentences, `devtest`: 1,012 sentences (2,009 total, text-only) | Yes (`eng_Latn` and `tur_Latn`) | **Audio/Transcript:** No<br>**Translation:** Yes (professional parallel translation) | **Very suitable for text-only MT (BLEU/chrF) evaluation.** Must stay in local `data/raw/` (never copied into Git) due to gated access terms. |
| **MuST-C** | [ict.fbk.eu/must-c](https://ict.fbk.eu/must-c/) | **CC BY-NC-ND 4.0** *(NonCommercial + NoDerivs)* | ~385–500 hours per language pair (exact Turkish subset hours **to be verified** after portal request) | **EN->TR only** (no `tr->en` audio) | **Transcript:** Yes<br>**Translation:** Yes | **Limited suitability (low priority).** `CC BY-NC-ND 4.0` restrictions and EN->TR-only direction make FLEURS and CoVoST 2 preferable. |

---

## 3. Synthetic Meeting Test Set (`data/samples/`)

[synthetic_meeting_en_tr.json](samples/synthetic_meeting_en_tr.json) and [synthetic_meeting_en_tr.csv](samples/synthetic_meeting_en_tr.csv) contain **40 synthetic meeting sentences** authored from scratch (20 `en->tr`, 20 `tr->en`):

- **Categories:** `greeting` (6), `action_item` (7), `date_time` (7), `numbers` (7), `named_entity` (6), `technical_term` (7).
- **Privacy:** Contains zero real people, real emails, phone numbers, or real meeting transcripts; only fictional identifiers (`Elif`, `Kerem`, `Alex`, `Maya`, `Project Atlas`, `Orion API`) are used.
- **Team Voice Recordings:** Whenever team members record these sentences with their own voice, following the [Team Audio Recording Explicit Consent Form and Protocol](../docs/consent-and-recording-protocol.md) is mandatory.

---

## 4. Download Helper Usage (`data/scripts/download_open_datasets.py`)

```powershell
# List vetted datasets, licenses, and links (no network calls)
.venv\Scripts\python data/scripts/download_open_datasets.py --list

# Validate download plan without writing files (dry-run)
.venv\Scripts\python data/scripts/download_open_datasets.py --dataset fleurs --split test --languages en_us,tr_tr --max-samples 50 --dry-run

# Stream and save only --max-samples records under gitignored data/raw/ (requires 'datasets' package)
.venv\Scripts\python data/scripts/download_open_datasets.py --dataset fleurs --split test --languages en_us,tr_tr --max-samples 50
```

> For safety, the script refuses to write to any path outside `data/raw/`.

---

## 5. Licenses and Citation Guidelines

When reporting evaluation results ([evaluation.md](../docs/evaluation.md)) or presenting benchmarks using any public dataset above, follow its license terms and cite the original publication:

### 1. Mozilla Common Voice (`CC0-1.0`)
- **License:** Public Domain (CC0 1.0 Universal). Free for any purpose; academic citation recommended:
  > Ardila, R., Branson, M., Davis, K., Henretty, M., Kohler, M., Meyer, J., Morais, R., Saunders, L., Tyers, F. M., & Weber, G. (2020). *Common Voice: A Massively-Multilingual Speech Corpus*. LREC 2020.

### 2. Google FLEURS (`CC BY 4.0`)
- **License:** Creative Commons Attribution 4.0 International. Attribution required:
  > Conneau, A., Ma, M., Khanuja, S., Zhang, Y., Axelrod, V., Dalmia, S., Riesa, J., Rivera, C., & Bapna, A. (2023). *FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech*. IEEE SLT 2022.

### 3. CoVoST 2 (`CC0-1.0`)
- **License:** Official Meta AI release under CC0 1.0 Universal (verify license metadata on any third-party wrappers):
  > Wang, C., Wu, A., & Pino, J. (2021). *CoVoST 2 and Massively Multilingual Speech Translation*. Interspeech 2021.

### 4. FLORES+ (`CC BY-SA 4.0`, gated)
- **License:** Creative Commons Attribution-ShareAlike 4.0 International + Hugging Face gated benchmark integrity terms (do not re-host publicly or include in training corpora):
  > NLLB Team et al. (2022) / Open Language Data Initiative (OLDI). *No Language Left Behind / FLORES+ Evaluation Benchmark*.

### 5. MuST-C (`CC BY-NC-ND 4.0`)
- **License:** Creative Commons Attribution-NonCommercial-NoDerivs 4.0 International (non-commercial research/evaluation only, with attribution to FBK and TED Conferences):
  > Di Gangi, M. A., Cattoni, R., Bentivogli, L., Negri, M., & Turchi, M. (2019). *MuST-C: A Multilingual Speech Translation Corpus*. NAACL-HLT 2019.

### 6. Project Synthetic Dataset (`data/samples/`)
- Authored from scratch by the project team for SENG 481; contains no personal data and may be used freely under the repository license.
