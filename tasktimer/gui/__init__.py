"""User interface.

- ``launcher``     - picks window or browser mode (``launch``)
- ``window``       - native pywebview window
- ``window_child`` - the window as a child process (Linux auto mode)
- ``browser``      - fallback: local HTTP server + system web browser
- ``backend``      - window settings (sandbox/GPU), failure analysis, test window
- ``probe``        - hidden test window, run as a subprocess by ``backend``
- ``diagnose``     - the ``--diagnose`` report
- ``api``      - ``TaskTimerAPI``, the methods JavaScript can call (both modes)
- ``assets``   - builds the HTML page from the files in ``web/``
- ``web/``     - the UI itself: ``index.html``, ``styles.css``, ``js/*.js``
"""

from .api import TaskTimerAPI
from .assets import build_html
from .launcher import UI_MODES, launch
from .window import run_gui

__all__ = ["TaskTimerAPI", "UI_MODES", "build_html", "launch", "run_gui"]
