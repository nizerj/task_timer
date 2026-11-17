// Rendering: turns `state` into DOM for the task cards, the stopwatch
// workspace, the spreadsheet preview table and the header toggle.

function renderTasksRow() {
  const row = document.getElementById('tasksRow');
  if (!state.active_tasks || state.active_tasks.length === 0) {
    row.innerHTML = '<div class="empty-placeholder">No active tasks yet. Add a task above to begin tracking.</div>';
    return;
  }

  row.innerHTML = state.active_tasks.map(t => {
    const isActive = t.id === state.active_task_id;
    let badgeClass = 'badge-idle';
    let badgeLabel = 'IDLE';

    if (isActive) {
      if (state.is_running) {
        badgeClass = 'badge-running';
        badgeLabel = 'RUNNING';
      } else if (state.is_paused) {
        badgeClass = 'badge-paused';
        badgeLabel = 'PAUSED';
      }
    }

    return `
      <div class="task-card ${isActive ? 'active' : ''}" onclick="handleSelectTask('${t.id}')"
           oncontextmenu="openTaskMenu(event, '${t.id}')">
        <div class="task-card-header">
          <span class="task-card-title" title="${escapeHtml(t.name)}">${escapeHtml(t.name)}</span>
          <span class="task-badge ${badgeClass}">${badgeLabel}</span>
        </div>
        <div class="task-card-code"><span class="code-chip">${escapeHtml(t.code)}</span></div>
        <div class="task-card-time">${t.total_formatted}</div>
      </div>
    `;
  }).join('');
}

function renderWorkspace() {
  const ws = document.getElementById('workspaceCard');
  if (!state.active_task_id || !state.active_task) {
    ws.style.display = 'none';
    return;
  }

  ws.style.display = 'block';
  document.getElementById('activeTaskName').textContent = state.active_task.name;
  document.getElementById('activeTaskCode').textContent = state.active_task.code || '';
  document.getElementById('activeTaskTotal').textContent = `Total time: ${state.active_task.total_formatted}`;
  document.getElementById('stopwatchDisplay').textContent = state.session_formatted || "00:00:00";

  const toggleBtn = document.getElementById('toggleRunBtn');
  if (state.is_running) {
    toggleBtn.textContent = 'Pause';
    toggleBtn.className = 'btn btn-amber';
  } else if (state.is_paused) {
    toggleBtn.textContent = 'Resume';
    toggleBtn.className = 'btn btn-success';
  } else {
    toggleBtn.textContent = 'Start';
    toggleBtn.className = 'btn btn-success';
  }
}

function renderSheetPreview() {
  const tbody = document.getElementById('sheetPreviewTbody');
  const hasActive = state.active_tasks && state.active_tasks.length > 0;
  const hasEnded = state.ended_tasks && state.ended_tasks.length > 0;

  if (!hasActive && !hasEnded) {
    tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; color: var(--text-muted); padding: 16px;">No tasks available.</td></tr>';
    return;
  }

  let rowsHtml = '';

  if (hasActive) {
    rowsHtml += state.active_tasks.map(t => {
      const sessionsPills = (t.sessions || []).map(s => `<span class="session-pill">${s}</span>`).join(' ') || '<span style="color:var(--text-muted)">-</span>';
      return `
        <tr data-task-id="${t.id}" oncontextmenu="openTaskMenu(event, '${t.id}')">
          <td><strong>${escapeHtml(t.name)}</strong></td>
          <td class="code-cell">${escapeHtml(t.code) || '-'}</td>
          <td>${t.date_started || '-'}</td>
          <td>${t.date_ended || '-'}</td>
          <td><strong>${t.total_formatted}</strong></td>
          <td><span class="status-tag tag-active">ACTIVE</span></td>
          <td><div class="sessions-cell">${sessionsPills}</div></td>
        </tr>
      `;
    }).join('');
  }

  if (hasActive && hasEnded) {
    rowsHtml += `
      <tr class="separator-row">
        <td colspan="7">&mdash; Skipped Line (Ended Tasks Listed Below in Ended Date Order) &mdash;</td>
      </tr>
    `;
  }

  if (hasEnded) {
    rowsHtml += state.ended_tasks.map(t => {
      const sessionsPills = (t.sessions || []).map(s => `<span class="session-pill">${s}</span>`).join(' ') || '<span style="color:var(--text-muted)">-</span>';
      return `
        <tr data-task-id="${t.id}" oncontextmenu="openTaskMenu(event, '${t.id}')">
          <td style="color: #94a3b8;">${escapeHtml(t.name)}</td>
          <td class="code-cell">${escapeHtml(t.code) || '-'}</td>
          <td>${t.date_started || '-'}</td>
          <td>${t.date_ended || '-'}</td>
          <td>${t.total_formatted}</td>
          <td><span class="status-tag tag-ended">ENDED</span></td>
          <td><div class="sessions-cell">${sessionsPills}</div></td>
        </tr>
      `;
    }).join('');
  }

  tbody.innerHTML = rowsHtml;
}

function renderHeader() {
  const toggle = document.getElementById('dndToggle');
  const dnd = !!state.do_not_disturb;
  toggle.classList.toggle('on', dnd);
  toggle.setAttribute('aria-pressed', dnd ? 'true' : 'false');
  document.getElementById('dndLabel').textContent = dnd ? 'Do not disturb' : 'Notifications on';
}

function findTask(taskId) {
  return (state.active_tasks || []).concat(state.ended_tasks || []).find(t => t.id === taskId) || null;
}

function escapeHtml(str) {
  if (!str) return '';
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
