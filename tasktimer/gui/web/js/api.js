// Bridge to Python: calls TaskTimerAPI methods exposed by pywebview
// (window.pywebview.api) and pulls fresh state from the backend.

function callApi(method, ...args) {
  if (window.pywebview && window.pywebview.api && window.pywebview.api[method]) {
    return Promise.resolve(window.pywebview.api[method](...args)).then(res => {
      setConnected(true);
      return res;
    }, err => {
      // fetch() fails with a TypeError when the app (browser mode server) is gone
      if (err instanceof TypeError) setConnected(false);
      throw err;
    });
  }
  return Promise.reject("Pywebview API unavailable");
}

function setConnected(connected) {
  document.body.classList.toggle('is-disconnected', !connected);
}

function refreshState() {
  callApi('get_state')
    .then(res => applyState(res))
    .catch(err => console.warn(err));
}

let idleTicks = 0;

function pollTick() {
  // Every tick while a timer runs; otherwise every 5 s (notices when the app stopped).
  idleTicks += 1;
  if (state.is_running || idleTicks >= 20) {
    idleTicks = 0;
    callApi('get_state')
      .then(res => applyState(res))
      .catch(() => {});
  }
}
