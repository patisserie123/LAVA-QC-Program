# Implementation Plan: Pre-Check 1, Warning Status (Yellow ⚠️), Check 4 Update & Check 8 (dclid & fcid)

> **Document Version:** 1.1  
> **Status:** Revised per Review Comments  
> **Target Project:** Lava Digital Group — Banner QC Engine (`QC_Antigravity`)  
> **Applicable Files:** `parser.py`, `models.py`, `qc_engine.py`, `audit_service.py`, `database.py`, `reporter/template.py`, `static/app.js`, `static/style.css`, `static/index.html`

---

## 1. Executive Summary & Core Objectives

This plan details the end-to-end architecture and implementation steps to introduce **Placement ID Pre-Check validation**, **Yellow Warning status (⚠️)**, **Check 4 modification**, and **Check 8 URL Tracking Parameter validation** into the Banner QC Engine.

### Core Objectives:
1. **Wire Placement ID Extraction into Media Plan Parsing (`parser.py`)**:
   - `extract_dcm_placement_id(tag_html)` already exists in `parser.py` and extracts the digits after the final dot `.` before the closing quote in `data-dcm-placement` (because `(\d+)['\"]` requires a closing quote immediately after the digits, earlier dots like `N952192.847587LAVADIGITAL` cannot match).
   - Currently, `extract_dcm_placement_id` is **only** called in `audit_service.py` inside `test_single_tag()`, and is **not** used in `parse_excel_media_plan()`.
2. **Pre-Check 1 (Fast-Fail Gate)**:
   - Use `extract_dcm_placement_id(tag_html)` inside `parse_excel_media_plan()` to validate that the JavaScript Tag Placement ID matches the Excel Media Plan Placement ID.
   - **Fast-Fail Rule:** `ParsedPlacement.pre_check_passed` defaults to `True` in `models.py`. If Pre-Check 1 (or syntax/dimension pre-checks) fails, it is set to `False`, and **browser execution is skipped entirely**.
3. **Check 4 (Text & CTA) Update to Warning (Yellow ⚠️)**:
   - If OCR fails, no text is extracted, or no CTA can be extracted, do **not** fail the placement (no Red ❌).
   - Flag as **“Human verification of CTA required” ⚠️**.
4. **New Check 8 (Tracking Macros & URL Parameters — Yellow ⚠️) in `qc_engine.py`**:
   - Validate `dclid`: `dclid` is valid if it contains either the unexpanded macro (`%edclid!`, `%EDCLID!`, or URL-encoded `%25edclid!`) **or** a valid non-empty expanded click ID (e.g. `CM-h95_typgDFfqIuQUdrmw0HQ`). If `dclid` is missing, empty, or corrupted (e.g., bare `clid!` or `\ufffd`), return warning: `dclid macro not found`.
   - Validate `fcid`: `fcid` must have a non-empty value. If `fcid` is empty or missing, return warning: `fcid is empty`.
   - Any Check 8 issue triggers a **Yellow ⚠️ Warning**.
5. **4-State Tag Verdict Matrix**:
   - **Pass (Green ✅):** `PASS` — 0 Failures and 0 Warnings.
   - **Warning Only (Yellow ⚠️):** `WARNING` — 0 Failures and ≥ 1 Warning (Check 4 and/or Check 8).
   - **Fail Only (Red ❌):** `FAIL` — ≥ 1 Failure and 0 Warnings.
   - **Fail + Warning (Red ❌ + Yellow ⚠️):** `FAIL_WARNING` — ≥ 1 Failure and ≥ 1 Warning simultaneously.

---

## 2. Verdict & Outcome State Architecture

> **Note on Check Execution Order:** In `qc_engine.py`, Checks 1 through 8 are evaluated sequentially in strict chronological order (`1 → 2 → 3 → 4 → 5 → 6 → 7 → 8`). The flowchart below uses explicit sequential edges inside `QC_Evaluation` to preserve this chronological order visually.

