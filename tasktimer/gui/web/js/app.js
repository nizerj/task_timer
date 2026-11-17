// Startup: initial state fetch and the polling timer. Loaded last.

let tickTimer = null;

function initApp() {
  callApi('get_state')
    .then(res => {
      applyState(res);
      fillPayInputs('newPay', res.pay_defaults);
    })
    .catch(err => console.warn(err));
  if (!tickTimer) {
    tickTimer = setInterval(pollTick, 250);
  }
}

if (window.pywebview && window.pywebview.api) {
  initApp();
} else {
  window.addEventListener('pywebviewready', initApp);
}
