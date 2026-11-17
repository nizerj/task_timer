// UI state: the latest snapshot received from Python (TaskTimerEngine.get_state)
// and applyState(), which stores it and re-renders everything.

let state = {
  active_tasks: [],
  ended_tasks: [],
  active_task_id: null,
  active_task: null,
  is_running: false,
  is_paused: false,
  session_seconds: 0,
  session_formatted: "00:00:00",
  do_not_disturb: false
};

function applyState(newState) {
  if (!newState) return;
  state = newState;
  renderTasksRow();
  renderWorkspace();
  renderSheetPreview();
  renderHeader();
}