```mermaid
flowchart TD
    Start["Parse Excel Row / Tag Input"] --> PC1{"Pre-Check 1: Tag Placement ID == Excel Placement ID?"}
    
    PC1 -- No --> FailPC1["Pre-Check 1 Failed<br/>(Hard Failure ❌)<br/>Fast-Fail: Skip Browser Run"]
    PC1 -- Yes --> PCDim{"Pre-Check Dimensions & Syntax OK?"}
    
    PCDim -- No --> FailPCDim["Pre-Check Failed<br/>(Hard Failure ❌)<br/>Fast-Fail: Skip Browser Run"]
    PCDim -- Yes --> RunBrowser["Launch Playwright Runner<br/>(Impression Sampling & Discovery)"]
    
    RunBrowser --> Check1
    
    subgraph QC_Evaluation ["QC Evaluation Engine (Sequential Checks 1–8)"]
        direction TB
        Check1["Check 1: Load (Hard Failure ❌)"] --> Check2["Check 2: Brand Safety (Hard Failure ❌)"]
        Check2 --> Check3["Check 3: Dimensions (Hard Failure ❌)"]
        Check3 --> Check4["Check 4: Text & CTA OCR (Yellow Warning ⚠️)"]
        Check4 --> Check5["Check 5: CTA Intent & LP Type (Hard Failure ❌)"]
        Check5 --> Check6["Check 6: Vehicle Model Match (Hard Failure ❌)"]
        Check6 --> Check7["Check 7: Vehicle Series Match (Hard Failure ❌)"]
        Check7 --> Check8["Check 8: dclid & fcid Tracking (Yellow Warning ⚠️)"]
    end
    
    Check8 --> VerdictCalc{"Compute Placement Verdict"}
    
    VerdictCalc -- "Failures > 0 and Warnings == 0" --> StateRed["FAIL (❌ FAIL)"]
    VerdictCalc -- "Failures > 0 and Warnings > 0" --> StateRedYellow["FAIL_WARNING (❌ FAIL ⚠️)"]
    VerdictCalc -- "Failures == 0 and Warnings > 0" --> StateYellow["WARNING (⚠️ WARNING)"]
    VerdictCalc -- "Failures == 0 and Warnings == 0" --> StateGreen["PASS (✅ PASS)"]
```

### Truth Table for Tag Status

| Condition | Hard Failures (`failures`) | Warnings (`warnings`) | Placement `verdict` | UI / Report Display | Summary Bucket |
|---|---|---|---|---|---|
| **Clean Pass** | 0 | 0 | `PASS` | `✅ PASS` | Passed |
| **Warning Only** | 0 | ≥ 1 | `WARNING` | `⚠️ WARNING` | Warnings |
| **Hard Fail Only** | ≥ 1 | 0 | `FAIL` | `❌ FAIL` | Failed |
| **Fail + Warning** | ≥ 1 | ≥ 1 | `FAIL_WARNING` | `❌ FAIL ⚠️` | Warnings + Failed |

> **Count Invariant:** `Passed + Warnings + Failed + (Warnings + Failed) == Total Placements`

---

## 3. Detailed Component Implementation

### Component 1: Placement ID Extraction & Pre-Check 1 (`parser.py`)

#### 1.1 Existing Placement ID Extraction (`parser.py`)
In DCM ad tags, `data-dcm-placement` has the structure:
```html
data-dcm-placement='N952192.847587LAVADIGITAL.VN/B36796573.457100080'
data-dcm-rendering-mode='script'
```
* **Existing behavior:** `DCM_PLACEMENT_PATTERN = re.compile(r"data-dcm-placement=['\"][^'\"]*?\.(\d+)['\"]", re.IGNORECASE)` already extracts `457100080` because `(\d+)['\"]` requires a closing quote immediately after the digits, so earlier dots (e.g. `847587` followed by `L`) cannot match.
* **Current gap:** `extract_dcm_placement_id(tag_html)` is only called in `audit_service.py` (`test_single_tag`) and is **not** called in `parse_excel_media_plan()` for Pre-Check 1.
* **Enhancement:** Keep the regex (or use greedy `[^'\"]*\.(\d+)['\"]` for clarity) and add a BeautifulSoup `rpartition(".")` fallback inside `extract_dcm_placement_id(tag_html)` for resilience.

