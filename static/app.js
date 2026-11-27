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
  const liveTableBody = document.getElementById('live-table-body');
  const reportActions = document.getElementById('report-action-buttons');
  const btnOpenSummary = document.getElementById('btn-open-summary');
  const btnDownloadJson = document.getElementById('btn-download-json');

  // Campaigns Tree Elements
  const campaignsTree = document.getElementById('campaigns-tree');
  const btnRefreshCampaigns = document.getElementById('btn-refresh-campaigns');

  // Chat Drawer Elements
  const btnToggleChat = document.getElementById('btn-toggle-chat');
  const btnCloseChat = document.getElementById('btn-close-chat');
  const chatDrawer = document.getElementById('chat-drawer');
  const chatForm = document.getElementById('chat-form');
  const chatInput = document.getElementById('chat-input');
  const chatMessages = document.getElementById('chat-messages');
  const chatCampaignSelect = document.getElementById('chat-campaign-select');

  // Modals
  const modalSummary = document.getElementById('modal-summary');
  const modalSummaryContent = document.getElementById('modal-summary-content');
  const modalSummaryTitle = document.getElementById('modal-summary-title');
  const btnCloseModal = document.getElementById('btn-close-modal');
  const btnDismissModal = document.getElementById('btn-dismiss-modal');
  const btnCopySummary = document.getElementById('btn-copy-summary');
  const geminiPromptModal = document.getElementById('gemini-prompt-modal');
  const geminiPromptClose = document.getElementById('gemini-prompt-close');

  // State
  let stagedPath = null;
  let concurrency = 8;
  let currentSummaryMd = '';
  let currentReportJson = null;
  let eventSource = null;
  let auditStats = { total: 0, completed: 0, passed: 0, failed: 0 };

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

  function resetLiveResults() {
    liveTableBody.innerHTML = '';
    progressBarFill.style.width = '0%';
    liveVerdictBadge.className = 'verdict-badge pending';
    liveVerdictBadge.textContent = 'RUNNING';
    reportActions.style.display = 'none';
    auditStats = { total: 0, completed: 0, passed: 0, failed: 0 };
  }

  function startSSEStream(jobId) {
    if (eventSource) eventSource.close();
    eventSource = new EventSource(`/api/stream/${jobId}`);

    eventSource.addEventListener('start', (e) => {
      const data = JSON.parse(e.data);
      liveRunTitle.textContent = `Live Audit Results (Campaign ${data.campaign_id} — ${data.campaign_name})`;
      liveRunSubtitle.textContent = `Model: ${data.target_model} | Type: ${data.campaign_type} | Check #${data.check_id}`;
      auditStats.total = data.total_placements;
      updateProgress();
    });

    eventSource.addEventListener('placement_done', (e) => {
      const p = JSON.parse(e.data);
      auditStats.completed += 1;
      if (p.verdict === 'PASS') auditStats.passed += 1;
      else auditStats.failed += 1;

      renderPlacementRow(p);
      updateProgress();
    });

    eventSource.addEventListener('complete', (e) => {
      const data = JSON.parse(e.data);
      eventSource.close();

      liveVerdictBadge.className = `verdict-badge ${data.verdict.toLowerCase()}`;
      liveVerdictBadge.textContent = data.verdict === 'PASS' ? '✅ PASS' : '❌ FAIL';

      btnStartAudit.disabled = false;
      btnStartAudit.textContent = 'Start Full Campaign Audit';
      reportActions.style.display = 'flex';

      // Load report data
      loadReportData(data.campaign_id, data.check_id);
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
    progressCounts.textContent = `✅ ${auditStats.passed} Passed | ❌ ${auditStats.failed} Failed`;
  }

  function renderPlacementRow(p) {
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

    // Failure details
    let failureHtml = '<span style="color:var(--success);">None (All checks passed)</span>';
    if (!isPass && p.failures && p.failures.length > 0) {
      const items = p.failures.map((f) => `<li>${f}</li>`).join('');
      failureHtml = `<ul class="table-failure-list">${items}</ul>`;
    }

    tr.innerHTML = `
      <td class="table-placement-cell">
        <strong>${p.placement_id}</strong>
        <div class="muted-text" style="font-size:0.75rem;">${p.placement_name}</div>
      </td>
      <td>${p.declared_dimension}</td>
      <td>${seriesText}</td>
      <td>${loadStatus}</td>
      <td>${safetyStatus}</td>
      <td>${creativesHtml}</td>
      <td>${failureHtml}</td>
    `;
    liveTableBody.appendChild(tr);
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
      liveVerdictBadge.className = `verdict-badge ${p.verdict.toLowerCase()}`;
      liveVerdictBadge.textContent = p.verdict === 'PASS' ? '✅ PASS' : '❌ FAIL';

      auditStats.total = 1;
      auditStats.completed = 1;
      if (p.verdict === 'PASS') auditStats.passed = 1;
      else auditStats.failed = 1;

      renderPlacementRow(p);
      updateProgress();

      if (p.summary_markdown) {
        currentSummaryMd = p.summary_markdown;
        currentReportJson = p;
        if (modalSummaryContent) {
          modalSummaryContent.textContent = p.summary_markdown;
        }
        reportActions.style.display = 'flex';
      }

      liveSection.style.display = 'block';
      liveSection.scrollIntoView({ behavior: 'smooth' });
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

      // Populate Chat Context selector
      chatCampaignSelect.innerHTML = '<option value="">(All Campaigns)</option>';
      campaigns.forEach((c) => {
        const opt = document.createElement('option');
        opt.value = c.campaign_id;
        opt.textContent = `${c.campaign_name} (${c.campaign_id})`;
        chatCampaignSelect.appendChild(opt);
      });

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
        (ch) =>
          `<span style="margin-left:6px;font-size:0.75rem;padding:2px 6px;border-radius:4px;background:${
            ch.check_result === 'PASS' ? 'var(--success-bg)' : 'var(--danger-bg)'
          };color:${ch.check_result === 'PASS' ? 'var(--success)' : 'var(--danger)'};cursor:pointer;" onclick="event.stopPropagation();viewPastCheck(${camp.campaign_id}, ${ch.check_id})">Check #${ch.check_id}: ${ch.check_result}</span>`
      )
      .join('');

    const icon = camp.latest_result === 'PASS' ? '✅' : '❌';

    div.innerHTML = `
      <div class="tree-node-header" onclick="toggleCampaignDetails(${camp.campaign_id}, this)">
        <div>
          <span>▼</span> <strong>${camp.campaign_name} (${camp.campaign_id})</strong> ${icon}
          <span class="muted-text" style="margin-left:8px;">${camp.total_checks} Run(s)</span>
          ${runsBadges}
        </div>
        <div style="display:flex;align-items:center;gap:8px;">
          <button class="btn btn-outline" style="font-size:0.75rem;padding:3px 8px;" onclick="event.stopPropagation();viewPastCheck(${camp.campaign_id}, ${(camp.checks[0] || {}).check_id})">View Latest Report</button>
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
      const seriesIcon = allPassed ? '✅' : '❌';

      html += `
        <div class="series-group">
          <div class="series-group-title">
            <strong>${sName}</strong> (${seriesPlacements.length} Placements) ${seriesIcon}
          </div>
          <div class="series-placements">
      `;

      seriesPlacements.forEach((p) => {
        const pIcon = p.verdict === 'PASS' ? '✅' : '❌';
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

        html += `
          <div class="placement-item">
            <div class="placement-item-header">
              <span><strong>Placement ${p.placement_id}</strong> (${p.declared_dimension}) ${pIcon}</span>
              <span class="muted-text">${p.failures && p.failures.length > 0 ? p.failures[0] : 'All checks passed'}</span>
            </div>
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

  btnOpenSummary.addEventListener('click', () => {
    if (!currentSummaryMd) return;
    modalSummaryTitle.textContent = 'Executive Quality Control Audit Report (summary.md)';
    modalSummaryContent.textContent = currentSummaryMd;
    modalSummary.style.display = 'flex';
  });

  btnDownloadJson.addEventListener('click', () => {
    if (!currentReportJson) return;
    const blob = new Blob([JSON.stringify(currentReportJson, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `report_campaign_${currentReportJson.campaign_id}_check_${currentReportJson.check_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  });

  btnCloseModal.addEventListener('click', () => (modalSummary.style.display = 'none'));
  btnDismissModal.addEventListener('click', () => (modalSummary.style.display = 'none'));
  if (geminiPromptClose && geminiPromptModal) {
    geminiPromptClose.addEventListener('click', () => (geminiPromptModal.style.display = 'none'));
  }

  btnCopySummary.addEventListener('click', () => {
    navigator.clipboard.writeText(currentSummaryMd);
    btnCopySummary.textContent = 'Copied!';
    setTimeout(() => (btnCopySummary.textContent = 'Copy Markdown'), 2000);
  });

  // ─────────────────────────────────────────────────────────────
  // 5. OPTIONAL COLLAPSIBLE AI CHAT DRAWER
  // ─────────────────────────────────────────────────────────────

  btnToggleChat.addEventListener('click', () => chatDrawer.classList.toggle('open'));
  btnCloseChat.addEventListener('click', () => chatDrawer.classList.remove('open'));

  chatForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const message = chatInput.value.trim();
    if (!message) return;

    // Append user message
    const userBubble = document.createElement('div');
    userBubble.className = 'chat-bubble user';
    userBubble.textContent = message;
    chatMessages.appendChild(userBubble);
    chatInput.value = '';
    chatMessages.scrollTop = chatMessages.scrollHeight;

    // Loading bubble
    const aiBubble = document.createElement('div');
    aiBubble.className = 'chat-bubble ai';
    aiBubble.textContent = 'Thinking...';
    chatMessages.appendChild(aiBubble);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    try {
      const selectedCampaign = chatCampaignSelect.value ? parseInt(chatCampaignSelect.value) : null;
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: message,
          campaign_id: selectedCampaign,
        }),
      });
      const data = await res.json();
      // If Gemini not configured, show prompt modal
      if (data.configured === false) {
        if (geminiPromptModal) geminiPromptModal.style.display = 'flex';
        // Show the brief reply still
        aiBubble.innerHTML = data.reply.replace(/\n/g, '<br>');
      } else {
        aiBubble.innerHTML = data.reply.replace(/\n/g, '<br>');
      }
    } catch (err) {
      aiBubble.textContent = `Error: ${err.message}`;
    }
    chatMessages.scrollTop = chatMessages.scrollHeight;
  });

  // Initial load
  loadCampaignsTree();
});
