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
  const btnCancelStaged = document.getElementById('btn-cancel-staged');
  const btnIncConcurrency = document.getElementById('btn-inc-concurrency');
  const btnDecConcurrency = document.getElementById('btn-dec-concurrency');
  const concurrencyVal = document.getElementById('concurrency-val');
  // OCR backend selector and persistence scope ("Only for this run" vs "Save as default")
  const ocrBackendSelect = document.getElementById('ocr-backend-select');
  const ocrScopeSelect = document.getElementById('ocr-scope-select');
  const ocrStatusMsg = document.getElementById('ocr-status-msg');
  let ocrStatusTimer = null;

  const savedBackend = localStorage.getItem('ocrBackend');
  if (savedBackend) {
    ocrBackendSelect.value = savedBackend;
    ocrScopeSelect.value = 'default';
  }

  function showOcrStatus(text) {
    if (!ocrStatusMsg) return;
    ocrStatusMsg.textContent = text;
    ocrStatusMsg.style.display = 'inline';
    if (ocrStatusTimer) clearTimeout(ocrStatusTimer);
    ocrStatusTimer = setTimeout(() => {
      ocrStatusMsg.style.display = 'none';
    }, 2000);
  }

  function handleOcrPreferenceChange() {
    if (ocrScopeSelect.value === 'default') {
      localStorage.setItem('ocrBackend', ocrBackendSelect.value);
      showOcrStatus('Saved as default');
    } else {
      showOcrStatus('For this run only');
    }
  }

  ocrBackendSelect.addEventListener('change', handleOcrPreferenceChange);
  ocrScopeSelect.addEventListener('change', handleOcrPreferenceChange);

  // Single Tag Elements
  const singleTagInput = document.getElementById('single-tag-input');
  const tagDimInput = document.getElementById('tag-dim-input');
  const tagModelInput = document.getElementById('tag-model-input');
  const tagTypeInput = document.getElementById('tag-type-input');
  const btnTestTag = document.getElementById('btn-test-tag');
  const tagTestProgress = document.getElementById('tag-test-progress');
  const tagTestStatus = document.getElementById('tag-test-status');
  const tagTestPct = document.getElementById('tag-test-pct');
  const tagTestProgressFill = document.getElementById('tag-test-progress-fill');

  // Live Results Elements
  const liveSection = document.getElementById('live-results-section');
  const liveRunTitle = document.getElementById('live-run-title');
  const liveRunSubtitle = document.getElementById('live-run-subtitle');
  const liveVerdictBadge = document.getElementById('live-verdict-badge');
  const progressBarFill = document.getElementById('progress-bar-fill');
  const progressText = document.getElementById('progress-text');
  const progressCounts = document.getElementById('progress-counts');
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
  let pendingFirstOpenAck = false;

  function getOrCreateDeviceId() {
    let deviceId = localStorage.getItem('qc_device_id');
    if (!deviceId) {
      if (window.crypto && typeof window.crypto.randomUUID === 'function') {
        deviceId = window.crypto.randomUUID();
      } else {
        deviceId = 'dev-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
      }
      localStorage.setItem('qc_device_id', deviceId);
    }
    return deviceId;
  }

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
  let concurrency = 8;
  let currentSummaryMd = '';
  let currentReportJson = null;
  let eventSource = null;
  let auditStats = { total: 0, completed: 0, passed: 0, warning: 0, failed: 0, fail_warning: 0 };
  let ocrErrorPopupShownForRun = false;

  function getVerdictBadgeClass(verdict) {
    if (verdict === 'PASS') return 'pass';
    if (verdict === 'WARNING') return 'warning';
    if (verdict === 'FAIL_WARNING') return 'fail-warning';
    return 'fail';
  }

  function getVerdictBadgeLabel(verdict) {
    if (verdict === 'PASS') return '✅ PASS';
    if (verdict === 'WARNING') return '⚠️ WARNING';
    if (verdict === 'FAIL_WARNING') return '❌ FAIL ⚠️';
    return '❌ FAIL';
  }

  function getVerdictIcon(verdict) {
    if (verdict === 'PASS') return '✅';
    if (verdict === 'WARNING') return '⚠️';
    if (verdict === 'FAIL_WARNING') return '❌⚠️';
    return '❌';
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
      stagedFileName.textContent = data.filename;
      if (data.total_campaigns > 1) {
        const sheetsDesc = data.worksheets && data.worksheets.length > 0 ? ` across ${data.worksheets.length} worksheets (${data.worksheets.join(', ')})` : '';
        stagedSummary.textContent = `(${data.total_placements} placements in ${data.total_campaigns} campaigns${sheetsDesc})`;
      } else {
        stagedSummary.textContent = `(${data.total_placements} placements, Campaign ${data.campaign_id}: ${data.campaign_name})`;
      }

      stagedCard.style.display = 'flex';
      dropzone.style.display = 'none';
    } catch (err) {
      alert(`Error reading file: ${err.message}`);
    } finally {
      dropzone.querySelector('.dropzone-text').innerHTML =
        '<strong>Drag & Drop Excel File Here</strong>, or <span>click to browse</span> (.xlsx)';
    }
  }

  btnCancelStaged.addEventListener('click', () => {
    stagedPath = null;
    stagedCard.style.display = 'none';
    dropzone.style.display = 'block';
    fileInput.value = '';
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

  btnStartAudit.addEventListener('click', async () => {
    if (!stagedPath) return;

    btnStartAudit.disabled = true;
    btnStartAudit.textContent = 'Starting Engine...';

    const formData = new FormData();
    formData.append('staged_path', stagedPath);
    formData.append('concurrency', concurrency);
    formData.append('ocr_backend', ocrBackendSelect.value);

    try {
      const res = await fetch('/api/audit', {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      const jobId = data.job_id;

      // Reset Live Results view
      resetLiveResults();
      liveSection.style.display = 'block';
      liveSection.scrollIntoView({ behavior: 'smooth' });

      startSSEStream(jobId);
    } catch (err) {
      alert(`Failed to start audit: ${err.message}`);
      btnStartAudit.disabled = false;
      btnStartAudit.textContent = 'Start Full Campaign Audit';
    }
  });

  let liveCampaignStates = {};

  function resetLiveResults() {
    const container = ensureLiveCampaignsContainer();
    if (container) container.innerHTML = '';
    liveCampaignStates = {};
    progressBarFill.style.width = '0%';
    liveVerdictBadge.className = 'verdict-badge pending';
    liveVerdictBadge.textContent = 'RUNNING';
    auditStats = { total: 0, completed: 0, passed: 0, warning: 0, failed: 0, fail_warning: 0 };
    ocrErrorPopupShownForRun = false;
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

    const selectedBackend = ocrBackendSelect ? ocrBackendSelect.value : 'auto';
    const errText = (failureInfo && failureInfo.error) ? failureInfo.error : '';
    const errCode = (failureInfo && failureInfo.errorCode) ? failureInfo.errorCode : '';
    const isGeminiKeyIssue = errCode
      ? errCode === 'authentication_failed'
      : isGeminiApiKeyError(errText, selectedBackend);

    ocrErrorContext.textContent = `Placement ${failureInfo.placementId} — Creative ${failureInfo.creativeId}: OCR infrastructure failed. This creative cannot be evaluated for CTA compliance.`;

    if (isGeminiKeyIssue) {
      ocrErrorExplanation.textContent =
        'Why this occurred: Gemini Vision was selected for OCR, but no valid Gemini API key is configured. Without an API key, Gemini Vision cannot extract banner text to verify CTA compliance. You can enter a Gemini API key below, or click Ignore to continue.';
    } else if (errCode === 'transient_unavailable') {
      ocrErrorExplanation.textContent =
        'Why this occurred: Gemini Vision is temporarily overloaded or unavailable. Try again shortly, or switch the OCR engine to Apple Vision or EasyOCR.';
    } else if (errCode === 'quota_exceeded') {
      ocrErrorExplanation.textContent =
        'Why this occurred: Gemini Vision API quota or rate limit was exceeded. Check your Google AI quota or switch the OCR engine to Apple Vision or EasyOCR.';
    } else if (errCode === 'permission_denied') {
      ocrErrorExplanation.textContent =
        'Why this occurred: The configured Gemini API credentials do not have permission to access the requested model or API. Check your project permissions or switch OCR engines.';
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
  wireVisibilityToggle(btnToggleCurrentKeyVis, currentGeminiKeyDisplay);
  wireVisibilityToggle(btnToggleNewKeyVis, newGeminiKeyInput);

  function populateGeminiKeyModal(data, isFirstOpen) {
    const hasKey = Boolean(data && data.configured && data.api_key);
    if (currentGeminiKeyDisplay) {
      currentGeminiKeyDisplay.value = hasKey ? data.api_key : '';
      currentGeminiKeyDisplay.type = hasKey ? 'password' : 'text';
    }
    if (btnToggleCurrentKeyVis) {
      btnToggleCurrentKeyVis.textContent = 'Show';
      btnToggleCurrentKeyVis.disabled = !hasKey;
    }
    if (btnDeleteGeminiKey) {
      btnDeleteGeminiKey.disabled = !hasKey;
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
      geminiKeyFirstOpenBanner.style.display = isFirstOpen ? 'block' : 'none';
    }
    if (btnCancelGeminiKeyModal) {
      btnCancelGeminiKeyModal.textContent = (isFirstOpen && hasKey) ? 'Keep Current' : 'Close';
    }
    pendingFirstOpenAck = Boolean(isFirstOpen);
    if (geminiApiKeyModal) {
      geminiApiKeyModal.style.display = 'flex';
    }
  }

  async function openGeminiKeyModal({ isFirstOpen = false, prefetchedData = null } = {}) {
    try {
      const data = prefetchedData || await fetch(
        `/api/config/gemini-key?device_id=${encodeURIComponent(getOrCreateDeviceId())}`
      ).then((r) => r.json());
      populateGeminiKeyModal(data, isFirstOpen);
    } catch (err) {
      console.error('Failed to load Gemini API key status:', err);
      populateGeminiKeyModal({ configured: false, api_key: '' }, isFirstOpen);
    }
  }

  async function closeGeminiKeyModal() {
    if (geminiApiKeyModal) geminiApiKeyModal.style.display = 'none';
    if (pendingFirstOpenAck) {
      pendingFirstOpenAck = false;
      try {
        await fetch('/api/config/device-ack', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ device_id: getOrCreateDeviceId() }),
        });
      } catch (err) {
        console.error('Failed to acknowledge device:', err);
      }
    }
  }

  if (btnGeminiApiKey) {
    btnGeminiApiKey.addEventListener('click', () => openGeminiKeyModal({ isFirstOpen: false }));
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
          body: JSON.stringify({ api_key: key, device_id: getOrCreateDeviceId() }),
        });
        if (!res.ok) {
          const err = await res.json();
          throw new Error(err.detail || 'Failed to save API key');
        }
        pendingFirstOpenAck = false;
        if (currentGeminiKeyDisplay) {
          currentGeminiKeyDisplay.value = key;
          currentGeminiKeyDisplay.type = 'password';
        }
        if (btnToggleCurrentKeyVis) {
          btnToggleCurrentKeyVis.textContent = 'Show';
          btnToggleCurrentKeyVis.disabled = false;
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
          currentGeminiKeyDisplay.value = '';
          currentGeminiKeyDisplay.type = 'text';
        }
        if (btnToggleCurrentKeyVis) {
          btnToggleCurrentKeyVis.textContent = 'Show';
          btnToggleCurrentKeyVis.disabled = true;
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
      const res = await fetch(`/api/config/gemini-key?device_id=${encodeURIComponent(getOrCreateDeviceId())}`);
      if (!res.ok) return;
      const data = await res.json();
      if (data.needs_prompt) {
        await openGeminiKeyModal({ isFirstOpen: true, prefetchedData: data });
      }
    } catch (err) {
      console.error('Device Gemini key check failed:', err);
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
          <strong>Campaign ${cid}</strong>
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
        <div class="table-responsive">
          <table class="data-table">
            <thead>
              <tr>
                <th>Placement</th>
                <th>Size</th>
                <th>Series</th>
                <th>Load</th>
                <th>Safety</th>
                <th>Creatives</th>
                <th>Failure / Warning Details</th>
              </tr>
            </thead>
            <tbody id="live-table-body-${cid}"></tbody>
          </table>
        </div>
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

    liveCampaignStates[cid] = {
      campaign_id: cid,
      check_id: camp.check_id || 1,
      total: totalCount,
      completed: 0,
      passed: 0,
      warning: 0,
      failed: 0,
      fail_warning: 0,
      tbody: card.querySelector(`#live-table-body-${cid}`),
      countsEl: card.querySelector(`#live-campaign-counts-${cid}`),
      badgeEl: card.querySelector(`#live-campaign-badge-${cid}`),
      btnOpen: card.querySelector(`#btn-open-summary-${cid}`),
      btnDownload: card.querySelector(`#btn-download-json-${cid}`),
    };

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

  function startSSEStream(jobId) {
    if (eventSource) eventSource.close();
    eventSource = new EventSource(`/api/stream/${jobId}`);

    eventSource.addEventListener('start', (e) => {
      const data = JSON.parse(e.data);
      const totalCamps = data.total_campaigns || 1;
      liveRunTitle.textContent = `Live Audit Results (${totalCamps} Campaign${totalCamps > 1 ? 's' : ''})`;
      liveRunSubtitle.textContent = `Total Placements: ${data.total_placements}`;
      auditStats.total = data.total_placements;
      updateProgress();

      const camps = data.campaigns && data.campaigns.length > 0
        ? data.campaigns
        : [{
            campaign_id: data.campaign_id,
            target_model: data.target_model,
            campaign_type: data.campaign_type,
            check_id: data.check_id,
            total_placements: data.total_placements,
          }];
      for (const camp of camps) {
        createLiveCampaignCard(camp, { expanded: false });
      }
    });

    eventSource.addEventListener('campaign_start', (e) => {
      const data = JSON.parse(e.data);
      let state = liveCampaignStates[data.campaign_id];
      if (!state) {
        state = createLiveCampaignCard(data, { expanded: false });
      }
      state.check_id = data.check_id || state.check_id;
      if (state.badgeEl) {
        state.badgeEl.className = 'verdict-badge pending';
        state.badgeEl.textContent = 'RUNNING';
      }
      liveRunSubtitle.textContent = `Running Campaign ${data.campaign_id} (${data.target_model} | ${data.campaign_type} | Check #${data.check_id})`;
    });

    eventSource.addEventListener('placement_done', (e) => {
      const p = JSON.parse(e.data);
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
        renderPlacementRow(p, state.tbody);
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
      if (state.badgeEl) {
        state.badgeEl.className = `verdict-badge ${getVerdictBadgeClass(data.verdict)}`;
        state.badgeEl.textContent = getVerdictBadgeLabel(data.verdict);
      }
      if (state.btnOpen) {
        state.btnOpen.style.display = 'inline-flex';
        state.btnOpen.onclick = (ev) => {
          ev.stopPropagation();
          viewPastCheck(data.campaign_id, state.check_id);
        };
      }
      if (state.btnDownload) {
        state.btnDownload.style.display = 'inline-flex';
        state.btnDownload.onclick = (ev) => {
          ev.stopPropagation();
          downloadCampaignReportJson(data.campaign_id, state.check_id);
        };
      }
    });

    eventSource.addEventListener('complete', (e) => {
      const data = JSON.parse(e.data);
      eventSource.close();

      liveVerdictBadge.className = `verdict-badge ${getVerdictBadgeClass(data.verdict)}`;
      liveVerdictBadge.textContent = getVerdictBadgeLabel(data.verdict);

      btnStartAudit.disabled = false;
      btnStartAudit.textContent = 'Start Full Campaign Audit';

      loadCampaignsTree();
    });

    eventSource.addEventListener('error', (e) => {
      console.error('SSE Error:', e);
      eventSource.close();
      btnStartAudit.disabled = false;
      btnStartAudit.textContent = 'Start Full Campaign Audit';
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
    tr.id = `row-${p.placement_id}`;

    const isPass = p.verdict === 'PASS';
    const seriesText = p.series_canonical || (p.series_raw ? p.series_raw : 'No Series');

    // Load status
    const loadStatus = p.pre_check_passed
      ? (p.creatives && p.creatives.length > 0 ? '✅ 200' : '❌ Blank')
      : '⚠️ Skip';

    // Safety status
    let safetyStatus = '—';
    if (p.creatives && p.creatives.length > 0) {
      const allSafe = p.creatives.every((c) => c.adsafe_observed);
      safetyStatus = allSafe ? '✅ YES' : '❌ NO';
    }

    // Creatives summary (includes Landing Page URL & Extracted Text specifics)
    let creativesHtml = '—';
    if (p.creatives && p.creatives.length > 0) {
      const count = p.creatives.length;
      const details = p.creatives
        .map((c) => {
          const rotLabel = c.rotation_fraction ? `${c.rotation_percentage}% (${c.rotation_fraction})` : `${c.rotation_percentage}%`;
          let extra = `<strong>Creative ${c.creative_id}</strong> (${rotLabel})`;
          if (c.screenshot_url) {
            extra += `<br><a href="${c.screenshot_url}" target="_blank"><img src="${c.screenshot_url}" style="max-height:80px;max-width:120px;border-radius:4px;border:1px solid #cbd5e1;margin-top:4px;display:block;"></a>`;
          }
          if (c.landing_page_url) {
            extra += `<br><span style="color:var(--brand);font-size:0.72rem;word-break:break-all;"><strong>URL:</strong> ${c.landing_page_url}</span>`;
          }
          if (c.extracted_texts && c.extracted_texts.length > 0) {
            const txtPreview = c.extracted_texts.map(t => `"${t}"`).join(', ');
            extra += `<br><span style="color:#4a5568;font-size:0.72rem;"><strong>Text:</strong> ${txtPreview}</span>`;
          }
          return extra;
        })
        .join('<hr style="margin:6px 0;border:0;border-top:1px dashed #cbd5e1;">');
      creativesHtml = `<div><strong>${count} banner${count > 1 ? 's' : ''}</strong></div><div style="font-size:0.75rem;margin-top:4px;">${details}</div>`;
    }

    // Failure & Warning details
    const hasFailures = p.failures && p.failures.length > 0;
    const hasWarnings = p.warnings && p.warnings.length > 0;
    let failureHtml = '';
    if (!hasFailures && !hasWarnings && isPass) {
      failureHtml = '<span style="color:var(--success);">None (All checks passed)</span>';
    } else {
      if (hasFailures) {
        const items = p.failures.map((f) => `<li>${f}</li>`).join('');
        failureHtml += `<ul class="table-failure-list">${items}</ul>`;
      }
      if (hasWarnings) {
        const wItems = p.warnings.map((w) => `<li>${w}</li>`).join('');
        failureHtml += `<ul class="table-warning-list">${wItems}</ul>`;
      }
      if (!failureHtml) {
        failureHtml = '<span class="muted-text">—</span>';
      }
    }

    const folderPathHtml = p.folder_path
      ? `<div class="muted-text" style="font-size:0.7rem;font-family:monospace;margin-top:2px;color:#64748b;" title="Local disk directory">📁 ${p.folder_path}</div>`
      : '';

    tr.innerHTML = `
      <td class="table-placement-cell">
        <strong>${p.placement_id}</strong>
        <div class="muted-text" style="font-size:0.75rem;">${p.placement_name}</div>
        ${folderPathHtml}
      </td>
      <td>${p.declared_dimension}</td>
      <td>${seriesText}</td>
      <td>${loadStatus}</td>
      <td>${safetyStatus}</td>
      <td>${creativesHtml}</td>
      <td>${failureHtml}</td>
    `;
    targetTbody.appendChild(tr);
  }

  // ─────────────────────────────────────────────────────────────
  // 3. SINGLE TAG TESTER (IN-MEMORY)
  // ─────────────────────────────────────────────────────────────

  // Auto-detect dimension from tag input
  singleTagInput.addEventListener('input', () => {
    const val = singleTagInput.value;
    const w = val.match(/width:\s*(\d+)px/i);
    const h = val.match(/height:\s*(\d+)px/i);
    if (w && h) {
      tagDimInput.value = `${w[1]}x${h[1]}`;
    }
  });

  btnTestTag.addEventListener('click', async () => {
    const tagHtml = singleTagInput.value.trim();
    if (!tagHtml) {
      alert('Please paste a DCM JavaScript tag first.');
      return;
    }

    btnTestTag.disabled = true;
    btnTestTag.textContent = 'Testing...';

    // Show percentage progress indicator
    tagTestProgress.style.display = 'block';
    let currentPct = 10;
    tagTestPct.textContent = '10%';
    tagTestProgressFill.style.width = '10%';
    tagTestStatus.textContent = 'Validating tag syntax...';

    const progressTimer = setInterval(() => {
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
          tag_html: tagHtml,
          declared_dimension: tagDimInput.value.trim() || null,
          target_model: tagModelInput.value,
          campaign_type: tagTypeInput.value,
          ocr_backend: ocrBackendSelect.value,
        }),
      });

      clearInterval(progressTimer);
      tagTestPct.textContent = '100%';
      tagTestProgressFill.style.width = '100%';
      tagTestStatus.textContent = 'Test completed!';

      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || 'Test failed');
      }

      const p = await res.json();
      resetLiveResults();
      liveRunTitle.textContent = 'Single Tag Audit Result (In-Memory)';
      liveRunSubtitle.textContent = `Model: ${tagModelInput.value} | Type: ${tagTypeInput.value}`;
      liveVerdictBadge.className = `verdict-badge ${getVerdictBadgeClass(p.verdict)}`;
      liveVerdictBadge.textContent = getVerdictBadgeLabel(p.verdict);

      auditStats.total = 1;
      auditStats.completed = 1;
      if (p.verdict === 'PASS') auditStats.passed = 1;
      else if (p.verdict === 'WARNING') auditStats.warning = 1;
      else if (p.verdict === 'FAIL_WARNING') auditStats.fail_warning = 1;
      else auditStats.failed = 1;

      const singleState = createLiveCampaignCard({
        campaign_id: 99999999,
        target_model: tagModelInput.value,
        campaign_type: tagTypeInput.value,
        check_id: 1,
        total_placements: 1,
      }, { expanded: true });
      singleState.completed = 1;
      singleState.passed = p.verdict === 'PASS' ? 1 : 0;
      singleState.warning = p.verdict === 'WARNING' ? 1 : 0;
      singleState.failed = p.verdict === 'FAIL' ? 1 : 0;
      singleState.fail_warning = p.verdict === 'FAIL_WARNING' ? 1 : 0;
      updateCampaignCardStats(singleState);
      if (singleState.badgeEl) {
        singleState.badgeEl.className = `verdict-badge ${getVerdictBadgeClass(p.verdict)}`;
        singleState.badgeEl.textContent = getVerdictBadgeLabel(p.verdict);
      }

      renderPlacementRow(p, singleState.tbody);
      updateProgress();

      if (p.summary_markdown) {
        currentSummaryMd = p.summary_markdown;
        currentReportJson = p;
        if (modalSummaryContent) {
          modalSummaryContent.textContent = p.summary_markdown;
        }
        if (singleState.btnOpen) {
          singleState.btnOpen.style.display = 'inline-flex';
          singleState.btnOpen.onclick = (ev) => {
            ev.stopPropagation();
            modalSummaryTitle.textContent = 'Executive Quality Control Audit Report';
            modalSummaryContent.textContent = currentSummaryMd;
            modalSummary.style.display = 'flex';
          };
        }
        if (singleState.btnDownload) {
          singleState.btnDownload.style.display = 'inline-flex';
          singleState.btnDownload.onclick = (ev) => {
            ev.stopPropagation();
            const blob = new Blob([JSON.stringify(currentReportJson, null, 2)], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'report_single_tag.json';
            a.click();
            URL.revokeObjectURL(url);
          };
        }
      }

      liveSection.style.display = 'block';
      liveSection.scrollIntoView({ behavior: 'smooth' });

      const ocrFailure = detectOcrFailure(p);
      if (ocrFailure) {
        showOcrErrorModal(ocrFailure);
      }
    } catch (err) {
      clearInterval(progressTimer);
      tagTestStatus.textContent = `Failed: ${err.message}`;
      alert(`Tag test failed: ${err.message}`);
    } finally {
      btnTestTag.disabled = false;
      btnTestTag.textContent = 'Test Tag (In-Memory)';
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
        campaignsTree.innerHTML = '<div class="empty-state">No campaigns audited yet. Upload a media plan above to begin.</div>';
        return;
      }

      campaignsTree.innerHTML = '';
      for (const camp of campaigns) {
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

    const runsBadges = (camp.checks || [])
      .map(
        (ch) => {
          const cNum = ch.check_num || ch.check_id;
          let bg = 'var(--danger-bg)';
          let fg = 'var(--danger)';
          if (ch.check_result === 'PASS') {
            bg = 'var(--success-bg)';
            fg = 'var(--success)';
          } else if (ch.check_result === 'WARNING') {
            bg = 'var(--warning-bg)';
            fg = 'var(--warning)';
          }
          return `<span style="margin-left:6px;font-size:0.75rem;padding:2px 6px;border-radius:4px;background:${bg};color:${fg};cursor:pointer;" onclick="event.stopPropagation();viewPastCheck(${camp.campaign_id}, ${cNum})">Check #${cNum}: ${ch.check_result}</span>`;
        }
      )
      .join('');

    const icon = getVerdictIcon(camp.latest_result);
    const latestCheckNum = camp.checks && camp.checks[0] ? (camp.checks[0].check_num || camp.checks[0].check_id) : '';

    div.innerHTML = `
      <div class="tree-node-header" onclick="toggleCampaignDetails(${camp.campaign_id}, this)">
        <div>
          <span>▼</span> <strong>${camp.campaign_name} (${camp.campaign_id})</strong> ${icon}
          <span class="muted-text" style="margin-left:8px;">${camp.total_checks} Run(s)</span>
          ${runsBadges}
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <button class="btn btn-outline" style="font-size:0.75rem;padding:3px 8px;" onclick="event.stopPropagation();viewPastCheck(${camp.campaign_id}, ${latestCheckNum})">View Latest Report</button>
          <button class="btn btn-delete" style="font-size:0.75rem;padding:3px 8px;" onclick="event.stopPropagation();deleteCampaign(${camp.campaign_id}, '${(camp.campaign_name || '').replace(/'/g, "\\'")}')">🗑️ Delete</button>
        </div>
      </div>
      <div class="tree-node-body" id="camp-body-${camp.campaign_id}" style="display:none;">
        <div class="muted-text">Loading placement hierarchy...</div>
      </div>
    `;
    return div;
  }

  window.toggleCampaignDetails = async function (campaignId, headerElem) {
    const bodyElem = document.getElementById(`camp-body-${campaignId}`);
    if (!bodyElem) return;

    if (bodyElem.style.display === 'block') {
      bodyElem.style.display = 'none';
      headerElem.querySelector('span').textContent = '►';
    } else {
      bodyElem.style.display = 'block';
      headerElem.querySelector('span').textContent = '▼';

      // Load hierarchy
      try {
        const res = await fetch(`/api/campaigns/${campaignId}`);
        const data = await res.json();
        renderCampaignHierarchy(data, bodyElem);
      } catch (err) {
        bodyElem.innerHTML = `<div class="muted-text">Failed to load details: ${err.message}</div>`;
      }
    }
  };

  function renderCampaignHierarchy(campData, container) {
    const seriesMap = campData.series || {};
    const placements = campData.placements || [];

    let html = '';
    const seriesKeys = Object.keys(seriesMap);

    if (seriesKeys.length === 0) {
      container.innerHTML = '<div class="muted-text">No placements recorded in campaign.json</div>';
      return;
    }

    seriesKeys.forEach((sName) => {
      const pIds = seriesMap[sName];
      const seriesPlacements = placements.filter((p) => pIds.includes(p.placement_id));
      const allPassed = seriesPlacements.every((p) => p.verdict === 'PASS');
      const hasFail = seriesPlacements.some((p) => p.verdict === 'FAIL' || p.verdict === 'FAIL_WARNING');
      const seriesIcon = allPassed ? '✅' : (hasFail ? '❌' : '⚠️');

      html += `
        <div class="series-group">
          <div class="series-group-title">
            <strong>${sName}</strong> (${seriesPlacements.length} Placements) ${seriesIcon}
          </div>
          <div class="series-placements">
      `;

      seriesPlacements.forEach((p) => {
        const pIcon = getVerdictIcon(p.verdict);
        let creativesInfo = '';
        if (p.creatives && p.creatives.length > 0) {
          creativesInfo = `<div style="display:flex;gap:8px;margin-top:6px;flex-wrap:wrap;">`;
          p.creatives.forEach((c) => {
            const cIcon = c.adsafe_observed ? '✅ Passed' : '❌ Failed';
            const rotLabel = c.rotation_fraction ? `${c.rotation_percentage}% (${c.rotation_fraction})` : `${c.rotation_percentage}%`;
            let shotUrl = c.screenshot_url || '';
            if (!shotUrl && c.screenshot_path) {
              const idx = c.screenshot_path.indexOf('/output/');
              if (idx !== -1) shotUrl = c.screenshot_path.slice(idx);
            }
            const imgHtml = shotUrl
              ? `<br><a href="${shotUrl}" target="_blank"><img src="${shotUrl}" style="max-height:80px;max-width:120px;border-radius:4px;border:1px solid #cbd5e1;margin-top:4px;display:block;"></a>`
              : '';
            creativesInfo += `
              <span style="font-size:0.75rem;padding:2px 8px;border-radius:4px;background:var(--bg-primary);border:1px solid var(--border-color);">
                <strong>Creative ${c.creative_id}</strong> (${rotLabel}) — ${cIcon}${imgHtml}
              </span>
            `;
          });
          creativesInfo += `</div>`;
        }

        const pFolderHtml = p.folder_path
          ? `<div class="muted-text" style="font-size:0.7rem;font-family:monospace;margin-top:2px;color:#64748b;" title="Local disk directory">📁 ${p.folder_path}</div>`
          : '';

        html += `
          <div class="placement-item">
            <div class="placement-item-header">
              <span><strong>Placement ${p.placement_id}</strong> (${p.declared_dimension}) ${pIcon}</span>
              <span class="muted-text">${p.failures && p.failures.length > 0 ? p.failures[0] : 'All checks passed'}</span>
            </div>
            ${pFolderHtml}
            ${creativesInfo}
          </div>
        `;
      });

      html += `
          </div>
        </div>
      `;
    });

    container.innerHTML = html;
  }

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
      currentReportJson = data.report;

      modalSummaryTitle.textContent = `Report: Campaign ${campaignId} — Check #${checkId}`;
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

  btnCopySummary.addEventListener('click', () => {
    navigator.clipboard.writeText(currentSummaryMd);
    btnCopySummary.textContent = 'Copied!';
    setTimeout(() => (btnCopySummary.textContent = 'Copy Markdown'), 2000);
  });

  // Initial load
  loadCampaignsTree();
  checkDeviceGeminiKeyOnOpen();
});