#### 1.2 Pre-Check 1: Media Plan vs Tag Placement ID Matching
In `models.py`, `ParsedPlacement.pre_check_passed` defaults to `True`. Inside `parse_excel_media_plan()` (after constructing `parsed`), run Pre-Check 1 alongside syntax and dimension pre-checks. If any pre-check fails, `parsed.pre_check_passed` is set to `False`; otherwise it remains `True`:
```python
# 0. Pre-Check 1: Tag Placement ID matches Excel Placement ID
tag_pid = extract_dcm_placement_id(tag_html)
parsed.pre_check_tag_placement_id = tag_pid

if tag_pid is None:
    parsed.pre_check_passed = False
    err_msg = "Pre-Check 1: Unable to extract Placement ID from JavaScript tag (missing or invalid data-dcm-placement attribute)."
    parsed.pre_check_error = parsed.pre_check_error or err_msg
    parsed.failures.append(err_msg)
elif tag_pid != placement_id:
    parsed.pre_check_passed = False
    err_msg = (
        f"Pre-Check 1 (Placement ID Mismatch): The declared Placement ID in the Excel file is {placement_id}. "
        f"The JavaScript tag declares {tag_pid}. These values do not match. The tag will not be executed."
    )
    parsed.pre_check_error = parsed.pre_check_error or err_msg
    parsed.failures.append(err_msg)
```
* **Fast-Fail Guarantee:** Because `parsed.pre_check_passed` is `False`, `audit_service.py` skips Playwright execution completely and returns `verdict = "FAIL"`.

---

### Component 2: Domain Model Enhancements (`models.py`)

Update dataclasses to support `warnings`, `pre_check_tag_placement_id`, `check_folder_path`, and the 4-state verdict:
```python
@dataclass
class ParsedPlacement:
    # Existing fields...
    pre_check_passed: bool = True  # Remains True unless a pre-check sets it to False
    pre_check_tag_placement_id: Optional[int] = None
    warnings: list[str] = field(default_factory=list)

@dataclass
class Creative:
    # Existing fields...
    warnings: list[str] = field(default_factory=list)

@dataclass
class Placement:
    # Existing fields...
    verdict: str                        # 'PASS' | 'WARNING' | 'FAIL' | 'FAIL_WARNING'
    warnings: list[str] = field(default_factory=list)
    pre_check_tag_placement_id: Optional[int] = None

@dataclass
class CheckReport:
    # Existing fields...
    check_result: str                   # 'PASS' | 'WARNING' | 'FAIL' | 'FAIL_WARNING'
    warning_placements: int = 0
    fail_warning_placements: int = 0
    check_folder_path: Optional[str] = None
```

---

### Component 3: QC Evaluation Engine (`qc_engine.py`)

All check evaluators (Checks 1 through 8) live directly in `qc_engine.py`. Both `failures: list[str] = []` and `warnings: list[str] = []` are top-level lists in `evaluate_placement_checks`.

