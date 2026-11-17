// User actions: event handlers wired from index.html (onclick/onsubmit).
// Each calls the Python API and applies the returned state.

function handleAddTask(e) {
  e.preventDefault();
  const input = document.getElementById('newTaskInput');
  const codeInput = document.getElementById('newTaskCode');
  const error = document.getElementById('addTaskError');
  const name = input.value.trim();
  if (!name) return;

  callApi('add_task', name, codeInput.value.trim(), readPayInputs('newPay')).then(res => {
    if (!res.success) {
      error.textContent = res.error || 'Could not add the task.';
      return;
    }
    error.textContent = '';
    input.value = '';
    codeInput.value = '';
    if (res.state) applyState(res.state);
    fillPayInputs('newPay', state.pay_defaults);  // the setting just used is the new default
  });
}

// Pay inputs: ids <prefix>Flat, <prefix>Hourly, <prefix>Limit
function readPayInputs(prefix) {
  return {
    flat: document.getElementById(prefix + 'Flat').value.trim(),
    hourly: document.getElementById(prefix + 'Hourly').value.trim(),
    limit: document.getElementById(prefix + 'Limit').value.trim()
  };
}

function formatAmount(value) {
  if (value === null || value === undefined || value === '') return '';
  const n = Number(value);
  return Number.isInteger(n) ? String(n) : n.toFixed(2);
}

function fillPayInputs(prefix, pay) {
  pay = pay || {};
  document.getElementById(prefix + 'Flat').value = pay.flat ? formatAmount(pay.flat) : '';
  document.getElementById(prefix + 'Hourly').value = pay.hourly ? formatAmount(pay.hourly) : '';
  document.getElementById(prefix + 'Limit').value = pay.limit ? formatAmount(pay.limit) : '';
}

function handleSelectTask(taskId) {
  callApi('switch_task', taskId).then(res => {
    if (res.state) applyState(res.state);
  });
}

function handleToggleRun() {
  if (state.is_running) {
    callApi('pause_task').then(res => {
      if (res.state) applyState(res.state);
    });
  } else {
    callApi('start_task').then(res => {
      if (res.state) applyState(res.state);
    });
  }
}

function handleRecord() {
  callApi('record_task').then(res => {
    if (res.state) applyState(res.state);
  });
}

function promptDoneConfirmation() {
  if (!state.active_task) return;
  const name = state.active_task.name;
  document.getElementById('modalConfirmText').textContent =
    `Are you sure you want to end "${name}"? It will record pending time, mark it as ENDED, and move it to the ended section below.`;
  document.getElementById('doneModal').style.display = 'flex';
}

function closeDoneModal() {
  document.getElementById('doneModal').style.display = 'none';
}

function confirmDone() {
  closeDoneModal();
  callApi('mark_done').then(res => {
    if (res.state) applyState(res.state);
  });
}

function toggleDoNotDisturb() {
  callApi('set_do_not_disturb', !state.do_not_disturb).then(res => {
    if (res.state) applyState(res.state);
  });
}
