// static/app.js
// Front-end controller for Lava Digital Group - Banner QC Engine

document.addEventListener('DOMContentLoaded', () => {
  // DOM Elements
  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('file-input');
  const stagedCard = document.getElementById('staged-card');
  const stagedFileName = document.getElementById('staged-file-name');
  const stagedSummary = document.getElementById('staged-summary');
  const btnStartAudit = document.getElementById('btn-start-audit');
  const btnEditCheck = document.getElementById('btn-edit-check');
  const btnCancelStaged = document.getElementById('btn-cancel-staged');
  const editCheckModal = document.getElementById('edit-check-modal');
  const btnCloseEditCheckModal = document.getElementById('btn-close-edit-check-modal');
  const btnCancelEditCheck = document.getElementById('btn-cancel-edit-check');
  const btnApplyEditCheck = document.getElementById('btn-apply-edit-check');
  const editCheckSelectAllCheckbox = document.getElementById('edit-check-select-all-checkbox');
  const editCheckWorksheetList = document.getElementById('edit-check-worksheet-list');
  const editCheckCountLabel = document.getElementById('edit-check-count-label');
  const btnIncConcurrency = document.getElementById('btn-inc-concurrency');
  const btnDecConcurrency = document.getElementById('btn-dec-concurrency');
  const concurrencyVal = document.getElementById('concurrency-val');

  // Single Tag Elements
  const singleTagContainer = document.getElementById('single-tag-container');
  const btnAddTag = document.getElementById('btn-add-tag');
  const btnTestTag = document.getElementById('btn-test-tag');
  const tagTestProgress = document.getElementById('tag-test-progress');
  const tagTestStatus = document.getElementById('tag-test-status');
  const tagTestPct = document.getElementById('tag-test-pct');
  const tagTestProgressFill = document.getElementById('tag-test-progress-fill');
  let defaultModel = 'Ranger';
  let defaultSeries = 'XLS';
  let officialModelsList = [];
  let officialSeriesList = [];
  let seriesByModelMap = {};

  // Job Warning / Conflict Modal Elements
  const activeJobWarningModal = document.getElementById('active-job-warning-modal');
  const btnCloseJobWarningModal = document.getElementById('btn-close-job-warning-modal');
  const btnKeepCurrentAudit = document.getElementById('btn-keep-current-audit');
  const btnConfirmCancelAndRun = document.getElementById('btn-confirm-cancel-and-run');
  const activeJobWarningText = document.getElementById('active-job-warning-text');
  const activeJobWarningStatus = document.getElementById('active-job-warning-status');
  let pendingAction = null;

  // Live Results Elements
  const liveSection = document.getElementById('live-results-section');
  const liveRunTitle = document.getElementById('live-run-title');
  const liveRunSubtitle = document.getElementById('live-run-subtitle');
  const liveVerdictBadge = document.getElementById('live-verdict-badge');
  const progressBarFill = document.getElementById('progress-bar-fill');
  const progressText = document.getElementById('progress-text');
  const progressCounts = document.getElementById('progress-counts');
  const btnCancelAudit = document.getElementById('btn-cancel-audit');
  const cancelStatusNotice = document.getElementById('cancel-status-notice');
  let liveCampaignsContainer = document.getElementById('live-campaigns-container');

  function ensureLiveCampaignsContainer() {
    if (!liveCampaignsContainer) {
      liveCampaignsContainer = document.getElementById('live-campaigns-container');
    }
    if (!liveCampaignsContainer && liveSection) {
      const legacyTable = liveSection.querySelector('#live-table');
      if (legacyTable && legacyTable.parentElement) {
        legacyTable.parentElement.style.display = 'none';
      }
      const legacyActions = liveSection.querySelector('#report-action-buttons');
      if (legacyActions) {
        legacyActions.style.display = 'none';
      }
      liveCampaignsContainer = document.createElement('div');
      liveCampaignsContainer.id = 'live-campaigns-container';
      liveCampaignsContainer.className = 'live-campaigns-container';
      liveSection.appendChild(liveCampaignsContainer);
    }
    return liveCampaignsContainer;
  }

  // Campaigns Tree Elements
  const campaignsTree = document.getElementById('campaigns-tree');
  const btnRefreshCampaigns = document.getElementById('btn-refresh-campaigns');

  // Modals
  const modalSummary = document.getElementById('modal-summary');
  const modalSummaryContent = document.getElementById('modal-summary-content');
  const modalSummaryTitle = document.getElementById('modal-summary-title');
  const btnCloseModal = document.getElementById('btn-close-modal');
  const btnDismissModal = document.getElementById('btn-dismiss-modal');
  const btnDownloadSummary = document.getElementById('btn-download-summary');
  const btnCopySummary = document.getElementById('btn-copy-summary');

  // OCR Error Modal Elements
  const ocrErrorModal = document.getElementById('ocr-error-modal');
  const ocrErrorContext = document.getElementById('ocr-error-context');
  const ocrErrorExplanation = document.getElementById('ocr-error-explanation');
  const ocrErrorDetailBox = document.getElementById('ocr-error-detail-box');
  const ocrGeminiKeySection = document.getElementById('ocr-gemini-key-section');
  const ocrGeminiKeyInput = document.getElementById('ocr-gemini-key-input');
  const btnToggleOcrKeyVis = document.getElementById('btn-toggle-ocr-key-vis');
  const ocrGeminiKeyStatus = document.getElementById('ocr-gemini-key-status');
  const btnIgnoreOcrError = document.getElementById('btn-ignore-ocr-error');
  const btnCloseOcrModal = document.getElementById('btn-close-ocr-modal');
  const btnSaveOcrGeminiKey = document.getElementById('btn-save-ocr-gemini-key');

  // Gemini API Key Settings Modal Elements
  const btnGeminiApiKey = document.getElementById('btn-gemini-api-key');
  const geminiApiKeyModal = document.getElementById('gemini-api-key-modal');
  const btnCloseGeminiKeyModal = document.getElementById('btn-close-gemini-key-modal');
  const btnCancelGeminiKeyModal = document.getElementById('btn-cancel-gemini-key-modal');
  const btnSaveGeminiKeyModal = document.getElementById('btn-save-gemini-key-modal');
  const geminiKeyFirstOpenBanner = document.getElementById('gemini-key-first-open-banner');
  const currentGeminiKeyDisplay = document.getElementById('current-gemini-key-display');
  const btnToggleCurrentKeyVis = document.getElementById('btn-toggle-current-key-vis');
  const btnDeleteGeminiKey = document.getElementById('btn-delete-gemini-key');
  const newGeminiKeyInput = document.getElementById('new-gemini-key-input');
  const btnToggleNewKeyVis = document.getElementById('btn-toggle-new-key-vis');
  const geminiKeyModalStatus = document.getElementById('gemini-key-modal-status');

  function wireVisibilityToggle(btn, input) {
    if (!btn || !input) return;
    btn.addEventListener('click', () => {
      if (input.type === 'password') {
        input.type = 'text';
        btn.textContent = 'Hide';
      } else {
        input.type = 'password';
        btn.textContent = 'Show';
      }
    });
  }

  // State
  let stagedPath = null;
  let stagedUploadData = null;
  let availableWorksheets = [];
  let selectedWorksheets = [];
  let concurrency = 8;
  let currentSummaryMd = '';
  let currentSummaryFilename = 'summary.md';
  let currentReportJson = null;
  let campaignsById = new Map();
  let eventSource = null;
  let activeJobId = null;
  let activeJobType = null;
  let lastDisplayedJobId = null;
  const DISMISSED_LIVE_JOB_STORAGE_KEY = 'dismissedLiveJobId';
  let singleTagProgressTimer = null;
  let auditStats = { total: 0, completed: 0, passed: 0, warning: 0, failed: 0, fail_warning: 0 };
  let ocrErrorPopupShownForRun = false;

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatCheckDateTimeUtc7(isoString) {
    if (!isoString) return '—';
    let str = String(isoString).trim();
    if (!/[Zz]|[+-]\d{2}:?\d{2}$/.test(str)) {
      str += 'Z';
    }
    const d = new Date(str);
    if (isNaN(d.getTime())) return isoString;
    const utc7 = new Date(d.getTime() + 7 * 3600 * 1000);
    const YYYY = utc7.getUTCFullYear();
    const MM = String(utc7.getUTCMonth() + 1).padStart(2, '0');
    const DD = String(utc7.getUTCDate()).padStart(2, '0');
    const HH = String(utc7.getUTCHours()).padStart(2, '0');
    const min = String(utc7.getUTCMinutes()).padStart(2, '0');
    const ss = String(utc7.getUTCSeconds()).padStart(2, '0');
    return `${YYYY}-${MM}-${DD} Time: ${HH}:${min}:${ss} (UTC+7)`;
  }

  function getVerdictBadgeClass(verdict) {
    if (verdict === 'PASS') return 'pass';
    if (verdict === 'WARNING') return 'warning';
    if (verdict === 'FAIL_WARNING') return 'fail-warning';
    if (verdict === 'CANCELLED') return 'cancelled';
    if (verdict === 'PENDING') return 'pending';
    return 'fail';
  }

  function getVerdictBadgeLabel(verdict) {
    if (verdict === 'PASS') return '✅ PASS';
    if (verdict === 'WARNING') return '⚠️ WARNING';
    if (verdict === 'FAIL_WARNING') return '❌ FAIL ⚠️';
    if (verdict === 'CANCELLED') return '🚫 CANCELLED';
    if (verdict === 'PENDING') return 'PENDING';
    if (verdict === 'SERVER_LOST') return '❌ FAIL (SERVER LOST)';
    return '❌ FAIL';
  }

  function getVerdictIcon(verdict) {
    if (verdict === 'PASS') return '✅';
    if (verdict === 'WARNING') return '⚠️';
    if (verdict === 'FAIL_WARNING') return '❌⚠️';
    if (verdict === 'CANCELLED') return '🚫';
    return '❌';
  }

  function setJobControlsRunning(isRunning, jobType = null, status = 'RUNNING') {
    if (btnStartAudit) {
      btnStartAudit.disabled = false;
      btnStartAudit.textContent = 'Start Full Campaign Audit';
    }
    if (btnTestTag) {
      btnTestTag.disabled = false;
      btnTestTag.textContent = 'Test Tag (In-Memory)';
    }
    const isCancelling = status === 'CANCEL_REQUESTED' || status === 'CANCELLING';
    if (btnCancelAudit) {
      btnCancelAudit.style.display = isRunning ? 'inline-flex' : 'none';
      btnCancelAudit.disabled = isCancelling;
      btnCancelAudit.textContent = isCancelling ? 'Cancelling...' : 'Cancel';
    }
  }

  function showJobWarningModal(targetType, onConfirmCallback) {
    if (!activeJobWarningModal) return;
    pendingAction = onConfirmCallback;

    if (activeJobWarningStatus) {
      activeJobWarningStatus.style.display = 'none';
      activeJobWarningStatus.textContent = '';
    }
    if (btnConfirmCancelAndRun) {
      btnConfirmCancelAndRun.disabled = false;
      btnConfirmCancelAndRun.textContent = targetType === 'TAG_AUDIT'
        ? 'Cancel Current Check & Run Tag Test'
        : 'Cancel Current Check & Run Audit';
    }
    if (btnKeepCurrentAudit) {
      btnKeepCurrentAudit.disabled = false;
    }
    if (activeJobWarningText) {
      if (targetType === 'TAG_AUDIT') {
        activeJobWarningText.textContent =
          'An audit is currently running. Starting this single-tag test will cancel the active check and run the tag test instead.';
      } else {
        activeJobWarningText.textContent =
          'An audit is currently running. Starting this new audit will cancel the active check and run the new audit instead.';
      }
    }
    activeJobWarningModal.style.display = 'flex';
  }

  function closeJobWarningModal() {
    if (activeJobWarningModal) {
      activeJobWarningModal.style.display = 'none';
    }
    pendingAction = null;
    if (activeJobWarningStatus) {
      activeJobWarningStatus.style.display = 'none';
      activeJobWarningStatus.textContent = '';
    }
    if (btnConfirmCancelAndRun) {
      btnConfirmCancelAndRun.disabled = false;
    }
    if (btnKeepCurrentAudit) {
      btnKeepCurrentAudit.disabled = false;
    }
  }

  if (btnCloseJobWarningModal) btnCloseJobWarningModal.addEventListener('click', closeJobWarningModal);
  if (btnKeepCurrentAudit) btnKeepCurrentAudit.addEventListener('click', closeJobWarningModal);
  if (activeJobWarningModal) {
    activeJobWarningModal.addEventListener('click', (e) => {
      if (e.target === activeJobWarningModal) closeJobWarningModal();
    });
  }

  async function cancelActiveJobAndExecute(newActionCallback) {
    if (!activeJobId) {
      closeJobWarningModal();
      await newActionCallback();
      return;
    }

    if (activeJobWarningStatus) {
      activeJobWarningStatus.textContent = 'Cancelling active check...';
      activeJobWarningStatus.style.display = 'block';
    }
    if (btnConfirmCancelAndRun) {
      btnConfirmCancelAndRun.disabled = true;
      btnConfirmCancelAndRun.textContent = 'Cancelling...';
    }
    if (btnKeepCurrentAudit) {
      btnKeepCurrentAudit.disabled = true;
    }

    try {
      await fetch(`/api/jobs/${encodeURIComponent(activeJobId)}/cancel`, { method: 'POST' });

      // Poll until job releases lock
      const maxAttempts = 25;
      for (let i = 0; i < maxAttempts; i++) {
        await new Promise((r) => setTimeout(r, 200));
        const res = await fetch('/api/jobs/current');
        if (res.ok) {
          const current = await res.json();
          if (!current || !current.job_id || !['RUNNING', 'CANCEL_REQUESTED', 'CANCELLING'].includes(current.status)) {
            break;
          }
        }
      }

      closeJobWarningModal();
      activeJobId = null;
      await newActionCallback();
    } catch (err) {
      console.error('Failed to cancel active check:', err);
      if (activeJobWarningStatus) {
        activeJobWarningStatus.textContent = `Error cancelling: ${err.message}`;
        activeJobWarningStatus.style.display = 'block';
      }
      if (btnConfirmCancelAndRun) {
        btnConfirmCancelAndRun.disabled = false;
        btnConfirmCancelAndRun.textContent = 'Retry Cancel & Run';
      }
      if (btnKeepCurrentAudit) {
        btnKeepCurrentAudit.disabled = false;
      }
    }
  }

  if (btnConfirmCancelAndRun) {
    btnConfirmCancelAndRun.addEventListener('click', async () => {
      if (typeof pendingAction === 'function') {
        const action = pendingAction;
        await cancelActiveJobAndExecute(action);
      } else {
        closeJobWarningModal();
      }
    });
  }

  async function requestCancelActiveJob(triggerBtn) {
    if (!activeJobId) return;
    const btns = [btnCancelAudit].filter(Boolean);
    btns.forEach((b) => {
      b.disabled = true;
      b.textContent = 'Cancelling...';
    });

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 10000);

    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(activeJobId)}/cancel`, {
        method: 'POST',
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Cancel request failed');
      }
      if (cancelStatusNotice) {
        cancelStatusNotice.textContent = 'Cancellation requested. Stopping active browser contexts and writing partial report...';
        cancelStatusNotice.style.display = 'block';
      }
    } catch (err) {
      clearTimeout(timeoutId);
      if (cancelStatusNotice) {
        cancelStatusNotice.textContent = err.name === 'AbortError'
          ? 'Cancellation taking longer than expected. Retrying...'
          : `Cancellation error: ${err.message}`;
        cancelStatusNotice.style.display = 'block';
      }
      btns.forEach((b) => {
        b.disabled = false;
        b.textContent = 'Retry Cancel';
      });
    }
  }

  if (btnCancelAudit) {
    btnCancelAudit.addEventListener('click', () => requestCancelActiveJob(btnCancelAudit));
  }

  // ─────────────────────────────────────────────────────────────
  // 1. FILE UPLOAD & DROPZONE
  // ─────────────────────────────────────────────────────────────

  dropzone.addEventListener('click', () => fileInput.click());

  dropzone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropzone.classList.add('dragover');
  });

  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragover'));

  dropzone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropzone.classList.remove('dragover');
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  });

  fileInput.addEventListener('change', (e) => {
    if (e.target.files && e.target.files[0]) {
      handleFileUpload(e.target.files[0]);
    }
  });

  function updateStagedSummaryText() {
    if (!stagedSummary || !stagedUploadData) return;
    const totalWs = availableWorksheets.length;
    const selectedWs = selectedWorksheets.length;
    const selectedSet = new Set(selectedWorksheets);

    const allPlacements = Array.isArray(stagedUploadData.placements) ? stagedUploadData.placements : [];
    const selectedPlacements = allPlacements.filter((p) => selectedSet.has(p.sheet_name));
    const allCampaigns = Array.isArray(stagedUploadData.campaigns) ? stagedUploadData.campaigns : [];
    const selectedCampaigns = allCampaigns.filter(
      (c) => Array.isArray(c.sheets) && c.sheets.some((s) => selectedSet.has(s))
    );

    const pCount = selectedPlacements.length;
    const cCount = selectedCampaigns.length;
    const pLabel = pCount === 1 ? 'placement' : 'placements';
    const cLabel = cCount === 1 ? 'campaign' : 'campaigns';

    if (totalWs > 1) {
      if (cCount > 0) {
        stagedSummary.textContent = `(${selectedWs} of ${totalWs} worksheets selected · ${pCount} ${pLabel} in ${cCount} ${cLabel})`;
      } else if (pCount > 0) {
        stagedSummary.textContent = `(${selectedWs} of ${totalWs} worksheets selected · ${pCount} ${pLabel})`;
      } else {
        stagedSummary.textContent = `(${selectedWs} of ${totalWs} worksheets selected)`;
      }
    } else if (stagedUploadData.total_placements > 0) {
      stagedSummary.textContent = `(${stagedUploadData.total_placements} ${stagedUploadData.total_placements === 1 ? 'placement' : 'placements'}, ${stagedUploadData.campaign_name || `Campaign ${stagedUploadData.campaign_id}`})`;
    } else {
      stagedSummary.textContent = `(1 worksheet ready to validate)`;
    }
  }

  function updateEditCheckModalControls() {
    if (!editCheckWorksheetList) return;
    const boxes = Array.from(editCheckWorksheetList.querySelectorAll('input[type="checkbox"]'));
    const checkedCount = boxes.filter((b) => b.checked).length;
    if (editCheckCountLabel) {
      editCheckCountLabel.textContent = `${checkedCount} of ${boxes.length} worksheets selected`;
    }
    if (editCheckSelectAllCheckbox) {
      editCheckSelectAllCheckbox.checked = boxes.length > 0 && checkedCount === boxes.length;
      editCheckSelectAllCheckbox.indeterminate = checkedCount > 0 && checkedCount < boxes.length;
    }
    if (btnApplyEditCheck) {
      btnApplyEditCheck.disabled = checkedCount === 0;
    }
  }

  function openEditCheckModal() {
    if (!editCheckModal || !editCheckWorksheetList) return;
    editCheckWorksheetList.innerHTML = '';
    const selectedSet = new Set(selectedWorksheets);
    availableWorksheets.forEach((wsName, idx) => {
      const label = document.createElement('label');
      label.className = 'edit-check-worksheet-item';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.value = wsName;
      cb.checked = selectedSet.has(wsName);
      cb.id = `edit-check-ws-${idx}`;
      cb.addEventListener('change', updateEditCheckModalControls);
      const span = document.createElement('span');
      span.textContent = wsName;
      label.appendChild(cb);
      label.appendChild(span);
      editCheckWorksheetList.appendChild(label);
    });
    updateEditCheckModalControls();
    editCheckModal.style.display = 'flex';
  }

  function closeEditCheckModal() {
    if (editCheckModal) editCheckModal.style.display = 'none';
  }

  if (btnEditCheck) {
    btnEditCheck.addEventListener('click', openEditCheckModal);
  }
  if (btnCloseEditCheckModal) {
    btnCloseEditCheckModal.addEventListener('click', closeEditCheckModal);
  }
  if (btnCancelEditCheck) {
    btnCancelEditCheck.addEventListener('click', closeEditCheckModal);
  }
  if (editCheckModal) {
    editCheckModal.addEventListener('click', (e) => {
      if (e.target === editCheckModal) closeEditCheckModal();
    });
  }
  if (editCheckSelectAllCheckbox) {
    editCheckSelectAllCheckbox.addEventListener('change', () => {
      if (!editCheckWorksheetList) return;
      const checked = editCheckSelectAllCheckbox.checked;
      editCheckWorksheetList.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
        cb.checked = checked;
      });
      updateEditCheckModalControls();
    });
  }
  if (btnApplyEditCheck) {
    btnApplyEditCheck.addEventListener('click', () => {
      if (!editCheckWorksheetList) return;
      const next = Array.from(editCheckWorksheetList.querySelectorAll('input[type="checkbox"]:checked'))
        .map((cb) => cb.value);
      if (next.length === 0) return;
      selectedWorksheets = next;
      updateStagedSummaryText();
      closeEditCheckModal();
    });
  }

  async function handleFileUpload(file) {
    const formData = new FormData();
    formData.append('file', file);

    dropzone.querySelector('.dropzone-text').innerHTML = `Uploading & parsing <strong>${file.name}</strong>...`;

    try {
      const res = await fetch('/api/upload', {
        method: 'POST',
        body: formData,
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Upload failed');
      }

      const data = await res.json();
      stagedPath = data.staged_path;
      stagedUploadData = data;
      availableWorksheets = Array.isArray(data.worksheets) ? data.worksheets : [];
      selectedWorksheets = [...availableWorksheets];
      stagedFileName.textContent = data.filename;
      if (btnEditCheck) {
        btnEditCheck.style.display = availableWorksheets.length > 1 ? '' : 'none';
      }
      updateStagedSummaryText();

      stagedCard.style.display = 'flex';
      dropzone.style.display = 'none';
      if (btnStartAudit) {
        btnStartAudit.disabled = false;
        btnStartAudit.textContent = 'Start Full Campaign Audit';
      }
    } catch (err) {
      alert(`Error reading file: ${err.message}`);
    } finally {
      dropzone.querySelector('.dropzone-text').innerHTML =
        '<strong>Drag & Drop Excel File Here</strong>, or <span>click to browse</span> (.xlsx)';
    }
  }

  // Allow drag & drop directly onto staged card to replace sheet seamlessly
  stagedCard.addEventListener('dragover', (e) => {
    e.preventDefault();
    stagedCard.classList.add('dragover');
  });

  stagedCard.addEventListener('dragleave', () => stagedCard.classList.remove('dragover'));

  stagedCard.addEventListener('drop', (e) => {
    e.preventDefault();
    stagedCard.classList.remove('dragover');
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  });

  btnIncConcurrency.addEventListener('click', () => {
    if (concurrency < 32) concurrency += 2;
    concurrencyVal.textContent = concurrency;
  });

  btnDecConcurrency.addEventListener('click', () => {
    if (concurrency > 1) concurrency -= 2;
    concurrencyVal.textContent = concurrency;
  });

  // ─────────────────────────────────────────────────────────────
  // 2. AUDIT EXECUTION & SSE STREAM
  // ─────────────────────────────────────────────────────────────

  async function executeStartAudit() {
    if (!stagedPath) return;

    const formData = new FormData();
    formData.append('staged_path', stagedPath);
    formData.append('concurrency', concurrency);
    if (availableWorksheets.length > 1) {
      formData.append('selected_sheets', JSON.stringify(selectedWorksheets));
    }

    await launchAudit('/api/audit', formData);
  }

  async function launchAudit(url, body) {
    btnStartAudit.disabled = true;
    btnStartAudit.textContent = 'Starting Engine...';

    try {
      const res = await fetch(url, { method: 'POST', body });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Failed to start audit');
      }
      const jobId = data.job_id;
      activeJobId = jobId;
      lastDisplayedJobId = jobId;
      try { localStorage.removeItem(DISMISSED_LIVE_JOB_STORAGE_KEY); } catch (_) {}
      activeJobType = 'EXCEL';

      // Reset Live Results view
      resetLiveResults();
      setJobControlsRunning(true, 'EXCEL', 'RUNNING');
      liveSection.style.display = 'block';
      liveSection.scrollIntoView({ behavior: 'smooth' });

      startSSEStream(jobId);
    } catch (err) {
      alert(`Failed to start audit: ${err.message}`);
      setJobControlsRunning(false);
    }
  }

  window.rerunCampaign = function (campaignId) {
    const run = () => launchAudit(`/api/campaigns/${campaignId}/rerun`);
    if (activeJobId) {
      showJobWarningModal('EXCEL', run);
    } else {
      run();
    }
  };

  btnStartAudit.addEventListener('click', () => {
    if (!stagedPath) return;
    if (activeJobId) {
      showJobWarningModal('EXCEL', () => executeStartAudit());
    } else {
      executeStartAudit();
    }
  });

  if (btnCancelStaged) {
    btnCancelStaged.addEventListener('click', () => {
      stagedPath = null;
      stagedUploadData = null;
      availableWorksheets = [];
      selectedWorksheets = [];
      if (btnEditCheck) btnEditCheck.style.display = 'none';
      closeEditCheckModal();
      if (fileInput) fileInput.value = '';
      stagedCard.style.display = 'none';
      dropzone.style.display = '';
    });
  }

  let liveCampaignStates = {};

  function resetLiveResults() {
    const container = ensureLiveCampaignsContainer();
    if (container) container.innerHTML = '';
    liveCampaignStates = {};
    progressBarFill.style.width = '0%';
    liveVerdictBadge.className = 'verdict-badge pending';
    liveVerdictBadge.textContent = 'RUNNING';
    if (cancelStatusNotice) {
      cancelStatusNotice.style.display = 'none';
      cancelStatusNotice.textContent = '';
    }
    auditStats = { total: 0, completed: 0, passed: 0, warning: 0, failed: 0, fail_warning: 0 };
    ocrErrorPopupShownForRun = false;
  }

  function wipeLiveScreen(dismissedJobId = null) {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (singleTagProgressTimer) {
      clearInterval(singleTagProgressTimer);
      singleTagProgressTimer = null;
    }
    const tagTestProgressEl = document.getElementById('tag-test-progress');
    if (tagTestProgressEl) tagTestProgressEl.style.display = 'none';

    resetLiveResults();
    activeJobId = null;
    activeJobType = null;
    lastDisplayedJobId = null;
    setJobControlsRunning(false);
    if (liveSection) liveSection.style.display = 'none';

    if (dismissedJobId) {
      try { localStorage.setItem(DISMISSED_LIVE_JOB_STORAGE_KEY, dismissedJobId); } catch (_) {}
    }
  }

  // Wipe Live Screen button & warning modal
  const btnWipeLiveScreen = document.getElementById('btn-wipe-live-screen');
  const wipeLiveWarningModal = document.getElementById('wipe-live-warning-modal');
  const btnCloseWipeLiveModal = document.getElementById('btn-close-wipe-live-modal');
  const btnKeepLiveAudit = document.getElementById('btn-keep-live-audit');
  const btnConfirmWipeLive = document.getElementById('btn-confirm-wipe-live');
  const wipeLiveWarningStatus = document.getElementById('wipe-live-warning-status');

  function openWipeLiveWarningModal() {
    if (!wipeLiveWarningModal) return;
    if (wipeLiveWarningStatus) {
      wipeLiveWarningStatus.style.display = 'none';
      wipeLiveWarningStatus.textContent = '';
    }
    if (btnConfirmWipeLive) {
      btnConfirmWipeLive.disabled = false;
      btnConfirmWipeLive.textContent = 'Cancel Check & Wipe Screen';
    }
    if (btnKeepLiveAudit) btnKeepLiveAudit.disabled = false;
    wipeLiveWarningModal.style.display = 'flex';
  }

  function closeWipeLiveWarningModal() {
    if (wipeLiveWarningModal) wipeLiveWarningModal.style.display = 'none';
  }

  if (btnWipeLiveScreen) {
    btnWipeLiveScreen.addEventListener('click', () => {
      if (activeJobId) {
        openWipeLiveWarningModal();
      } else {
        wipeLiveScreen(lastDisplayedJobId);
      }
    });
  }

  if (btnCloseWipeLiveModal) btnCloseWipeLiveModal.addEventListener('click', closeWipeLiveWarningModal);
  if (btnKeepLiveAudit) btnKeepLiveAudit.addEventListener('click', closeWipeLiveWarningModal);
  if (wipeLiveWarningModal) {
    wipeLiveWarningModal.addEventListener('click', (e) => {
      if (e.target === wipeLiveWarningModal) closeWipeLiveWarningModal();
    });
  }

  if (btnConfirmWipeLive) {
    btnConfirmWipeLive.addEventListener('click', async () => {
      const jobToCancel = activeJobId;
      if (!jobToCancel) {
        closeWipeLiveWarningModal();
        wipeLiveScreen(lastDisplayedJobId);
        return;
      }

      if (wipeLiveWarningStatus) {
        wipeLiveWarningStatus.textContent = 'Cancelling active check...';
        wipeLiveWarningStatus.style.display = 'block';
      }
      btnConfirmWipeLive.disabled = true;
      btnConfirmWipeLive.textContent = 'Cancelling...';
      if (btnKeepLiveAudit) btnKeepLiveAudit.disabled = true;

      try {
        await fetch(`/api/jobs/${encodeURIComponent(jobToCancel)}/cancel`, { method: 'POST' });

        const maxAttempts = 25;
        for (let i = 0; i < maxAttempts; i++) {
          await new Promise((r) => setTimeout(r, 200));
          const res = await fetch('/api/jobs/current');
          if (res.ok) {
            const current = await res.json();
            if (!current || !current.job_id || !['RUNNING', 'CANCEL_REQUESTED', 'CANCELLING'].includes(current.status)) {
              break;
            }
          }
        }

        closeWipeLiveWarningModal();
        wipeLiveScreen(jobToCancel);
        loadCampaignsTree();
      } catch (err) {
        console.error('Failed to cancel active check:', err);
        if (wipeLiveWarningStatus) {
          wipeLiveWarningStatus.textContent = `Error cancelling: ${err.message}`;
          wipeLiveWarningStatus.style.display = 'block';
        }
        btnConfirmWipeLive.disabled = false;
        btnConfirmWipeLive.textContent = 'Retry Cancel & Wipe';
        if (btnKeepLiveAudit) btnKeepLiveAudit.disabled = false;
      }
    });
  }

  function detectOcrFailure(p) {
    if (!p) return null;
    const creatives = p.creatives || [];
    for (const c of creatives) {
      if (c.ocr_status === 'failed') {
        return {
          placementId: p.placement_id,
          creativeId: c.creative_id,
          error: c.ocr_error || '',
          errorCode: c.ocr_error_code || '',
        };
      }
    }
    const failures = p.failures || [];
    const ocrFailMsg = failures.find((f) => f.includes('OCR infrastructure failed'));
    if (ocrFailMsg) {
      return {
        placementId: p.placement_id,
        creativeId: 1,
        error: '',
        errorCode: '',
      };
    }
    return null;
  }

  function isGeminiApiKeyError(errText, selectedBackend) {
    const lower = (errText || '').toLowerCase();
    if (
      lower.includes('gemini_api_key') ||
      lower.includes('api_key_invalid') ||
      lower.includes('api key not valid') ||
      lower.includes('api key is required') ||
      (lower.includes('gemini') && lower.includes('api key'))
    ) {
      return true;
    }
    if (selectedBackend === 'gemini' && (lower.includes('key') || lower.includes('credential') || lower.includes('unauthenticated'))) {
      return true;
    }
    return false;
  }

  function showOcrErrorModal(failureInfo) {
    if (!ocrErrorModal || ocrErrorPopupShownForRun) return;
    ocrErrorPopupShownForRun = true;

    const errText = (failureInfo && failureInfo.error) ? failureInfo.error : '';
    const errCode = (failureInfo && failureInfo.errorCode) ? failureInfo.errorCode : '';
    const isGeminiKeyIssue = errCode
      ? errCode === 'authentication_failed'
      : isGeminiApiKeyError(errText, 'gemini');

    ocrErrorContext.textContent = `Placement ${failureInfo.placementId} — Creative ${failureInfo.creativeId}: OCR infrastructure failed. This creative cannot be evaluated for CTA compliance.`;

    if (isGeminiKeyIssue) {
      ocrErrorExplanation.textContent =
        'Why this occurred: No valid Gemini API key is configured. Without an API key, Gemini Vision cannot extract banner text to verify CTA compliance. You can enter a Gemini API key below, or click Ignore to continue.';
    } else if (errCode === 'transient_unavailable') {
      ocrErrorExplanation.textContent =
        'Why this occurred: Gemini Vision is temporarily overloaded or unavailable. Try again shortly.';
    } else if (errCode === 'quota_exceeded') {
      ocrErrorExplanation.textContent =
        'Why this occurred: Gemini Vision API quota or rate limit was exceeded. Check your Google AI quota.';
    } else if (errCode === 'permission_denied') {
      ocrErrorExplanation.textContent =
        'Why this occurred: The configured Gemini API credentials do not have permission to access the requested model or API. Check your project permissions.';
    } else if (errText) {
      ocrErrorExplanation.textContent =
        'Why this occurred: The OCR engine encountered an error while reading text from the banner screenshot, so CTA compliance could not be evaluated. You can click Ignore to continue.';
    } else {
      ocrErrorExplanation.textContent =
        'Why this occurred: The OCR engine failed to process the banner screenshot, so CTA compliance could not be evaluated. You can click Ignore to continue.';
    }

    if (errText) {
      ocrErrorDetailBox.textContent = `Error detail: ${errText}`;
      ocrErrorDetailBox.style.display = 'block';
    } else {
      ocrErrorDetailBox.style.display = 'none';
    }

    if (isGeminiKeyIssue) {
      ocrGeminiKeySection.style.display = 'flex';
      btnSaveOcrGeminiKey.style.display = 'inline-flex';
      ocrGeminiKeyInput.value = '';
      ocrGeminiKeyInput.type = 'password';
      btnToggleOcrKeyVis.textContent = 'Show';
      ocrGeminiKeyStatus.style.display = 'none';
    } else {
      ocrGeminiKeySection.style.display = 'none';
      btnSaveOcrGeminiKey.style.display = 'none';
    }

    ocrErrorModal.style.display = 'flex';
  }

  function closeOcrErrorModal() {
    if (ocrErrorModal) ocrErrorModal.style.display = 'none';
  }

  if (btnIgnoreOcrError) btnIgnoreOcrError.addEventListener('click', closeOcrErrorModal);
  if (btnCloseOcrModal) btnCloseOcrModal.addEventListener('click', closeOcrErrorModal);

  wireVisibilityToggle(btnToggleOcrKeyVis, ocrGeminiKeyInput);
  wireVisibilityToggle(btnToggleNewKeyVis, newGeminiKeyInput);

  function populateGeminiKeyModal(data, isMissingKey) {
    const configured = Boolean(data && data.configured);
    const maskedKey = (data && data.masked_key) || '';
    if (currentGeminiKeyDisplay) {
      currentGeminiKeyDisplay.value = configured ? (maskedKey || 'Configured') : 'Not configured';
    }
    if (btnDeleteGeminiKey) {
      btnDeleteGeminiKey.disabled = !configured;
    }
    if (newGeminiKeyInput) {
      newGeminiKeyInput.value = '';
      newGeminiKeyInput.type = 'password';
    }
    if (btnToggleNewKeyVis) {
      btnToggleNewKeyVis.textContent = 'Show';
    }
    if (geminiKeyModalStatus) {
      geminiKeyModalStatus.style.display = 'none';
    }
    if (geminiKeyFirstOpenBanner) {
      geminiKeyFirstOpenBanner.style.display = isMissingKey ? 'block' : 'none';
    }
    if (btnCancelGeminiKeyModal) {
      btnCancelGeminiKeyModal.textContent = 'Close';
    }
    if (geminiApiKeyModal) {
      geminiApiKeyModal.style.display = 'flex';
    }
  }

  async function openGeminiKeyModal({ isMissingKey = false, prefetchedData = null } = {}) {
    try {
      const data = prefetchedData || await fetch('/api/config/gemini-key').then((r) => r.json());
      populateGeminiKeyModal(data, isMissingKey);
    } catch (err) {
      console.error('Failed to load Gemini API key status:', err);
      populateGeminiKeyModal({ configured: false, masked_key: '' }, isMissingKey);
    }
  }

  function closeGeminiKeyModal() {
    if (geminiApiKeyModal) geminiApiKeyModal.style.display = 'none';
  }

  if (btnGeminiApiKey) {
    btnGeminiApiKey.addEventListener('click', () => openGeminiKeyModal({ isMissingKey: false }));
  }
  if (btnCloseGeminiKeyModal) btnCloseGeminiKeyModal.addEventListener('click', closeGeminiKeyModal);
  if (btnCancelGeminiKeyModal) btnCancelGeminiKeyModal.addEventListener('click', closeGeminiKeyModal);

  if (btnSaveGeminiKeyModal) {
    btnSaveGeminiKeyModal.addEventListener('click', async () => {
      const key = (newGeminiKeyInput && newGeminiKeyInput.value ? newGeminiKeyInput.value : '').trim();
      if (!key) {
        geminiKeyModalStatus.textContent = 'Please enter a Gemini API key.';
        geminiKeyModalStatus.style.color = 'var(--danger)';
        geminiKeyModalStatus.style.display = 'block';
        return;
      }

      btnSaveGeminiKeyModal.disabled = true;
      btnSaveGeminiKeyModal.textContent = 'Saving...';
      try {
        const res = await fetch('/api/config/gemini-key', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: key }),
        });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(err.detail || 'Failed to save API key');
        }
        if (currentGeminiKeyDisplay) {
          currentGeminiKeyDisplay.value = 'Configured';
        }
        if (btnDeleteGeminiKey) {
          btnDeleteGeminiKey.disabled = false;
        }
        if (newGeminiKeyInput) newGeminiKeyInput.value = '';
        geminiKeyModalStatus.textContent = 'API key saved permanently!';
        geminiKeyModalStatus.style.color = 'var(--success)';
        geminiKeyModalStatus.style.display = 'block';
        setTimeout(() => {
          closeGeminiKeyModal();
        }, 600);
      } catch (err) {
        geminiKeyModalStatus.textContent = err.message;
        geminiKeyModalStatus.style.color = 'var(--danger)';
        geminiKeyModalStatus.style.display = 'block';
      } finally {
        btnSaveGeminiKeyModal.disabled = false;
        btnSaveGeminiKeyModal.textContent = 'Save API Key';
      }
    });
  }

  if (btnDeleteGeminiKey) {
    btnDeleteGeminiKey.addEventListener('click', async () => {
      btnDeleteGeminiKey.disabled = true;
      btnDeleteGeminiKey.textContent = 'Deleting...';
      try {
        const res = await fetch('/api/config/gemini-key', { method: 'DELETE' });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(err.detail || 'Failed to delete API key');
        }
        if (currentGeminiKeyDisplay) {
          currentGeminiKeyDisplay.value = 'Not configured';
        }
        if (geminiKeyModalStatus) {
          geminiKeyModalStatus.textContent = 'API key deleted.';
          geminiKeyModalStatus.style.color = 'var(--success)';
          geminiKeyModalStatus.style.display = 'block';
        }
      } catch (err) {
        if (geminiKeyModalStatus) {
          geminiKeyModalStatus.textContent = err.message;
          geminiKeyModalStatus.style.color = 'var(--danger)';
          geminiKeyModalStatus.style.display = 'block';
        }
        btnDeleteGeminiKey.disabled = false;
      } finally {
        btnDeleteGeminiKey.textContent = 'Delete';
      }
    });
  }

  async function checkDeviceGeminiKeyOnOpen() {
    try {
      const res = await fetch('/api/config/gemini-key');
      if (!res.ok) return;
      const data = await res.json();
      if (!data.configured) {
        await openGeminiKeyModal({ isMissingKey: true, prefetchedData: data });
      }
    } catch (err) {
      console.error('Gemini key check failed:', err);
    }
  }

  if (btnSaveOcrGeminiKey) {
    btnSaveOcrGeminiKey.addEventListener('click', async () => {
      const key = (ocrGeminiKeyInput.value || '').trim();
      if (!key) {
        ocrGeminiKeyStatus.textContent = 'Please enter a Gemini API key.';
        ocrGeminiKeyStatus.style.color = 'var(--danger)';
        ocrGeminiKeyStatus.style.display = 'block';
        return;
      }

      btnSaveOcrGeminiKey.disabled = true;
      btnSaveOcrGeminiKey.textContent = 'Saving...';
      try {
        const res = await fetch('/api/config/gemini-key', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ api_key: key, device_id: getOrCreateDeviceId() }),
        });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(err.detail || 'Failed to save API key');
        }
        ocrGeminiKeyStatus.textContent = 'API key saved! Continuing...';
        ocrGeminiKeyStatus.style.color = 'var(--success)';
        ocrGeminiKeyStatus.style.display = 'block';
        setTimeout(() => {
          closeOcrErrorModal();
        }, 500);
      } catch (err) {
        ocrGeminiKeyStatus.textContent = err.message;
        ocrGeminiKeyStatus.style.color = 'var(--danger)';
        ocrGeminiKeyStatus.style.display = 'block';
      } finally {
        btnSaveOcrGeminiKey.disabled = false;
        btnSaveOcrGeminiKey.textContent = 'Save API Key & Continue';
      }
    });
  }

  function getOrCreateSeriesGroup(containerEl, seriesMap, seriesName) {
    if (seriesMap[seriesName]) {
      return seriesMap[seriesName];
    }
    const group = document.createElement('div');
    group.className = 'series-group';
    group.dataset.series = seriesName;

    const header = document.createElement('div');
    header.className = 'series-group-header';
    header.title = 'Click to expand or collapse this series';

    const titleWrap = document.createElement('div');
    titleWrap.className = 'series-group-title-wrap';

    const chevron = document.createElement('span');
    chevron.className = 'series-group-chevron';
    chevron.textContent = '▾';

    const title = document.createElement('strong');
    title.textContent = seriesName;

    const countPill = document.createElement('span');
    countPill.className = 'tag-count-pill';
    countPill.textContent = '0 tags';

    titleWrap.appendChild(chevron);
    titleWrap.appendChild(title);
    titleWrap.appendChild(countPill);

    header.addEventListener('click', () => {
      group.classList.toggle('collapsed');
    });

    const verdictBadge = document.createElement('span');
    verdictBadge.className = 'verdict-badge pending';
    verdictBadge.textContent = 'PENDING';

    header.appendChild(titleWrap);
    header.appendChild(verdictBadge);

    const tableResp = document.createElement('div');
    tableResp.className = 'table-responsive';

    const table = document.createElement('table');
    table.className = 'data-table';
    table.innerHTML = `
      <thead>
        <tr>
          <th>Placement</th>
          <th>Size</th>
          <th>Series</th>
          <th>Load</th>
          <th>IAS Brand Safety</th>
          <th>Creatives</th>
          <th>Failure / Warning Details</th>
        </tr>
      </thead>
    `;
    const tbody = document.createElement('tbody');
    table.appendChild(tbody);
    tableResp.appendChild(table);

    group.appendChild(header);
    group.appendChild(tableResp);
    containerEl.appendChild(group);

    const entry = {
      groupEl: group,
      tbody: tbody,
      countPill: countPill,
      verdictBadge: verdictBadge,
      count: 0,
      totalExpected: null,
      placements: [],
    };
    seriesMap[seriesName] = entry;
    return entry;
  }

  function addPlacementToSeriesContainer(containerEl, seriesMap, p) {
    if (!containerEl) return;
    const seriesName = p.series_canonical || (p.series_raw ? p.series_raw : 'No Series');
    const group = getOrCreateSeriesGroup(containerEl, seriesMap, seriesName);
    group.placements.push(p);
    group.count += 1;
    const tagLabel = group.totalExpected !== null ? group.totalExpected : group.count;
    group.countPill.textContent = `${tagLabel} tag${tagLabel === 1 ? '' : 's'}`;

    const isSeriesComplete = group.totalExpected === null || group.count >= group.totalExpected;
    let seriesVerdict = 'PENDING';
    if (isSeriesComplete) {
      let hasFail = false;
      let hasWarn = false;
      for (const item of group.placements) {
        if (item.verdict === 'FAIL' || item.verdict === 'FAIL_WARNING') hasFail = true;
        if (item.verdict === 'WARNING' || item.verdict === 'FAIL_WARNING') hasWarn = true;
      }
      seriesVerdict = 'PASS';
      if (hasFail && hasWarn) seriesVerdict = 'FAIL_WARNING';
      else if (hasFail) seriesVerdict = 'FAIL';
      else if (hasWarn) seriesVerdict = 'WARNING';
    }

    group.verdictBadge.className = `verdict-badge ${getVerdictBadgeClass(seriesVerdict)}`;
    group.verdictBadge.textContent = getVerdictBadgeLabel(seriesVerdict);

    renderPlacementRow(p, group.tbody);
  }

  function renderSeriesGroupedPlacements(containerEl, placements) {
    containerEl.innerHTML = '';
    if (!placements || placements.length === 0) {
      containerEl.innerHTML = '<div class="muted-text">No placements recorded for this check.</div>';
      return;
    }
    const seriesMap = {};
    for (const p of placements) {
      addPlacementToSeriesContainer(containerEl, seriesMap, p);
    }
  }

  function campaignLabel(camp) {
    // Tag audits run under a made-up campaign ID, so never show it
    return camp.campaign_name || (activeJobType === 'TAG_AUDIT' ? 'Tag Test' : `Campaign ${camp.campaign_id}`);
  }

  function createLiveCampaignCard(camp, { expanded = false } = {}) {
    const cid = camp.campaign_id;
    const card = document.createElement('div');
    card.className = 'live-campaign-card';
    card.id = `live-campaign-card-${cid}`;

    const modelLabel = camp.target_model || 'Unknown';
    const typeLabel = camp.campaign_type || 'Unknown';
    const totalCount = camp.total_placements || 0;

    card.innerHTML = `
      <div class="live-campaign-header" id="live-campaign-header-${cid}">
        <div class="live-campaign-meta">
          <span class="live-campaign-arrow" id="live-campaign-arrow-${cid}">${expanded ? '▼' : '►'}</span>
          <strong>${escapeHtml(campaignLabel(camp))}</strong>
          <span class="muted-text">Model: ${modelLabel} | Type: ${typeLabel} | ${totalCount} Placement${totalCount === 1 ? '' : 's'}</span>
          <span class="muted-text" id="live-campaign-counts-${cid}">(0 / ${totalCount} | ✅ 0 | ⚠️ 0 | ❌ 0 | ❌⚠️ 0)</span>
        </div>
        <div class="live-campaign-actions">
          <button type="button" class="btn btn-primary" id="btn-open-summary-${cid}" style="display:none;font-size:0.78rem;padding:4px 10px;">Open Report</button>
          <button type="button" class="btn btn-outline" id="btn-download-json-${cid}" style="display:none;font-size:0.78rem;padding:4px 10px;">Download JSON</button>
          <span class="verdict-badge pending" id="live-campaign-badge-${cid}" style="font-size:0.75rem;padding:3px 8px;">PENDING</span>
        </div>
      </div>
      <div class="live-campaign-body" id="live-campaign-body-${cid}" style="display:${expanded ? 'block' : 'none'};">
        <div class="live-series-container" id="live-series-container-${cid}"></div>
      </div>
    `;

    const header = card.querySelector(`#live-campaign-header-${cid}`);
    const body = card.querySelector(`#live-campaign-body-${cid}`);
    const arrow = card.querySelector(`#live-campaign-arrow-${cid}`);
    header.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      const isOpen = body.style.display === 'block';
      body.style.display = isOpen ? 'none' : 'block';
      arrow.textContent = isOpen ? '►' : '▼';
    });

    const container = ensureLiveCampaignsContainer();
    if (container) {
      container.appendChild(card);
    }

    const seriesContainer = card.querySelector(`#live-series-container-${cid}`);
    const seriesMap = {};

    liveCampaignStates[cid] = {
      campaign_id: cid,
      check_id: camp.check_id || 1,
      total: totalCount,
      completed: 0,
      passed: 0,
      warning: 0,
      failed: 0,
      fail_warning: 0,
      seriesContainer: seriesContainer,
      seriesMap: seriesMap,
      countsEl: card.querySelector(`#live-campaign-counts-${cid}`),
      badgeEl: card.querySelector(`#live-campaign-badge-${cid}`),
      btnOpen: card.querySelector(`#btn-open-summary-${cid}`),
      btnDownload: card.querySelector(`#btn-download-json-${cid}`),
    };

    if (camp.series_counts) {
      for (const [sName, sTotal] of Object.entries(camp.series_counts)) {
        const group = getOrCreateSeriesGroup(seriesContainer, seriesMap, sName);
        group.totalExpected = sTotal;
        group.countPill.textContent = `${sTotal} tag${sTotal === 1 ? '' : 's'}`;
      }
    }

    return liveCampaignStates[cid];
  }

  function updateCampaignCardStats(state) {
    if (!state) return;
    if (state.countsEl) {
      state.countsEl.textContent = `(${state.completed} / ${state.total} | ✅ ${state.passed} | ⚠️ ${state.warning} | ❌ ${state.failed} | ❌⚠️ ${state.fail_warning})`;
    }
  }

  async function downloadCampaignReportJson(campaignId, checkId) {
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/checks/${checkId}`);
      if (!res.ok) throw new Error('Failed to fetch report JSON');
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data.report, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `report_campaign${campaignId}_check${checkId}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(`Could not download JSON: ${err.message}`);
    }
  }
  window.downloadCampaignReportJson = downloadCampaignReportJson;

  function startSSEStream(jobId, lastEventId = 0) {
    if (eventSource) eventSource.close();
    const url = lastEventId > 0 ? `/api/stream/${jobId}?last_event_id=${lastEventId}` : `/api/stream/${jobId}`;
    eventSource = new EventSource(url);

    eventSource.addEventListener('start', (e) => {
      const data = JSON.parse(e.data);
      const totalCamps = data.total_campaigns || 1;
      if (activeJobType === 'TAG_AUDIT' || data.campaign_id === 99999999) {
        liveRunTitle.textContent = 'Tag Audit Result (In-Memory)';
        liveRunSubtitle.textContent = totalCamps > 1
          ? `${totalCamps} Campaigns | ${data.total_placements} Tags`
          : `Model: ${data.target_model} | Type: ${data.campaign_type}`;
      } else {
        liveRunTitle.textContent = `Live Audit Results (${totalCamps} Campaign${totalCamps > 1 ? 's' : ''})`;
        liveRunSubtitle.textContent = `Total Placements: ${data.total_placements}`;
      }
      auditStats.total = data.total_placements;
      updateProgress();

      const camps = data.campaigns && data.campaigns.length > 0
        ? data.campaigns
        : [{
            campaign_id: data.campaign_id,
            campaign_name: data.campaign_name,
            target_model: data.target_model,
            campaign_type: data.campaign_type,
            check_id: data.check_id,
            total_placements: data.total_placements,
          }];
      for (const camp of camps) {
        if (!liveCampaignStates[camp.campaign_id]) {
          createLiveCampaignCard(camp, { expanded: activeJobType === 'TAG_AUDIT' });
        }
      }
    });

    eventSource.addEventListener('campaign_start', (e) => {
      const data = JSON.parse(e.data);
      let state = liveCampaignStates[data.campaign_id];
      if (!state) {
        state = createLiveCampaignCard(data, { expanded: activeJobType === 'TAG_AUDIT' });
      } else if (data.series_counts) {
        for (const [sName, sTotal] of Object.entries(data.series_counts)) {
          const group = getOrCreateSeriesGroup(state.seriesContainer, state.seriesMap, sName);
          group.totalExpected = sTotal;
          group.countPill.textContent = `${sTotal} tag${sTotal === 1 ? '' : 's'}`;
        }
      }
      state.check_id = data.check_id || state.check_id;
      if (state.badgeEl) {
        state.badgeEl.className = 'verdict-badge pending';
        state.badgeEl.textContent = 'RUNNING';
      }
      if (activeJobType !== 'TAG_AUDIT') {
        liveRunSubtitle.textContent = `Running ${campaignLabel(data)} (${data.target_model} | ${data.campaign_type} | Check #${data.check_id})`;
      }
    });

    eventSource.addEventListener('placement_done', (e) => {
      const p = JSON.parse(e.data);
      if (document.getElementById(`row-${p.campaign_id}-${p.placement_id}`)) {
        return;
      }
      auditStats.completed += 1;
      if (p.verdict === 'PASS') auditStats.passed += 1;
      else if (p.verdict === 'WARNING') auditStats.warning += 1;
      else if (p.verdict === 'FAIL_WARNING') auditStats.fail_warning += 1;
      else auditStats.failed += 1;

      const state = liveCampaignStates[p.campaign_id];
      if (state) {
        state.completed += 1;
        if (p.verdict === 'PASS') state.passed += 1;
        else if (p.verdict === 'WARNING') state.warning += 1;
        else if (p.verdict === 'FAIL_WARNING') state.fail_warning += 1;
        else state.failed += 1;
        updateCampaignCardStats(state);
        addPlacementToSeriesContainer(state.seriesContainer, state.seriesMap, p);
      }

      if (p.summary_markdown) {
        currentSummaryMd = p.summary_markdown;
        currentReportJson = p;
      }

      updateProgress();

      const ocrFailure = detectOcrFailure(p);
      if (ocrFailure) {
        showOcrErrorModal(ocrFailure);
      }
    });

    eventSource.addEventListener('campaign_complete', (e) => {
      const data = JSON.parse(e.data);
      const state = liveCampaignStates[data.campaign_id];
      if (!state) return;

      state.check_id = data.check_id || state.check_id;
      if (data.summary_markdown) state.summary_markdown = data.summary_markdown;
      if (data.report_json) state.report_json = data.report_json;
      if (state.badgeEl) {
        state.badgeEl.className = `verdict-badge ${getVerdictBadgeClass(data.verdict)}`;
        state.badgeEl.textContent = getVerdictBadgeLabel(data.verdict);
      }
      if (state.btnOpen) {
        state.btnOpen.style.display = 'inline-flex';
        state.btnOpen.onclick = (ev) => {
          ev.stopPropagation();
          const md = state.summary_markdown || currentSummaryMd;
          if ((state.in_memory || activeJobType === 'TAG_AUDIT') && md) {
            currentSummaryFilename = 'summary_tag_test.md';
            modalSummaryTitle.textContent = 'Executive Quality Control Audit Report';
            modalSummaryContent.textContent = md;
            modalSummary.style.display = 'flex';
          } else {
            viewPastCheck(data.campaign_id, state.check_id);
          }
        };
      }
      if (state.btnDownload) {
        state.btnDownload.style.display = 'inline-flex';
        state.btnDownload.onclick = (ev) => {
          ev.stopPropagation();
          const rj = state.report_json || currentReportJson;
          if ((state.in_memory || activeJobType === 'TAG_AUDIT') && rj) {
            const blob = new Blob([JSON.stringify(rj, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'report_tag_test.json';
            a.click();
            URL.revokeObjectURL(url);
          } else {
            downloadCampaignReportJson(data.campaign_id, state.check_id);
          }
        };
      }
    });

    eventSource.addEventListener('complete', (e) => {
      const data = JSON.parse(e.data);
      eventSource.close();
      if (singleTagProgressTimer) {
        clearInterval(singleTagProgressTimer);
        singleTagProgressTimer = null;
      }
      if (activeJobType === 'TAG_AUDIT' && tagTestProgress) {
        tagTestPct.textContent = '100%';
        tagTestProgressFill.style.width = '100%';
        tagTestStatus.textContent = 'Test completed!';
      }

      liveVerdictBadge.className = `verdict-badge ${getVerdictBadgeClass(data.verdict)}`;
      liveVerdictBadge.textContent = getVerdictBadgeLabel(data.verdict);

      activeJobId = null;
      setJobControlsRunning(false);
      loadCampaignsTree();
    });

    eventSource.addEventListener('cancelled', (e) => {
      const data = JSON.parse(e.data);
      eventSource.close();
      if (singleTagProgressTimer) {
        clearInterval(singleTagProgressTimer);
        singleTagProgressTimer = null;
      }
      if (activeJobType === 'TAG_AUDIT' && tagTestProgress) {
        tagTestStatus.textContent = 'Test cancelled.';
      }

      liveVerdictBadge.className = 'verdict-badge cancelled';
      liveVerdictBadge.textContent = '🚫 CANCELLED';

      for (const state of Object.values(liveCampaignStates)) {
        if (state.badgeEl && (state.badgeEl.textContent === 'PENDING' || state.badgeEl.textContent === 'RUNNING')) {
          state.badgeEl.className = 'verdict-badge cancelled';
          state.badgeEl.textContent = '🚫 CANCELLED';
        }
        if (state.seriesMap) {
          for (const group of Object.values(state.seriesMap)) {
            if (group.totalExpected !== null && group.count < group.totalExpected && group.verdictBadge) {
              group.verdictBadge.className = 'verdict-badge cancelled';
              group.verdictBadge.textContent = '🚫 CANCELLED';
            }
          }
        }
      }

      if (cancelStatusNotice && data.unrun_summary) {
        cancelStatusNotice.textContent = data.unrun_summary;
        cancelStatusNotice.style.display = 'block';
      }

      activeJobId = null;
      setJobControlsRunning(false);
      loadCampaignsTree();
    });

    eventSource.addEventListener('eof', () => {
      eventSource.close();
    });

    eventSource.addEventListener('error', (e) => {
      console.error('SSE Error:', e);
      if (eventSource.readyState === EventSource.CLOSED) {
        setJobControlsRunning(false);
      }
    });
  }

  function updateProgress() {
    const pct = auditStats.total > 0 ? (auditStats.completed / auditStats.total) * 100 : 0;
    const roundedPct = Math.round(pct);
    progressBarFill.style.width = `${pct}%`;
    progressText.innerHTML = `<strong id="progress-pct" class="progress-pct-badge" style="margin-right:8px;">${roundedPct}%</strong> ${auditStats.completed} / ${auditStats.total} Completed`;
    progressCounts.textContent = `✅ ${auditStats.passed} Passed | ⚠️ ${auditStats.warning} Warnings | ❌ ${auditStats.failed} Failed | ❌⚠️ ${auditStats.fail_warning} Warnings + Failed`;
  }

  function renderPlacementRow(p, targetTbody) {
    if (!targetTbody) return;
    const tr = document.createElement('tr');
    if (targetTbody.closest('.live-campaign-card')) {
      tr.id = `row-${p.campaign_id}-${p.placement_id}`;
    }

    const isPass = p.verdict === 'PASS';
    const seriesText = p.series_canonical || (p.series_raw ? p.series_raw : 'No Series');

    // Load status
    const loadStatus = p.pre_check_passed
      ? (p.creatives && p.creatives.length > 0 ? '✅' : '❌')
      : '⚠️ Skip';

    // Safety status
    let safetyStatus = '—';
    if (p.creatives && p.creatives.length > 0) {
      const allSafe = p.creatives.every((c) => c.adsafe_observed);
      safetyStatus = allSafe ? '✅' : '❌';
    }

    // Creatives summary (includes Landing Page URL & Extracted Text specifics)
    const creatives = p.creatives || [];
    let creativeCells = ['—'];
    if (creatives.length > 0) {
      const count = creatives.length;
      creativeCells = creatives
        .map((c) => {
          const rotLabel = c.rotation_fraction ? `${c.rotation_percentage}% (${c.rotation_fraction})` : `${c.rotation_percentage}%`;
          const motionLabel = c.is_static === true ? ' (Static)' : c.is_static === false ? ' (Animated)' : '';
          const landingUrl = /^https?:\/\//i.test(c.landing_page_url || '') ? escapeHtml(c.landing_page_url) : '';
          let extra = `<strong>Creative ${c.creative_id}${motionLabel}</strong> (${rotLabel})`;
          if (c.screenshot_url) {
            extra += `<br><a href="${c.screenshot_url}" class="creative-thumb" data-landing="${landingUrl}"><img src="${c.screenshot_url}" alt="Creative ${c.creative_id}" style="max-height:80px;max-width:120px;border-radius:4px;border:1px solid #cbd5e1;margin-top:4px;display:block;"></a>`;
          }
          if (c.landing_page_url) {
            const urlHtml = landingUrl
              ? `<a href="${landingUrl}" target="_blank" rel="noopener noreferrer">${landingUrl}</a>`
              : escapeHtml(c.landing_page_url);
            extra += `<br><span style="font-size:0.72rem;word-break:break-all;"><strong>URL:</strong> ${urlHtml}</span>`;
          }
          if (c.extracted_texts && c.extracted_texts.length > 0) {
            const listItems = c.extracted_texts
              .map((t) => `<li>"${escapeHtml(String(t))}"</li>`)
              .join('');
            extra += `<div class="extracted-text-block"><strong>Text:</strong><ul class="extracted-text-list">${listItems}</ul></div>`;
          }
          return `<div style="font-size:0.75rem;">${extra}</div>`;
        });
      creativeCells[0] = `<div style="margin-bottom:4px;"><strong>${count} banner${count > 1 ? 's' : ''}</strong></div>${creativeCells[0]}`;
    }

    // Failure & Warning details: "Creative N:" messages go beside creative N, the rest on the first row
    const failures = p.failures || [];
    const warnings = p.warnings || [];
    const allPassed = isPass && failures.length === 0 && warnings.length === 0;
    const rowForMessage = (msg) => {
      const m = /\bCreative (\d+):/.exec(msg);
      return m ? Math.max(0, creatives.findIndex((c) => c.creative_id === Number(m[1]))) : 0;
    };
    const failureCells = creativeCells.map((_, row) => {
      const list = (msgs, cls) => {
        const items = msgs.filter((msg) => rowForMessage(msg) === row).map((msg) => `<li>${escapeHtml(msg)}</li>`).join('');
        return items && `<ul class="${cls}">${items}</ul>`;
      };
      return list(failures, 'table-failure-list') + list(warnings, 'table-warning-list')
        || '<span class="muted-text">—</span>';
    });

    const folderPathHtml = p.folder_path
      ? `<div class="placement-folder-path" title="Local disk directory">📁 ${p.folder_path}</div><button type="button" class="btn-copy-tag" data-folder="${escapeHtml(p.folder_path)}">📋 Copy JS Tag</button>`
      : '';

    const span = creativeCells.length;
    tr.innerHTML = `
      <td class="table-placement-cell" rowspan="${span}">
        <strong>${p.placement_id}</strong>
        <div class="muted-text" style="font-size:0.75rem;">${p.placement_name}</div>
        ${folderPathHtml}
      </td>
      <td rowspan="${span}">${p.declared_dimension}</td>
      <td rowspan="${span}">${seriesText}</td>
      <td rowspan="${span}">${loadStatus}</td>
      <td rowspan="${span}">${safetyStatus}</td>
      <td>${creativeCells[0]}</td>
      ${allPassed
        ? `<td rowspan="${span}"><span style="color:var(--success);">None (All checks passed)</span></td>`
        : `<td>${failureCells[0]}</td>`}
    `;
    targetTbody.appendChild(tr);
    for (let row = 1; row < span; row++) {
      const creativeTr = document.createElement('tr');
      creativeTr.className = 'creative-row';
      creativeTr.innerHTML = `<td>${creativeCells[row]}</td>${allPassed ? '' : `<td>${failureCells[row]}</td>`}`;
      targetTbody.appendChild(creativeTr);
    }
  }

  // ─────────────────────────────────────────────────────────────
  // 3. SINGLE TAG TESTER (IN-MEMORY, MULTI-TAG)
  // ─────────────────────────────────────────────────────────────

  function populateSeriesSelect(selectEl, model, selectedValue) {
    if (!selectEl) return;
    const options = (model && seriesByModelMap[model]) || officialSeriesList;
    selectEl.innerHTML = '';
    for (const s of options) {
      const opt = document.createElement('option');
      opt.value = s;
      opt.textContent = s;
      selectEl.appendChild(opt);
    }
    if (selectedValue && options.includes(selectedValue)) {
      selectEl.value = selectedValue;
    } else if (options.length > 0) {
      selectEl.value = options[0];
    }
  }

  function populateModelSelect(selectEl, selectedValue) {
    if (!selectEl) return;
    const models = officialModelsList.length > 0 ? officialModelsList : Object.keys(seriesByModelMap);
    selectEl.innerHTML = '';
    models.forEach((m) => {
      const opt = document.createElement('option');
      opt.value = m;
      opt.textContent = m;
      selectEl.appendChild(opt);
    });
    if (selectedValue && models.includes(selectedValue)) {
      selectEl.value = selectedValue;
    } else if (defaultModel && models.includes(defaultModel)) {
      selectEl.value = defaultModel;
    } else if (models.length > 0) {
      selectEl.value = models[0];
    }
  }

  async function loadOfficialSeries() {
    try {
      const res = await fetch('/api/catalog/series');
      if (res.ok) {
        const data = await res.json();
        if (data.default_model) defaultModel = data.default_model;
        if (data.default_series) defaultSeries = data.default_series;
        if (Array.isArray(data.models) && data.models.length > 0) {
          officialModelsList = data.models;
        }
        if (Array.isArray(data.series) && data.series.length > 0) {
          officialSeriesList = data.series;
        }
        if (data.by_model && typeof data.by_model === 'object') {
          seriesByModelMap = data.by_model;
        }
      }
    } catch (e) {
      console.warn('Could not load catalog:', e);
    }
    if (singleTagContainer) {
      singleTagContainer.querySelectorAll('.single-tag-block').forEach(block => {
        const modelSel = block.querySelector('.tag-model-input');
        populateModelSelect(modelSel, modelSel?.value || defaultModel);
        const model = modelSel?.value || defaultModel;
        const sel = block.querySelector('.tag-series-input');
        populateSeriesSelect(sel, model, sel?.value || defaultSeries);
      });
    }
  }

  function refreshTagBlocks() {
    if (!singleTagContainer) return;
    const blocks = Array.from(singleTagContainer.querySelectorAll('.single-tag-block'));
    const showRemove = blocks.length > 1;
    blocks.forEach((block, idx) => {
      block.dataset.tagIndex = String(idx);
      const titleEl = block.querySelector('.tag-block-title');
      if (titleEl) titleEl.textContent = `Tag #${idx + 1}`;
      const removeBtn = block.querySelector('.btn-remove-tag');
      if (removeBtn) removeBtn.style.display = showRemove ? 'inline-block' : 'none';
    });
    if (blocks.length > 0 && btnTestTag) {
      const lastBlock = blocks[blocks.length - 1];
      const slot = lastBlock.querySelector('.test-button-slot');
      if (slot && btnTestTag.parentElement !== slot) {
        slot.appendChild(btnTestTag);
      }
    }
  }

  function bindTagBlockEvents(block) {
    const textarea = block.querySelector('.single-tag-input');
    const dimInput = block.querySelector('.tag-dim-input');
    const modelSelect = block.querySelector('.tag-model-input');
    const seriesSelect = block.querySelector('.tag-series-input');
    if (modelSelect && seriesSelect) {
      modelSelect.addEventListener('change', () => {
        populateSeriesSelect(seriesSelect, modelSelect.value, seriesSelect.value);
      });
    }
    if (textarea && dimInput) {
      textarea.addEventListener('input', () => {
        const val = textarea.value;
        const w = val.match(/width:\s*(\d+)px/i);
        const h = val.match(/height:\s*(\d+)px/i);
        if (w && h) {
          dimInput.value = `${w[1]}x${h[1]}`;
        }
      });
    }
    const removeBtn = block.querySelector('.btn-remove-tag');
    if (removeBtn) {
      removeBtn.addEventListener('click', () => {
        const blocks = singleTagContainer.querySelectorAll('.single-tag-block');
        if (blocks.length <= 1) return;
        block.remove();
        refreshTagBlocks();
      });
    }
  }

  if (singleTagContainer) {
    singleTagContainer.querySelectorAll('.single-tag-block').forEach((block) => {
      const model = block.querySelector('.tag-model-input')?.value || 'Ranger';
      populateSeriesSelect(block.querySelector('.tag-series-input'), model);
      bindTagBlockEvents(block);
    });
    refreshTagBlocks();
    loadOfficialSeries();
  }

  if (btnAddTag && singleTagContainer) {
    btnAddTag.addEventListener('click', () => {
      const blocks = Array.from(singleTagContainer.querySelectorAll('.single-tag-block'));
      const lastBlock = blocks[blocks.length - 1];
      const prevModel = lastBlock?.querySelector('.tag-model-input')?.value || defaultModel;
      const prevSeries = lastBlock?.querySelector('.tag-series-input')?.value || defaultSeries;
      const prevType = lastBlock?.querySelector('.tag-type-input')?.value || 'RAQ';

      const newBlock = document.createElement('div');
      newBlock.className = 'single-tag-block';
      newBlock.innerHTML = `
        <div class="tag-block-header">
          <span class="tag-block-title">Tag #${blocks.length + 1}</span>
          <button type="button" class="btn-remove-tag" title="Delete Tag Block">&times;</button>
        </div>
        <textarea class="single-tag-input" rows="2" placeholder="Paste &lt;ins class='dcmads' style='width:300px;height:250px' ...&gt;&lt;script src='...'&gt;&lt;/script&gt;&lt;/ins&gt; tag here..."></textarea>
        <div class="tag-form-options">
          <div class="option-field">
            <label>Dimension:</label>
            <input type="text" class="tag-dim-input" value="" placeholder="Auto (analysed from tag)">
          </div>
          <div class="option-field">
            <label>Target Model:</label>
            <select class="tag-model-input"></select>
          </div>
          <div class="option-field">
            <label>Series:</label>
            <select class="tag-series-input"></select>
          </div>
          <div class="option-field">
            <label>Type:</label>
            <select class="tag-type-input">
              <option value="RAQ">RAQ (Request a Quote)</option>
              <option value="TD">TD (Test Drive)</option>
            </select>
          </div>
          <div class="test-button-slot"></div>
        </div>
      `;

      populateModelSelect(newBlock.querySelector('.tag-model-input'), prevModel);
      populateSeriesSelect(newBlock.querySelector('.tag-series-input'), prevModel, prevSeries);
      newBlock.querySelector('.tag-type-input').value = prevType;

      singleTagContainer.appendChild(newBlock);
      bindTagBlockEvents(newBlock);
      refreshTagBlocks();
    });
  }

  function collectTagBlocksPayload() {
    const blocks = Array.from(singleTagContainer.querySelectorAll('.single-tag-block'));
    return blocks.map((block) => ({
      tag_html: block.querySelector('.single-tag-input').value.trim(),
      declared_dimension: block.querySelector('.tag-dim-input').value.trim() || null,
      target_model: block.querySelector('.tag-model-input').value,
      target_series: block.querySelector('.tag-series-input').value,
      campaign_type: block.querySelector('.tag-type-input').value,
    }));
  }

  async function executeTestTag() {
    const tagsPayload = collectTagBlocksPayload();
    for (let i = 0; i < tagsPayload.length; i++) {
      if (!tagsPayload[i].tag_html) {
        alert(`Please paste a DCM JavaScript tag in Tag #${i + 1}.`);
        return;
      }
    }

    // Show percentage progress indicator
    tagTestProgress.style.display = 'block';
    let currentPct = 10;
    tagTestPct.textContent = '10%';
    tagTestProgressFill.style.width = '10%';
    tagTestStatus.textContent = 'Validating tag syntax...';

    if (singleTagProgressTimer) clearInterval(singleTagProgressTimer);
    singleTagProgressTimer = setInterval(() => {
      if (currentPct < 85) {
        currentPct += 15;
        tagTestPct.textContent = `${currentPct}%`;
        tagTestProgressFill.style.width = `${currentPct}%`;
        if (currentPct >= 70) {
          tagTestStatus.textContent = 'Stabilizing pHash & evaluating 6-point QC checks...';
        } else if (currentPct >= 40) {
          tagTestStatus.textContent = 'Launching browser context & loading tag...';
        }
      }
    }, 500);

    try {
      const res = await fetch('/api/test-tag', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tags: tagsPayload,
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Test failed');
      }

      activeJobId = data.job_id;
      lastDisplayedJobId = data.job_id;
      try { localStorage.removeItem(DISMISSED_LIVE_JOB_STORAGE_KEY); } catch (_) {}
      activeJobType = 'TAG_AUDIT';

      resetLiveResults();
      setJobControlsRunning(true, 'TAG_AUDIT', 'RUNNING');
      liveRunTitle.textContent = 'Tag Audit Result (In-Memory)';
      const first = tagsPayload[0];
      const seriesSummary = first.target_series && first.target_series !== 'No Serie'
        ? ` | Series: ${first.target_series}`
        : '';
      liveRunSubtitle.textContent = tagsPayload.length > 1
        ? `${tagsPayload.length} tags queued | Primary Model: ${first.target_model}${seriesSummary} | Type: ${first.campaign_type}`
        : `Model: ${first.target_model}${seriesSummary} | Type: ${first.campaign_type}`;
      liveSection.style.display = 'block';
      liveSection.scrollIntoView({ behavior: 'smooth' });

      startSSEStream(data.job_id);
    } catch (err) {
      if (singleTagProgressTimer) {
        clearInterval(singleTagProgressTimer);
        singleTagProgressTimer = null;
      }
      tagTestStatus.textContent = `Failed: ${err.message}`;
      alert(`Tag test failed: ${err.message}`);
      setJobControlsRunning(false);
    }
  }

  btnTestTag.addEventListener('click', () => {
    const tagsPayload = collectTagBlocksPayload();
    for (let i = 0; i < tagsPayload.length; i++) {
      if (!tagsPayload[i].tag_html) {
        alert(`Please paste a DCM JavaScript tag in Tag #${i + 1}.`);
        return;
      }
    }
    if (activeJobId) {
      showJobWarningModal('TAG_AUDIT', () => executeTestTag());
    } else {
      executeTestTag();
    }
  });

  // ─────────────────────────────────────────────────────────────
  // 4. CAMPAIGN BROWSER & REPORT INSPECTION
  // ─────────────────────────────────────────────────────────────

  btnRefreshCampaigns.addEventListener('click', loadCampaignsTree);

  async function loadCampaignsTree() {
    try {
      const res = await fetch('/api/campaigns');
      const campaigns = await res.json();

      if (!campaigns || campaigns.length === 0) {
        campaignsById.clear();
        campaignsTree.innerHTML = '<div class="empty-state">No campaigns audited yet. Upload a media plan above to begin.</div>';
        return;
      }

      campaignsById.clear();
      campaignsTree.innerHTML = '';
      for (const camp of campaigns) {
        campaignsById.set(camp.campaign_id, camp);
        const node = createCampaignAccordionNode(camp);
        campaignsTree.appendChild(node);
      }
    } catch (err) {
      campaignsTree.innerHTML = `<div class="empty-state">Failed to load campaigns: ${err.message}</div>`;
    }
  }

  function createCampaignAccordionNode(camp) {
    const div = document.createElement('div');
    div.className = 'tree-node';

    const latestVerdict = camp.latest_result || 'PENDING';
    const badgeHtml = camp.latest_result
      ? `<span class="verdict-badge ${getVerdictBadgeClass(latestVerdict)}" style="font-size:0.72rem;padding:2px 8px;margin-left:8px;">${getVerdictBadgeLabel(latestVerdict)}</span>`
      : '';
    const safeName = escapeHtml(camp.campaign_name || `Campaign ${camp.campaign_id}`);
    const escapedJsName = (camp.campaign_name || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");

    div.innerHTML = `
      <div class="tree-node-header" onclick="toggleCampaignDetails(${camp.campaign_id}, this)">
        <div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;">
          <span class="tree-arrow">►</span>
          <strong>${safeName} (${camp.total_checks})</strong>
          <span class="muted-text" style="font-size:0.8rem;">ID: ${camp.campaign_id}</span>
          ${badgeHtml}
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <button class="btn btn-outline" style="font-size:0.75rem;padding:3px 8px;" title="Audit the saved tags again, no file needed" onclick="event.stopPropagation();rerunCampaign(${camp.campaign_id})">🔄 Re-run</button>
          <button class="btn btn-delete" style="font-size:0.75rem;padding:3px 8px;" onclick="event.stopPropagation();deleteCampaign(${camp.campaign_id}, '${escapedJsName}')">🗑️ Delete</button>
        </div>
      </div>
      <div class="tree-node-body" id="camp-body-${camp.campaign_id}" style="display:none;"></div>
    `;
    return div;
  }

  function createCheckAccordionNode(campaignId, ch) {
    const cNum = ch.check_num || ch.check_id;
    const node = document.createElement('div');
    node.className = 'check-node';
    node.id = `check-node-${campaignId}-${cNum}`;

    const formattedDt = formatCheckDateTimeUtc7(ch.check_date);
    const badgeClass = getVerdictBadgeClass(ch.check_result);
    const badgeLabel = getVerdictBadgeLabel(ch.check_result);

    node.innerHTML = `
      <div class="check-node-header">
        <div class="check-node-meta">
          <span class="check-arrow">►</span>
          <strong>Check #${cNum}</strong>
          <span class="verdict-badge ${badgeClass}" style="font-size:0.72rem;padding:2px 8px;">${badgeLabel}</span>
          <span class="muted-text" style="font-size:0.8rem;">${escapeHtml(formattedDt)}</span>
        </div>
        <div class="check-node-actions">
          <button type="button" class="btn btn-outline" style="font-size:0.74rem;padding:3px 8px;" onclick="event.stopPropagation();viewPastCheck(${campaignId}, ${cNum})">Open summary.md</button>
          <button type="button" class="btn btn-outline" style="font-size:0.74rem;padding:3px 8px;" onclick="event.stopPropagation();downloadCampaignReportJson(${campaignId}, ${cNum})">Download .json</button>
          <button type="button" class="btn btn-delete" style="font-size:0.74rem;padding:3px 8px;" onclick="event.stopPropagation();deleteCheck(${campaignId}, ${cNum})">🗑️ Delete</button>
        </div>
      </div>
      <div class="check-node-body" id="check-body-${campaignId}-${cNum}" style="display:none;"></div>
    `;

    const headerEl = node.querySelector('.check-node-header');
    const bodyEl = node.querySelector(`#check-body-${campaignId}-${cNum}`);
    const arrowEl = node.querySelector('.check-arrow');

    headerEl.addEventListener('click', async (e) => {
      if (e.target.closest('button')) return;
      const isOpen = bodyEl.style.display === 'block';
      if (isOpen) {
        bodyEl.style.display = 'none';
        arrowEl.textContent = '►';
        return;
      }
      bodyEl.style.display = 'block';
      arrowEl.textContent = '▼';

      if (bodyEl.dataset.loaded === '1') return;
      bodyEl.innerHTML = '<div class="muted-text">Loading check details...</div>';
      try {
        const res = await fetch(`/api/campaigns/${campaignId}/checks/${cNum}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const placements = (data.report && data.report.placements) || [];
        renderSeriesGroupedPlacements(bodyEl, placements);
        bodyEl.dataset.loaded = '1';
      } catch (err) {
        bodyEl.innerHTML = `<div class="muted-text">Failed to load check details: ${escapeHtml(err.message)}</div>`;
      }
    });

    return node;
  }

  window.toggleCampaignDetails = function (campaignId, headerElem) {
    const bodyElem = document.getElementById(`camp-body-${campaignId}`);
    if (!bodyElem) return;

    const arrowEl = headerElem.querySelector('.tree-arrow');
    if (bodyElem.style.display === 'block') {
      bodyElem.style.display = 'none';
      if (arrowEl) arrowEl.textContent = '►';
      return;
    }

    bodyElem.style.display = 'block';
    if (arrowEl) arrowEl.textContent = '▼';

    if (bodyElem.dataset.loaded === '1') return;

    const camp = campaignsById.get(campaignId);
    const checks = (camp && camp.checks) || [];
    bodyElem.innerHTML = '';

    if (checks.length === 0) {
      bodyElem.innerHTML = '<div class="muted-text">No checks recorded for this campaign.</div>';
      bodyElem.dataset.loaded = '1';
      return;
    }

    const recentChecks = checks.slice(0, 5);
    for (const ch of recentChecks) {
      bodyElem.appendChild(createCheckAccordionNode(campaignId, ch));
    }

    if (checks.length > 5) {
      const olderContainer = document.createElement('div');
      olderContainer.style.display = 'none';
      olderContainer.style.marginTop = '8px';

      const btnViewAll = document.createElement('button');
      btnViewAll.type = 'button';
      btnViewAll.className = 'btn btn-outline btn-view-all-checks';
      btnViewAll.textContent = `View all (${checks.length} checks)`;

      let olderRendered = false;
      btnViewAll.addEventListener('click', () => {
        if (!olderRendered) {
          for (const ch of checks.slice(5)) {
            olderContainer.appendChild(createCheckAccordionNode(campaignId, ch));
          }
          olderRendered = true;
        }
        const isShowing = olderContainer.style.display === 'block';
        olderContainer.style.display = isShowing ? 'none' : 'block';
        btnViewAll.textContent = isShowing ? `View all (${checks.length} checks)` : 'Show recent 5 checks';
      });

      bodyElem.appendChild(olderContainer);
      bodyElem.appendChild(btnViewAll);
    }

    bodyElem.dataset.loaded = '1';
  };

  window.deleteCheck = async function (campaignId, checkNum) {
    if (!confirm(`Are you sure you want to delete Check #${checkNum} for Campaign ${campaignId}?\nIts report and screenshots on disk will be permanently removed.`)) {
      return;
    }
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/checks/${checkNum}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Delete failed');
      }
      await loadCampaignsTree();
    } catch (err) {
      alert(`Error deleting check: ${err.message}`);
    }
  };

  window.deleteCampaign = async function (campaignId, campaignName) {
    if (!confirm(`Are you sure you want to delete campaign "${campaignName}" (ID: ${campaignId})?\nAll stored check reports, data, and snapshots will be permanently removed.`)) {
      return;
    }
    try {
      const res = await fetch(`/api/campaigns/${campaignId}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Delete failed');
      }
      await loadCampaignsTree();
    } catch (err) {
      alert(`Error deleting campaign: ${err.message}`);
    }
  };

  window.viewPastCheck = async function (campaignId, checkId) {
    if (!checkId) return;
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/checks/${checkId}`);
      const data = await res.json();
      currentSummaryMd = data.summary_markdown;
      currentSummaryFilename = `summary_campaign${campaignId}_check${checkId}.md`;
      currentReportJson = data.report;

      modalSummaryTitle.textContent = `Report: ${data.report.campaign_name || `Campaign ${campaignId}`} — Check #${checkId}`;
      modalSummaryContent.textContent = currentSummaryMd;
      modalSummary.style.display = 'flex';
    } catch (err) {
      alert(`Could not load report: ${err.message}`);
    }
  };

  async function loadReportData(campaignId, checkId) {
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/checks/${checkId}`);
      const data = await res.json();
      currentSummaryMd = data.summary_markdown;
      currentReportJson = data.report;
    } catch (err) {
      console.error(err);
    }
  }

  btnCloseModal.addEventListener('click', () => (modalSummary.style.display = 'none'));
  btnDismissModal.addEventListener('click', () => (modalSummary.style.display = 'none'));

  if (btnDownloadSummary) {
    btnDownloadSummary.addEventListener('click', () => {
      const blob = new Blob([currentSummaryMd || ''], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = currentSummaryFilename || 'summary.md';
      a.click();
      URL.revokeObjectURL(url);
    });
  }

  async function copyText(text) {
    if (navigator.clipboard) return navigator.clipboard.writeText(text);
    // navigator.clipboard is missing on plain HTTP (LAN IP access)
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    if (!ok) throw new Error('Browser blocked copying');
  }

  btnCopySummary.addEventListener('click', async () => {
    try {
      await copyText(currentSummaryMd || '');
      btnCopySummary.textContent = 'Copied!';
    } catch (err) {
      btnCopySummary.textContent = 'Copy failed';
    }
    setTimeout(() => (btnCopySummary.textContent = 'Copy Markdown'), 2000);
  });

  async function restoreCurrentJob() {
    try {
      const res = await fetch('/api/jobs/current');
      if (!res.ok) return;
      const job = await res.json();
      if (!job || !job.job_id) return;

      const isActive = ['RUNNING', 'CANCEL_REQUESTED', 'CANCELLING'].includes(job.status);
      if (!isActive) {
        try {
          if (localStorage.getItem(DISMISSED_LIVE_JOB_STORAGE_KEY) === job.job_id) return;
        } catch (_) {}
      }
      activeJobId = isActive ? job.job_id : null;
      lastDisplayedJobId = job.job_id;
      activeJobType = job.job_type;

      resetLiveResults();
      liveSection.style.display = 'block';

      if (job.job_type === 'TAG_AUDIT') {
        const camps = job.campaigns || [];
        const totalCamps = camps.length || 1;
        liveRunTitle.textContent = 'Tag Audit Result (In-Memory)';
        liveRunSubtitle.textContent = totalCamps > 1
          ? `${totalCamps} Campaigns | ${job.total_placements} Tags`
          : `Model: ${job.target_model || 'Ranger'} | Type: ${job.campaign_type || 'RAQ'}`;
      } else {
        const camps = job.campaigns || [];
        const totalCamps = camps.length || 1;
        liveRunTitle.textContent = `Live Audit Results (${totalCamps} Campaign${totalCamps > 1 ? 's' : ''})`;
        liveRunSubtitle.textContent = `Total Placements: ${job.total_placements}`;
      }

      const displayVerdict = job.verdict || (isActive ? 'RUNNING' : job.status);
      if (isActive) {
        liveVerdictBadge.className = 'verdict-badge pending';
        liveVerdictBadge.textContent = job.status === 'RUNNING' ? 'RUNNING' : 'CANCELLING';
      } else {
        liveVerdictBadge.className = `verdict-badge ${getVerdictBadgeClass(displayVerdict)}`;
        liveVerdictBadge.textContent = getVerdictBadgeLabel(displayVerdict);
      }

      auditStats.total = job.total_placements || 0;
      auditStats.completed = job.completed_placements || 0;
      auditStats.passed = (job.metrics && job.metrics.passed) || 0;
      auditStats.warning = (job.metrics && job.metrics.warning) || 0;
      auditStats.failed = (job.metrics && job.metrics.failed) || 0;
      auditStats.fail_warning = (job.metrics && job.metrics.fail_warning) || 0;
      updateProgress();

      if (job.unrun_summary && cancelStatusNotice) {
        cancelStatusNotice.textContent = job.unrun_summary;
        cancelStatusNotice.style.display = 'block';
      }

      const isTagAudit = job.job_type === 'TAG_AUDIT';
      const camps = job.campaigns || [];
      for (const camp of camps) {
        const state = createLiveCampaignCard(camp, { expanded: isTagAudit });
        if (camp.in_memory !== undefined) state.in_memory = camp.in_memory;
        if (camp.summary_markdown) state.summary_markdown = camp.summary_markdown;
        if (camp.report_json) state.report_json = camp.report_json;
        if (!isActive && state.badgeEl) {
          const cVerdict = camp.verdict || displayVerdict;
          state.badgeEl.className = `verdict-badge ${getVerdictBadgeClass(cVerdict)}`;
          state.badgeEl.textContent = getVerdictBadgeLabel(cVerdict);
        }
      }

      for (const p of (job.results || [])) {
        const cid = p.campaign_id || (isTagAudit ? 99999999 : null);
        let state = cid ? liveCampaignStates[cid] : null;
        if (!state && cid) {
          state = createLiveCampaignCard({
            campaign_id: cid,
            target_model: job.target_model || 'Unknown',
            campaign_type: job.campaign_type || 'Unknown',
            check_id: 1,
            total_placements: job.total_placements || 1,
            in_memory: isTagAudit,
          }, { expanded: isTagAudit });
        }
        if (state) {
          state.completed += 1;
          if (p.verdict === 'PASS') state.passed += 1;
          else if (p.verdict === 'WARNING') state.warning += 1;
          else if (p.verdict === 'FAIL_WARNING') state.fail_warning += 1;
          else state.failed += 1;
          updateCampaignCardStats(state);
          addPlacementToSeriesContainer(state.seriesContainer, state.seriesMap, p);
        }
        if (p.summary_markdown) {
          currentSummaryMd = p.summary_markdown;
          currentReportJson = p;
        }
      }

      if (!isActive) {
        for (const state of Object.values(liveCampaignStates)) {
          if (job.status === 'CANCELLED' && state.seriesMap) {
            for (const group of Object.values(state.seriesMap)) {
              if (group.totalExpected !== null && group.count < group.totalExpected && group.verdictBadge) {
                group.verdictBadge.className = 'verdict-badge cancelled';
                group.verdictBadge.textContent = '🚫 CANCELLED';
              }
            }
          }
          const isInMemory = state.in_memory || isTagAudit;
          const md = state.summary_markdown || currentSummaryMd;
          const rj = state.report_json || currentReportJson;
          if (state.btnOpen && (!isInMemory || md)) {
            state.btnOpen.style.display = 'inline-flex';
            state.btnOpen.onclick = (ev) => {
              ev.stopPropagation();
              if (isInMemory && md) {
                currentSummaryFilename = 'summary_tag_test.md';
                modalSummaryTitle.textContent = 'Executive Quality Control Audit Report';
                modalSummaryContent.textContent = md;
                modalSummary.style.display = 'flex';
              } else {
                viewPastCheck(state.campaign_id, state.check_id);
              }
            };
          }
          if (state.btnDownload && (!isInMemory || rj)) {
            state.btnDownload.style.display = 'inline-flex';
            state.btnDownload.onclick = (ev) => {
              ev.stopPropagation();
              if (isInMemory && rj) {
                const blob = new Blob([JSON.stringify(rj, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'report_tag_test.json';
                a.click();
                URL.revokeObjectURL(url);
              } else {
                downloadCampaignReportJson(state.campaign_id, state.check_id);
              }
            };
          }
        }
      }

      setJobControlsRunning(isActive, job.job_type, job.status);
      if (isActive) {
        startSSEStream(job.job_id);
      }
    } catch (err) {
      console.error('Failed to restore current job:', err);
    }
  }

  // ─────────────────────────────────────────────────────────────
  // STORAGE CLEANUP MODAL
  // ─────────────────────────────────────────────────────────────
  const btnStorageCleanup = document.getElementById('btn-storage-cleanup');
  const storageModal = document.getElementById('storage-cleanup-modal');
  const btnCloseStorageModal = document.getElementById('btn-close-storage-modal');
  const btnDismissStorageModal = document.getElementById('btn-dismiss-storage-modal');
  const storagePreviewSummary = document.getElementById('storage-preview-summary');
  const cleanup60dPreview = document.getElementById('cleanup-60d-preview');
  const cleanupKeep2Preview = document.getElementById('cleanup-keep2-preview');
  const cleanupAllPreview = document.getElementById('cleanup-all-preview');
  const btnCleanup60d = document.getElementById('btn-cleanup-60d');
  const btnCleanupKeep2 = document.getElementById('btn-cleanup-keep2');
  const btnCleanupAll = document.getElementById('btn-cleanup-all');
  const cleanupConfirmDivider = document.getElementById('cleanup-confirm-divider');
  const cleanupConfirmBox = document.getElementById('cleanup-confirm-box');
  const cleanupConfirmText = document.getElementById('cleanup-confirm-text');
  const btnCleanupCancelConfirm = document.getElementById('btn-cleanup-cancel-confirm');
  const btnCleanupExecuteConfirm = document.getElementById('btn-cleanup-execute-confirm');
  const cleanupActiveJobBox = document.getElementById('cleanup-active-job-box');
  const btnCleanupAbortActive = document.getElementById('btn-cleanup-abort-active');
  const btnCleanupExcludeActive = document.getElementById('btn-cleanup-exclude-active');
  const cleanupStatusMsg = document.getElementById('cleanup-status-msg');

  let pendingCleanupMode = null;
  let lastCleanupPreview = null;

  function resetCleanupPrompts() {
    pendingCleanupMode = null;
    if (cleanupConfirmDivider) cleanupConfirmDivider.style.display = 'none';
    if (cleanupConfirmBox) cleanupConfirmBox.style.display = 'none';
    if (cleanupActiveJobBox) cleanupActiveJobBox.style.display = 'none';
  }

  function showCleanupStatus(message, isError = false) {
    if (!cleanupStatusMsg) return;
    cleanupStatusMsg.textContent = message;
    cleanupStatusMsg.style.color = isError ? 'var(--fail, #ef4444)' : 'var(--pass, #10b981)';
    cleanupStatusMsg.style.display = 'block';
  }

  async function loadStoragePreview() {
    if (!storagePreviewSummary) return;
    storagePreviewSummary.textContent = 'Loading storage preview...';
    try {
      const res = await fetch('/api/storage/cleanup-preview');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      lastCleanupPreview = data;
      storagePreviewSummary.textContent = `Stored: ${data.total_campaigns} campaigns, ${data.total_checks} checks, ${data.total_jobs} jobs` +
        (data.active_job_ids && data.active_job_ids.length ? ` (${data.active_job_ids.length} active job running)` : '');
      cleanup60dPreview.textContent = `Will delete ${data.older_than_60_days_checks} checks and ${data.older_than_60_days_empty_campaigns} empty campaigns.`;
      cleanupKeep2Preview.textContent = `Will delete ${data.beyond_recent_2_checks} older checks (keeping latest 2 per campaign).`;
      cleanupAllPreview.textContent = `Will delete ${data.total_campaigns} campaigns, ${data.total_checks} checks, ${data.total_jobs} jobs, and output files.`;
    } catch (err) {
      storagePreviewSummary.textContent = `Failed to load storage preview: ${err.message}`;
    }
  }

  function closeStorageModal() {
    if (storageModal) storageModal.style.display = 'none';
    resetCleanupPrompts();
    if (cleanupStatusMsg) cleanupStatusMsg.style.display = 'none';
  }

  if (btnStorageCleanup && storageModal) {
    btnStorageCleanup.addEventListener('click', () => {
      resetCleanupPrompts();
      if (cleanupStatusMsg) cleanupStatusMsg.style.display = 'none';
      storageModal.style.display = 'flex';
      loadStoragePreview();
    });
  }
  if (btnCloseStorageModal) btnCloseStorageModal.addEventListener('click', closeStorageModal);
  if (btnDismissStorageModal) btnDismissStorageModal.addEventListener('click', closeStorageModal);

  function promptCleanupConfirm(mode, message) {
    resetCleanupPrompts();
    pendingCleanupMode = mode;
    cleanupConfirmText.textContent = message;
    if (cleanupConfirmDivider) cleanupConfirmDivider.style.display = 'flex';
    cleanupConfirmBox.style.display = 'block';
  }

  if (btnCleanup60d) {
    btnCleanup60d.addEventListener('click', () => {
      const p = lastCleanupPreview || {};
      promptCleanupConfirm(
        'older_than_60_days',
        `Delete ${p.older_than_60_days_checks ?? 0} checks older than 60 days and ${p.older_than_60_days_empty_campaigns ?? 0} empty campaigns?`
      );
    });
  }
  if (btnCleanupKeep2) {
    btnCleanupKeep2.addEventListener('click', () => {
      const p = lastCleanupPreview || {};
      promptCleanupConfirm(
        'keep_recent_2',
        `Delete ${p.beyond_recent_2_checks ?? 0} checks and keep only the 2 most recent checks per campaign?`
      );
    });
  }
  if (btnCleanupAll) {
    btnCleanupAll.addEventListener('click', () => {
      const p = lastCleanupPreview || {};
      if (p.active_job_ids && p.active_job_ids.length > 0) {
        resetCleanupPrompts();
        if (cleanupConfirmDivider) cleanupConfirmDivider.style.display = 'flex';
        cleanupActiveJobBox.style.display = 'block';
      } else {
        promptCleanupConfirm(
          'delete_all',
          'Warning: This will permanently delete all stored campaigns, checks, history, jobs, and output files.'
        );
      }
    });
  }

  if (btnCleanupCancelConfirm) btnCleanupCancelConfirm.addEventListener('click', resetCleanupPrompts);
  if (btnCleanupAbortActive) btnCleanupAbortActive.addEventListener('click', resetCleanupPrompts);

  async function executeStorageCleanup(mode, excludeActiveJob = false) {
    resetCleanupPrompts();
    showCleanupStatus('Running cleanup...', false);
    try {
      const res = await fetch('/api/storage/cleanup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          dry_run: false,
          exclude_active_job: excludeActiveJob,
        }),
      });
      const data = await res.json();
      if (res.status === 409) {
        if (cleanupConfirmDivider) cleanupConfirmDivider.style.display = 'flex';
        cleanupActiveJobBox.style.display = 'block';
        showCleanupStatus(data.detail || 'An active job is running.', true);
        return;
      }
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      showCleanupStatus(
        `Cleanup complete: deleted ${data.deleted_checks ?? 0} checks and ${data.deleted_campaigns ?? 0} campaigns.`,
        false
      );
      await loadStoragePreview();
      await loadCampaignsTree();
    } catch (err) {
      showCleanupStatus(`Cleanup failed: ${err.message}`, true);
    }
  }

  if (btnCleanupExecuteConfirm) {
    btnCleanupExecuteConfirm.addEventListener('click', () => {
      if (pendingCleanupMode) {
        executeStorageCleanup(pendingCleanupMode, false);
      }
    });
  }
  if (btnCleanupExcludeActive) {
    btnCleanupExcludeActive.addEventListener('click', () => {
      executeStorageCleanup('delete_all', true);
    });
  }

  // ─────────────────────────────────────────────────────────────
  // THEME TOGGLE (DARK / LIGHT)
  // ─────────────────────────────────────────────────────────────
  const btnThemeToggle = document.getElementById('btn-theme-toggle');
  function applyTheme(theme) {
    const mode = theme === 'light' ? 'light' : 'dark';
    document.documentElement.dataset.theme = mode;
    if (btnThemeToggle) {
      btnThemeToggle.textContent = mode === 'light' ? '☀️ Light' : '🌙 Dark';
    }
    try {
      localStorage.setItem('qc_theme', mode);
    } catch (_) {}
  }

  let savedTheme = 'dark';
  try {
    savedTheme = localStorage.getItem('qc_theme') || 'dark';
  } catch (_) {}
  applyTheme(savedTheme);

  if (btnThemeToggle) {
    btnThemeToggle.addEventListener('click', () => {
      const current = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
      applyTheme(current === 'light' ? 'dark' : 'light');
    });
  }

  // ─────────────────────────────────────────────────────────────
  // CREATIVE IMAGE POPUP (DELEGATED)
  // ─────────────────────────────────────────────────────────────
  const imageModal = document.getElementById('image-modal');
  const imageModalImg = document.getElementById('image-modal-img');
  const imageModalLink = document.getElementById('image-modal-link');
  const btnCloseImageModal = document.getElementById('btn-close-image-modal');
  let imageModalOpener = null;

  function closeImageModal() {
    imageModal.style.display = 'none';
    if (imageModalOpener) imageModalOpener.focus();
    imageModalOpener = null;
  }

  document.addEventListener('click', (e) => {
    const thumb = e.target.closest('.creative-thumb');
    if (!thumb || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    imageModalOpener = thumb;
    imageModalImg.src = thumb.href;
    if (thumb.dataset.landing) imageModalLink.href = thumb.dataset.landing;
    else imageModalLink.removeAttribute('href');
    imageModal.style.display = 'flex';
    btnCloseImageModal.focus();
  });
  btnCloseImageModal.addEventListener('click', closeImageModal);
  imageModal.addEventListener('click', (e) => {
    if (e.target === imageModal) closeImageModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && imageModal.style.display !== 'none') closeImageModal();
  });

  // ─────────────────────────────────────────────────────────────
  // COPY JS TAG BUTTON (DELEGATED)
  // ─────────────────────────────────────────────────────────────
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('.btn-copy-tag');
    if (!btn) return;
    e.stopPropagation();
    const folder = btn.dataset.folder;
    if (!folder) return;

    const originalText = btn.textContent;
    btn.disabled = true;
    try {
      const res = await fetch(`/api/placements/tag?folder=${encodeURIComponent(folder)}`);
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      await copyText(data.tag || '');
      btn.textContent = '✓ Copied!';
      btn.classList.add('copied');
      setTimeout(() => {
        btn.textContent = originalText;
        btn.classList.remove('copied');
        btn.disabled = false;
      }, 1500);
    } catch (err) {
      btn.textContent = '❌ Copy failed';
      btn.title = err.message;
      setTimeout(() => {
        btn.textContent = originalText;
        btn.disabled = false;
      }, 2000);
    }
  });

  // ─────────────────────────────────────────────────────────────
  // CATALOG EDITOR MODAL (ford_catalog.json)
  // ─────────────────────────────────────────────────────────────
  const btnCatalogEditor = document.getElementById('btn-catalog-editor');
  const catalogModal = document.getElementById('catalog-editor-modal');
  const btnCloseCatalogModal = document.getElementById('btn-close-catalog-modal');
  const btnCatalogCancel = document.getElementById('btn-catalog-cancel');
  const btnCatalogReload = document.getElementById('btn-catalog-reload');
  const btnCatalogSave = document.getElementById('btn-catalog-save');
  const catalogTabForm = document.getElementById('catalog-tab-form');
  const catalogTabJson = document.getElementById('catalog-tab-json');
  const catalogFormView = document.getElementById('catalog-form-view');
  const catalogJsonView = document.getElementById('catalog-json-view');
  const catalogActiveJobBanner = document.getElementById('catalog-active-job-banner');
  const catalogStatusBanner = document.getElementById('catalog-status-banner');
  const catalogDefaultModelSel = document.getElementById('catalog-default-model');
  const catalogDefaultSeriesSel = document.getElementById('catalog-default-series');
  const catalogModelsList = document.getElementById('catalog-models-list');
  const btnCatalogAddModel = document.getElementById('btn-catalog-add-model');
  const catalogAliasesTbody = document.getElementById('catalog-aliases-tbody');
  const btnCatalogAddAlias = document.getElementById('btn-catalog-add-alias');
  const catalogRawJson = document.getElementById('catalog-raw-json');
  const catalogJsonSyntaxStatus = document.getElementById('catalog-json-syntax-status');

  let catalogDraft = null;
  let catalogVersion = null;
  let catalogSavedSnapshot = '';
  let catalogMode = 'form';

  function canonicalStringify(value) {
    if (Array.isArray(value)) {
      return '[' + value.map(canonicalStringify).join(',') + ']';
    }
    if (value && typeof value === 'object') {
      const keys = Object.keys(value).sort();
      return '{' + keys.map(k => JSON.stringify(k) + ':' + canonicalStringify(value[k])).join(',') + '}';
    }
    return JSON.stringify(value);
  }

  function isCatalogDirty() {
    if (!catalogDraft) return false;
    if (catalogMode === 'json' && catalogRawJson) {
      try {
        const parsed = JSON.parse(catalogRawJson.value);
        return canonicalStringify(parsed) !== catalogSavedSnapshot;
      } catch (e) {
        return true;
      }
    }
    return canonicalStringify(catalogDraft) !== catalogSavedSnapshot;
  }

  function clearCatalogStatus() {
    if (!catalogStatusBanner) return;
    catalogStatusBanner.style.display = 'none';
    catalogStatusBanner.className = 'catalog-status';
    catalogStatusBanner.innerHTML = '';
    if (catalogModal) {
      catalogModal.querySelectorAll('.catalog-field-error').forEach(el => el.classList.remove('catalog-field-error'));
    }
  }

  function showCatalogStatus(kind, message, options = {}) {
    if (!catalogStatusBanner) return;
    catalogStatusBanner.className = `catalog-status catalog-status-${kind}`;
    catalogStatusBanner.style.display = kind === 'conflict' ? 'flex' : 'block';
    catalogStatusBanner.innerHTML = '';

    const textWrap = document.createElement('div');
    const mainText = document.createElement('div');
    mainText.textContent = message;
    textWrap.appendChild(mainText);

    if (Array.isArray(options.errors) && options.errors.length > 0) {
      const ul = document.createElement('ul');
      ul.className = 'catalog-status-list';
      options.errors.forEach(err => {
        const li = document.createElement('li');
        li.textContent = err.field ? `${err.field}: ${err.message}` : err.message;
        ul.appendChild(li);
      });
      textWrap.appendChild(ul);
    }
    catalogStatusBanner.appendChild(textWrap);

    if (options.showReloadButton) {
      const reloadBtn = document.createElement('button');
      reloadBtn.type = 'button';
      reloadBtn.className = 'btn btn-outline btn-sm';
      reloadBtn.textContent = 'Reload Latest';
      reloadBtn.addEventListener('click', () => loadCatalogEditor(false));
      catalogStatusBanner.appendChild(reloadBtn);
    }
  }

  function highlightCatalogErrorFields(errors) {
    if (!catalogModal || !Array.isArray(errors)) return;
    errors.forEach(err => {
      if (!err.field) return;
      const el = catalogModal.querySelector(`[data-field-path="${CSS.escape(err.field)}"]`);
      if (el) el.classList.add('catalog-field-error');
    });
  }

  function getAllDraftSeries() {
    const models = Array.isArray(catalogDraft?.models) ? catalogDraft.models : [];
    const seen = new Set();
    const out = [];
    models.forEach(m => {
      if (!Array.isArray(m.series)) return;
      m.series.forEach(s => {
        const clean = String(s || '').trim();
        if (clean && !seen.has(clean)) {
          seen.add(clean);
          out.push(clean);
        }
      });
    });
    return out;
  }

  function renderCatalogDefaults() {
    if (!catalogDefaultModelSel || !catalogDefaultSeriesSel || !catalogDraft) return;
    const models = Array.isArray(catalogDraft.models) ? catalogDraft.models : [];
    const visibleModels = models.filter(m => m && m.ui_visible !== false && String(m.name || '').trim());

    catalogDefaultModelSel.innerHTML = '';
    visibleModels.forEach(m => {
      const opt = document.createElement('option');
      opt.value = m.name;
      opt.textContent = m.name;
      catalogDefaultModelSel.appendChild(opt);
    });
    if (visibleModels.some(m => m.name === catalogDraft.default_model)) {
      catalogDefaultModelSel.value = catalogDraft.default_model;
    } else if (visibleModels.length > 0) {
      catalogDefaultModelSel.value = visibleModels[0].name;
      catalogDraft.default_model = visibleModels[0].name;
    }

    const selectedModel = visibleModels.find(m => m.name === catalogDraft.default_model);
    const modelSeries = Array.isArray(selectedModel?.series) ? selectedModel.series : [];
    catalogDefaultSeriesSel.innerHTML = '';
    modelSeries.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s;
      opt.textContent = s;
      catalogDefaultSeriesSel.appendChild(opt);
    });
    if (modelSeries.includes(catalogDraft.default_series)) {
      catalogDefaultSeriesSel.value = catalogDraft.default_series;
    } else if (modelSeries.length > 0) {
      catalogDefaultSeriesSel.value = modelSeries[0];
      catalogDraft.default_series = modelSeries[0];
    }
  }

  function createChipEditor(items, fieldPath, placeholder, onChange) {
    const wrap = document.createElement('div');
    wrap.className = 'catalog-chip-field';
    wrap.dataset.fieldPath = fieldPath;

    const listEl = document.createElement('div');
    listEl.className = 'catalog-chip-list';

    items.forEach((val, chipIdx) => {
      const chip = document.createElement('span');
      chip.className = 'catalog-chip';
      const txt = document.createElement('span');
      txt.textContent = val;
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'catalog-chip-remove';
      removeBtn.title = `Remove ${val}`;
      removeBtn.innerHTML = '&times;';
      removeBtn.addEventListener('click', () => {
        items.splice(chipIdx, 1);
        onChange();
      });
      chip.appendChild(txt);
      chip.appendChild(removeBtn);
      listEl.appendChild(chip);
    });

    const addWrap = document.createElement('div');
    addWrap.className = 'catalog-chip-add';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'catalog-chip-input';
    input.placeholder = placeholder;
    const addBtn = document.createElement('button');
    addBtn.type = 'button';
    addBtn.className = 'btn btn-outline btn-sm';
    addBtn.textContent = '+';

    const commitChip = () => {
      const v = input.value.trim();
      if (!v) return;
      items.push(v);
      input.value = '';
      onChange();
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        commitChip();
      }
    });
    addBtn.addEventListener('click', commitChip);

    addWrap.appendChild(input);
    addWrap.appendChild(addBtn);
    listEl.appendChild(addWrap);
    wrap.appendChild(listEl);
    return wrap;
  }

  function renderCatalogModels() {
    if (!catalogModelsList || !catalogDraft) return;
    const models = Array.isArray(catalogDraft.models) ? catalogDraft.models : [];
    catalogModelsList.innerHTML = '';

    models.forEach((m, idx) => {
      if (!Array.isArray(m.keywords)) m.keywords = [];
      if (!Array.isArray(m.series)) m.series = [];

      const card = document.createElement('div');
      card.className = 'catalog-model-card';
      card.dataset.fieldPath = `models[${idx}]`;

      const header = document.createElement('div');
      header.className = 'catalog-model-header';
      const orderLabel = document.createElement('span');
      orderLabel.className = 'catalog-model-order-label';
      orderLabel.textContent = `#${idx + 1} ${m.name || '(Unnamed Model)'}`;
      header.appendChild(orderLabel);

      const actions = document.createElement('div');
      actions.className = 'catalog-model-actions';

      const btnUp = document.createElement('button');
      btnUp.type = 'button';
      btnUp.className = 'btn btn-outline btn-sm';
      btnUp.textContent = '↑ Up';
      btnUp.disabled = idx === 0;
      btnUp.addEventListener('click', () => {
        if (idx === 0) return;
        const [moved] = models.splice(idx, 1);
        models.splice(idx - 1, 0, moved);
        renderCatalogForm();
      });

      const btnDown = document.createElement('button');
      btnDown.type = 'button';
      btnDown.className = 'btn btn-outline btn-sm';
      btnDown.textContent = '↓ Down';
      btnDown.disabled = idx === models.length - 1;
      btnDown.addEventListener('click', () => {
        if (idx >= models.length - 1) return;
        const [moved] = models.splice(idx, 1);
        models.splice(idx + 1, 0, moved);
        renderCatalogForm();
      });

      const btnDel = document.createElement('button');
      btnDel.type = 'button';
      btnDel.className = 'btn btn-outline btn-sm';
      btnDel.textContent = 'Delete';
      btnDel.addEventListener('click', () => {
        if (models.length <= 1) {
          showCatalogStatus('warning', 'At least one model must remain in the catalog.');
          return;
        }
        models.splice(idx, 1);
        renderCatalogForm();
      });

      actions.appendChild(btnUp);
      actions.appendChild(btnDown);
      actions.appendChild(btnDel);
      header.appendChild(actions);
      card.appendChild(header);

      const grid = document.createElement('div');
      grid.className = 'catalog-model-grid';

      const nameField = document.createElement('div');
      nameField.className = 'option-field';
      const nameLabel = document.createElement('label');
      nameLabel.textContent = 'Model Name';
      const nameInput = document.createElement('input');
      nameInput.type = 'text';
      nameInput.value = m.name || '';
      nameInput.dataset.fieldPath = `models[${idx}].name`;
      nameInput.addEventListener('input', () => {
        m.name = nameInput.value;
        orderLabel.textContent = `#${idx + 1} ${m.name || '(Unnamed Model)'}`;
        renderCatalogDefaults();
      });
      nameField.appendChild(nameLabel);
      nameField.appendChild(nameInput);

      const visLabel = document.createElement('label');
      visLabel.className = 'catalog-model-visible';
      visLabel.title = 'Uncheck for hidden sub-models';
      const visCheck = document.createElement('input');
      visCheck.type = 'checkbox';
      visCheck.checked = m.ui_visible !== false;
      visCheck.addEventListener('change', () => {
        m.ui_visible = visCheck.checked;
        renderCatalogDefaults();
      });
      const visText = document.createElement('span');
      visText.textContent = 'UI Visible';
      visLabel.appendChild(visCheck);
      visLabel.appendChild(visText);

      grid.appendChild(nameField);
      grid.appendChild(visLabel);
      card.appendChild(grid);

      const kwLabel = document.createElement('label');
      kwLabel.textContent = 'Detection Keywords';
      kwLabel.style.fontSize = '0.78rem';
      kwLabel.style.color = 'var(--text-muted)';
      card.appendChild(kwLabel);
      card.appendChild(createChipEditor(m.keywords, `models[${idx}].keywords`, 'Add keyword...', () => renderCatalogModels()));

      const seriesLabel = document.createElement('label');
      seriesLabel.textContent = 'Series';
      seriesLabel.style.fontSize = '0.78rem';
      seriesLabel.style.color = 'var(--text-muted)';
      card.appendChild(seriesLabel);
      card.appendChild(createChipEditor(m.series, `models[${idx}].series`, 'Add series...', () => renderCatalogForm()));

      catalogModelsList.appendChild(card);
    });
  }

  function renderCatalogAliases() {
    if (!catalogAliasesTbody || !catalogDraft) return;
    if (!catalogDraft.series_aliases || typeof catalogDraft.series_aliases !== 'object') {
      catalogDraft.series_aliases = {};
    }
    const allSeries = getAllDraftSeries();
    const entries = Object.entries(catalogDraft.series_aliases);
    catalogAliasesTbody.innerHTML = '';

    entries.forEach(([aliasKey, targetVal]) => {
      const tr = document.createElement('tr');
      const tdKey = document.createElement('td');
      const keyInput = document.createElement('input');
      keyInput.type = 'text';
      keyInput.value = aliasKey;
      keyInput.dataset.fieldPath = `series_aliases.${aliasKey}`;
      keyInput.addEventListener('blur', () => {
        const nextKey = keyInput.value.trim().toUpperCase();
        if (!nextKey || nextKey === aliasKey) {
          keyInput.value = aliasKey;
          return;
        }
        if (Object.prototype.hasOwnProperty.call(catalogDraft.series_aliases, nextKey)) {
          showCatalogStatus('warning', `Alias key "${nextKey}" already exists.`);
          keyInput.value = aliasKey;
          return;
        }
        const rebuilt = {};
        Object.entries(catalogDraft.series_aliases).forEach(([k, v]) => {
          rebuilt[k === aliasKey ? nextKey : k] = v;
        });
        catalogDraft.series_aliases = rebuilt;
        renderCatalogAliases();
      });
      tdKey.appendChild(keyInput);

      const tdTarget = document.createElement('td');
      const targetSel = document.createElement('select');
      if (targetVal && !allSeries.includes(targetVal)) {
        const staleOpt = document.createElement('option');
        staleOpt.value = targetVal;
        staleOpt.textContent = `${targetVal} (missing)`;
        targetSel.appendChild(staleOpt);
      }
      allSeries.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s;
        opt.textContent = s;
        targetSel.appendChild(opt);
      });
      targetSel.value = targetVal;
      targetSel.addEventListener('change', () => {
        catalogDraft.series_aliases[aliasKey] = targetSel.value;
      });
      tdTarget.appendChild(targetSel);

      const tdDel = document.createElement('td');
      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn btn-outline btn-sm';
      delBtn.innerHTML = '&times;';
      delBtn.title = `Remove alias ${aliasKey}`;
      delBtn.addEventListener('click', () => {
        delete catalogDraft.series_aliases[aliasKey];
        renderCatalogAliases();
      });
      tdDel.appendChild(delBtn);

      tr.appendChild(tdKey);
      tr.appendChild(tdTarget);
      tr.appendChild(tdDel);
      catalogAliasesTbody.appendChild(tr);
    });
  }

  function renderCatalogForm() {
    renderCatalogDefaults();
    renderCatalogModels();
    renderCatalogAliases();
  }

  function updateJsonSyntaxIndicator() {
    if (!catalogRawJson || !catalogJsonSyntaxStatus) return true;
    try {
      JSON.parse(catalogRawJson.value);
      catalogJsonSyntaxStatus.textContent = 'Valid JSON';
      catalogJsonSyntaxStatus.classList.remove('invalid');
      return true;
    } catch (e) {
      catalogJsonSyntaxStatus.textContent = `JSON syntax error: ${e.message}`;
      catalogJsonSyntaxStatus.classList.add('invalid');
      return false;
    }
  }

  function setCatalogMode(nextMode) {
    if (nextMode === catalogMode) return;
    if (nextMode === 'json') {
      clearCatalogStatus();
      catalogRawJson.value = JSON.stringify(catalogDraft, null, 2);
      updateJsonSyntaxIndicator();
      catalogMode = 'json';
    } else {
      try {
        const parsed = JSON.parse(catalogRawJson.value);
        catalogDraft = parsed;
        renderCatalogForm();
        catalogMode = 'form';
        showCatalogStatus('warning', 'Switched to Form View. Structural changes will be validated when you click Save Catalog.');
      } catch (e) {
        showCatalogStatus('error', `Cannot switch to Form View: ${e.message}`);
        return;
      }
    }
    catalogTabForm.classList.toggle('active', catalogMode === 'form');
    catalogTabJson.classList.toggle('active', catalogMode === 'json');
    catalogFormView.style.display = catalogMode === 'form' ? 'block' : 'none';
    catalogJsonView.style.display = catalogMode === 'json' ? 'block' : 'none';
  }

  async function loadCatalogEditor(confirmIfDirty = false) {
    if (confirmIfDirty && isCatalogDirty()) {
      if (!window.confirm('Discard unsaved catalog changes and reload from disk?')) {
        return;
      }
    }
    clearCatalogStatus();
    try {
      const res = await fetch('/api/catalog');
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      catalogVersion = data.version;
      catalogDraft = JSON.parse(JSON.stringify(data.catalog));
      catalogSavedSnapshot = canonicalStringify(catalogDraft);
      if (catalogActiveJobBanner) {
        catalogActiveJobBanner.style.display =
          Array.isArray(data.active_job_ids) && data.active_job_ids.length > 0 ? 'block' : 'none';
      }
      catalogMode = 'form';
      catalogTabForm.classList.add('active');
      catalogTabJson.classList.remove('active');
      catalogFormView.style.display = 'block';
      catalogJsonView.style.display = 'none';
      renderCatalogForm();
      if (catalogRawJson) catalogRawJson.value = JSON.stringify(catalogDraft, null, 2);
      updateJsonSyntaxIndicator();
    } catch (e) {
      showCatalogStatus('error', `Failed to load catalog: ${e.message}`);
    }
  }

  function closeCatalogModal() {
    if (!catalogModal) return;
    if (isCatalogDirty()) {
      if (!window.confirm('You have unsaved catalog changes. Close without saving?')) {
        return;
      }
    }
    catalogModal.style.display = 'none';
  }

  async function saveCatalogEditor() {
    clearCatalogStatus();
    let payloadObj = catalogDraft;
    if (catalogMode === 'json') {
      try {
        payloadObj = JSON.parse(catalogRawJson.value);
        catalogDraft = payloadObj;
      } catch (e) {
        showCatalogStatus('error', `Cannot save invalid JSON: ${e.message}`);
        return;
      }
    }

    if (!btnCatalogSave) return;
    btnCatalogSave.disabled = true;
    const origText = btnCatalogSave.textContent;
    btnCatalogSave.textContent = 'Saving...';

    try {
      const res = await fetch('/api/catalog', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...payloadObj,
          expected_version: catalogVersion,
        }),
      });
      const data = await res.json().catch(() => ({}));

      if (res.status === 409) {
        showCatalogStatus('conflict', data.detail || 'Catalog was modified externally. Reload before saving.', {
          showReloadButton: true,
        });
        return;
      }
      if (res.status === 400) {
        showCatalogStatus('error', data.detail || 'Catalog validation failed.', {
          errors: data.errors || [],
        });
        highlightCatalogErrorFields(data.errors || []);
        return;
      }
      if (res.status === 422) {
        const errors = Array.isArray(data.detail)
          ? data.detail.map(d => ({ field: (d.loc || []).slice(1).join('.'), message: d.msg }))
          : [{ field: '', message: data.detail || 'Invalid payload structure.' }];
        showCatalogStatus('error', 'Invalid catalog payload.', { errors });
        return;
      }
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }

      catalogVersion = data.version;
      catalogDraft = JSON.parse(JSON.stringify(data.catalog));
      catalogSavedSnapshot = canonicalStringify(catalogDraft);
      if (catalogMode === 'form') {
        renderCatalogForm();
      } else if (catalogRawJson) {
        catalogRawJson.value = JSON.stringify(catalogDraft, null, 2);
        updateJsonSyntaxIndicator();
      }
      await loadOfficialSeries();
      showCatalogStatus('success', 'Catalog saved and applied immediately.');
    } catch (e) {
      showCatalogStatus('error', `Failed to save catalog: ${e.message}`);
    } finally {
      btnCatalogSave.disabled = false;
      btnCatalogSave.textContent = origText;
    }
  }

  if (btnCatalogEditor && catalogModal) {
    btnCatalogEditor.addEventListener('click', () => {
      catalogModal.style.display = 'flex';
      loadCatalogEditor(false);
    });
  }
  if (btnCloseCatalogModal) btnCloseCatalogModal.addEventListener('click', closeCatalogModal);
  if (btnCatalogCancel) btnCatalogCancel.addEventListener('click', closeCatalogModal);
  if (btnCatalogReload) btnCatalogReload.addEventListener('click', () => loadCatalogEditor(true));
  if (btnCatalogSave) btnCatalogSave.addEventListener('click', saveCatalogEditor);
  if (catalogTabForm) catalogTabForm.addEventListener('click', () => setCatalogMode('form'));
  if (catalogTabJson) catalogTabJson.addEventListener('click', () => setCatalogMode('json'));
  if (catalogRawJson) catalogRawJson.addEventListener('input', updateJsonSyntaxIndicator);

  if (catalogDefaultModelSel) {
    catalogDefaultModelSel.addEventListener('change', () => {
      if (!catalogDraft) return;
      catalogDraft.default_model = catalogDefaultModelSel.value;
      renderCatalogDefaults();
    });
  }
  if (catalogDefaultSeriesSel) {
    catalogDefaultSeriesSel.addEventListener('change', () => {
      if (!catalogDraft) return;
      catalogDraft.default_series = catalogDefaultSeriesSel.value;
    });
  }
  if (btnCatalogAddModel) {
    btnCatalogAddModel.addEventListener('click', () => {
      if (!catalogDraft) return;
      if (!Array.isArray(catalogDraft.models)) catalogDraft.models = [];
      catalogDraft.models.push({
        name: '',
        ui_visible: true,
        keywords: [],
        series: ['No Serie'],
      });
      renderCatalogForm();
    });
  }
  if (btnCatalogAddAlias) {
    btnCatalogAddAlias.addEventListener('click', () => {
      if (!catalogDraft) return;
      if (!catalogDraft.series_aliases || typeof catalogDraft.series_aliases !== 'object') {
        catalogDraft.series_aliases = {};
      }
      const allSeries = getAllDraftSeries();
      const defaultTarget = allSeries[0] || '';
      let key = 'NEW_ALIAS';
      let i = 1;
      while (Object.prototype.hasOwnProperty.call(catalogDraft.series_aliases, key)) {
        key = `NEW_ALIAS_${i++}`;
      }
      catalogDraft.series_aliases[key] = defaultTarget;
      renderCatalogAliases();
    });
  }

  // Initial load
  loadCampaignsTree();
  checkDeviceGeminiKeyOnOpen();
  restoreCurrentJob();
});