#### 3.1 Check 4 Modification (Yellow ⚠️)
Convert all Check 4 failures (OCR failure, empty text, or no matching CTA) into warnings appended to `warnings`:
```python
# ── Check 4: Text Extraction & CTA Presence (Yellow Warning ⚠️) ──
ocr_status = getattr(c, "ocr_status", "not_run")
if ocr_status == "failed":
    msg = (
        f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
        f"(OCR engine failure: {c.ocr_error or 'unknown error'})"
    )
    warnings.append(msg)
    c.warnings.append(msg)
elif not c.extracted_texts:
    msg = (
        f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
        f"(No text extracted from banner screenshot)"
    )
    warnings.append(msg)
    c.warnings.append(msg)
else:
    full_ocr_text = " ".join(c.extracted_texts)
    if not has_cta_match(full_ocr_text, campaign_type):
        msg = (
            f"⚠️ Check 4 (Text & CTA): Creative {c_id}: Human verification of CTA required. "
            f"(No '{campaign_type}' CTA detected in extracted text)"
        )
        warnings.append(msg)
        c.warnings.append(msg)
```

#### 3.2 Check 8 Implementation (`dclid` & `fcid` — Yellow ⚠️)
Placed directly inside `qc_engine.py` right after Check 7:
* **`dclid` rule:** Valid if `dclid` has either `%edclid!` (case-insensitive, or URL-encoded `%25edclid!`) **or** a non-empty expanded click ID. Note: inspecting `parsed.query` directly with regex avoids Python's `parse_qs` decoding raw `%ed` into `\ufffd` (`clid!`). Bare/corrupted `clid!` or `\ufffd` is **invalid**. Combined into a single conditional returning `"dclid macro not found"`.
* **`fcid` rule:** Valid if `fcid` has a non-empty value; if empty or missing, returns `"fcid is empty"`.

```python
# ── Check 8: URL Tracking Parameters (dclid & fcid — Yellow Warning ⚠️) ──
if not c.landing_page_url:
    msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: dclid macro not found (no landing page URL)"
    warnings.append(msg)
    c.warnings.append(msg)
    msg_fcid = f"⚠️ Check 8 (Tracking): Creative {c_id}: fcid is empty (no landing page URL)"
    warnings.append(msg_fcid)
    c.warnings.append(msg_fcid)
else:
    parsed_lp = urlparse(c.landing_page_url)
    raw_query = parsed_lp.query

    # 8a. dclid check (single combined conditional):
    # Acceptable: '%edclid!', '%EDCLID!', '%25edclid!', or non-empty expanded value.
    # Invalid: missing, empty, bare 'clid!', or replacement char '\ufffd'.
    dclid_match = re.search(r"(?:^|&)dclid=([^&]*)", raw_query, re.IGNORECASE)
    dclid_val = dclid_match.group(1).strip() if dclid_match else ""
    if not dclid_val or "\ufffd" in dclid_val or dclid_val.lower() == "clid!":
        msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: dclid macro not found"
        warnings.append(msg)
        c.warnings.append(msg)

    # 8b. fcid check: must have a non-empty value
    fcid_match = re.search(r"(?:^|&)fcid=([^&]*)", raw_query, re.IGNORECASE)
    fcid_val = fcid_match.group(1).strip() if fcid_match else ""
    if not fcid_val:
        msg = f"⚠️ Check 8 (Tracking): Creative {c_id}: fcid is empty"
        warnings.append(msg)
        c.warnings.append(msg)
```

#### 3.3 4-State Verdict Calculation (`qc_engine.py`)
```python
def evaluate_placement_checks(
    placement: Placement,
    target_model: str,
    campaign_type: str,
) -> tuple[str, list[str], list[str]]:
    """
    Evaluates Checks 1 through 8 on a placement.
    Returns (verdict, failures, warnings).
    verdict is 'PASS', 'WARNING', 'FAIL', or 'FAIL_WARNING'.
    """
    failures: list[str] = []
    warnings: list[str] = []

    if not placement.pre_check_passed:
        return "FAIL", list(placement.failures), []

    # ... Checks 1 through 8 ...

    if failures and warnings:
        verdict = "FAIL_WARNING"
    elif failures:
        verdict = "FAIL"
    elif warnings:
        verdict = "WARNING"
    else:
        verdict = "PASS"

    return verdict, failures, warnings
```

---

### Component 4: Audit Service & Single Tag Runner (`audit_service.py`)

