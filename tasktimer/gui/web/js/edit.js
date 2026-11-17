// Task editing: the right-click menu on task cards / table rows, and the
// "Edit Task" dialog (name, code, pay rate). Works for active and ended tasks.

let menuTaskId = null;
let editTaskId = null;

function openTaskMenu(event, taskId) {
  event.preventDefault();
  event.stopPropagation();
  menuTaskId = taskId;
  const menu = document.getElementById('taskMenu');
  menu.style.display = 'block';
  // keep the menu inside the window
  const x = Math.min(event.clientX, window.innerWidth - menu.offsetWidth - 4);
  const y = Math.min(event.clientY, window.innerHeight - menu.offsetHeight - 4);
  menu.style.left = `${Math.max(0, x)}px`;
  menu.style.top = `${Math.max(0, y)}px`;
}

function closeTaskMenu() {
  document.getElementById('taskMenu').style.display = 'none';
}

function editFromMenu(field) {
  closeTaskMenu();
  if (menuTaskId) openEditModal(menuTaskId, field);
}

function openEditModal(taskId, focusField) {
  const task = findTask(taskId);
  if (!task) return;
  editTaskId = taskId;
  document.getElementById('editTaskName').value = task.name || '';
  document.getElementById('editTaskCode').value = task.code || '';
  fillPayInputs('editPay', task.pay);
  document.getElementById('editTaskError').textContent = '';
  document.getElementById('editModal').style.display = 'flex';
  const focusIds = { code: 'editTaskCode', pay: 'editPayFlat' };
  const input = document.getElementById(focusIds[focusField] || 'editTaskName');
  input.focus();
  input.select();
}

function closeEditModal() {
  document.getElementById('editModal').style.display = 'none';
  editTaskId = null;
}

function saveTaskEdit(event) {
  event.preventDefault();
  if (!editTaskId) return;
  const name = document.getElementById('editTaskName').value.trim();
  const code = document.getElementById('editTaskCode').value.trim();
  callApi('update_task', editTaskId, name, code, readPayInputs('editPay')).then(res => {
    if (!res.success) {
      document.getElementById('editTaskError').textContent = res.error || 'Could not save the changes.';
      return;
    }
    closeEditModal();
    if (res.state) applyState(res.state);
    const newPay = document.getElementById('newPayFlat');
    if (document.activeElement !== newPay) fillPayInputs('newPay', state.pay_defaults);
    if (currentPage === 'graphs') loadGraphs();
  });
}

// Close the menu on any outside click / scroll, and menus or dialogs on Escape.
document.addEventListener('click', event => {
  if (!document.getElementById('taskMenu').contains(event.target)) closeTaskMenu();
});
document.addEventListener('contextmenu', event => {
  if (!event.defaultPrevented) closeTaskMenu();
});
window.addEventListener('blur', closeTaskMenu);
window.addEventListener('scroll', closeTaskMenu, true);
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  closeTaskMenu();
  closeEditModal();
});