1. **`test_single_tag()`**:
   - Unpack 3-tuple: `verdict, check_failures, check_warnings = evaluate_placement_checks(...)`.
   - Set `placement.verdict = verdict`, `placement.failures = check_failures`, `placement.warnings = check_warnings`.
   - Populate `CheckReport` counts (`passed_placements`, `warning_placements`, `failed_placements`, `fail_warning_placements`) and `check_result = placement.verdict`.
2. **`run_full_audit()`**:
   - Unpack 3-tuple in `process_placement()` and attach `placement_obj.warnings = warnings`.
   - Compute mutually exclusive counts so they sum to `total`:
     ```python
     total = len(final_placements)
     passed = sum(1 for p in final_placements if p.verdict == "PASS")
     warning_only = sum(1 for p in final_placements if p.verdict == "WARNING")
     failed_only = sum(1 for p in final_placements if p.verdict == "FAIL")
     fail_warning = sum(1 for p in final_placements if p.verdict == "FAIL_WARNING")

     has_fail = (failed_only + fail_warning) > 0
     has_warn = (warning_only + fail_warning) > 0
     if has_fail and has_warn:
         overall_verdict = "FAIL_WARNING"
     elif has_fail:
         overall_verdict = "FAIL"
     elif has_warn:
         overall_verdict = "WARNING"
     else:
         overall_verdict = "PASS"
     ```
   - Set `check_folder_path=str(check_dir.resolve())` on `CheckReport` and include `"warning_placements": warning_only`, `"fail_warning_placements": fail_warning`, `"failed_placements": failed_only` in `report_dict["summary"]` and SSE events (`campaign_complete`, `complete`).

---

### Component 5: Database & SQLite Index (`database.py`)

1. **Schema Migration in `init_db()`**:
   - Update `checks.check_result` constraint to `CHECK (check_result IN ('PASS', 'WARNING', 'FAIL', 'FAIL_WARNING'))` (migrating existing `checks` table if needed via table rebuild or relaxed check).
   - Add `warning_placements INTEGER DEFAULT 0` and `fail_warning_placements INTEGER DEFAULT 0` columns to `checks` if not present.
2. Update `insert_check()` to accept `warning_placements: int = 0` and `fail_warning_placements: int = 0`.

---

### Component 6: Markdown & JSON Reports (`reporter/template.py`)

1. **Check Folder Full Path at Beginning of Document**:
   - At the very top of `summary_campaign{id}_check{num}.md` (right below the title / metadata header), include the full resolved path to that check's folder:
     ```markdown
     - **Check Folder:** `/Users/.../output/36796573/checks/1`
     ```
     (Using `report.check_folder_path`, or `str(output_path.parent.resolve())` as fallback when `output_path` is provided.)
2. **4-State Verdict & Warnings Display**:
   - Map verdicts to display badges:
     - `PASS` → `✅ PASS`
     - `WARNING` → `⚠️ WARNING`
     - `FAIL` → `❌ FAIL`
     - `FAIL_WARNING` → `❌ FAIL ⚠️`
   - Update summary counts table so `Passed + Warnings + Failed + Warnings + Failed == Total`.
   - Render a dedicated **Warnings (Human Verification / Tracking ⚠️)** section for each placement that has `p.warnings`, alongside **Failures** (so `FAIL_WARNING` placements show both their hard failures and their warnings clearly).
3. **JSON Report Contract**:
   - Each placement in `report_campaign{id}_check{num}.json` includes `"warnings": [...]`.
   - Summary block includes `"passed_placements"`, `"warning_placements"`, `"failed_placements"`, `"fail_warning_placements"`.

---

### Component 7: UI & Dashboard Updates (`static/app.js`, `static/style.css`, `static/index.html`)

1. **CSS Badge Styles (`static/style.css`)**:
   ```css
   .verdict-badge.warning {
     background: #fef3c7;
     color: #b45309;
     border: 1px solid #f59e0b;
   }
   .verdict-badge.fail-warning {
     background: #fee2e2;
     color: #991b1b;
     border: 2px solid #f59e0b;
   }
   ```
2. **Live Counter Banner (`static/index.html` & `static/app.js`)**:
   - Update `#progress-counts` to show all 4 mutually exclusive buckets so the sum equals total placements:
     `✅ X Passed | ⚠️ Y Warnings | ❌ Z Failed | ❌⚠️ W Warnings + Failed`
   - Update badge helper in `static/app.js`:
     - `PASS` → `✅ PASS` (class `pass`)
     - `WARNING` → `⚠️ WARNING` (class `warning`)
     - `FAIL` → `❌ FAIL` (class `fail`)
     - `FAIL_WARNING` → `❌ FAIL ⚠️` (class `fail-warning`)
3. **Table Display in `renderPlacementRow` (`static/app.js`)**:
   - Render both `p.failures` (red list) and `p.warnings` (yellow/amber list with ⚠️) in the placement details cell so simultaneous Red + Yellow is immediately visible.

---

## 4. Verification & Testing Strategy

1. **`parser.py` Tests**:
   - `test_extract_dcm_placement_id_complex_url()`: Verify `457100080` is extracted from `N952192.847587LAVADIGITAL.VN/B36796573.457100080`.
   - `test_pre_check_1_placement_id_mismatch()`: Verify mismatch between Excel row ID and tag ID sets `pre_check_passed = False` and skips browser execution.
2. **`qc_engine.py` Tests**:
   - `test_check_4_ocr_failure_triggers_yellow()`: Verify OCR failure / missing CTA returns `verdict="WARNING"`, warning contains `⚠️` and `"Human verification of CTA required"`, and `failures == []`.
   - `test_check_8_dclid_valid_cases()`: Verify `%edclid!`, `%EDCLID!`, `%25edclid!`, and expanded token (e.g., `CM-h95_typgDFfqIuQUdrmw0HQ`) all **pass** Check 8 without warnings.
   - `test_check_8_dclid_invalid_cases()`: Verify missing `dclid`, empty `dclid=`, `clid!`, or `\ufffdclid!` return `"dclid macro not found"`.
   - `test_check_8_fcid()`: Verify non-empty `fcid` passes; missing or empty `fcid=` returns `"fcid is empty"`.
   - `test_4_state_verdicts()`:
     - Clean tag → `PASS`
     - Warning only (Check 4 or Check 8) → `WARNING`
     - Hard fail only (Check 2/3/5/6/7) → `FAIL`
     - Hard fail + Warning simultaneously → `FAIL_WARNING`
3. **Reporter & Pipeline Integration Tests**:
   - Verify `summary_campaign{id}_check{num}.md` starts with the full check folder path.
   - Verify `Passed + Warnings + Failed + Warnings+Failed == Total`.

---

## 5. Execution Steps & Phasing

1. **Phase 1:** `models.py` & `parser.py` (Add `warnings`, `pre_check_tag_placement_id`, and Pre-Check 1 in `parse_excel_media_plan`).
2. **Phase 2:** `qc_engine.py` (Convert Check 4 to Yellow warning, implement Check 8 directly in `qc_engine.py`, implement 4-state verdict `PASS` / `WARNING` / `FAIL` / `FAIL_WARNING`).
3. **Phase 3:** `audit_service.py` & `database.py` (Unpack 3-tuple, compute mutually exclusive 4-bucket counts, update SQLite schema).
4. **Phase 4:** `reporter/template.py` (Add full check folder path at top of summary, render warnings & 4-state badges).
5. **Phase 5:** `static/index.html`, `static/style.css`, `static/app.js` (4-bucket counter, warning/fail-warning badges, table warning list).
6. **Phase 6:** Update & expand tests in `tests/` and run `.venv/bin/pytest`.
