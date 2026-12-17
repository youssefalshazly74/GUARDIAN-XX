"""Cross-thread delivery to the Tk thread, and the single-slot worker.

`.claude/phase3/UX_INTERACTION_MODEL.md` §4: all Tk widgets live on the main thread. The worker,
the pystray thread and the activation listener never touch Tk; they post callables to a UiQueue,
and the shell drains it on the Tk thread. Session actions from the window, enrollment, re-agreement,
Windows writes and milestone writes run on ONE worker (single-slot): a second job while one is
running is refused rather than queued, so a double click can never run an action twice.
"""

import queue
import threading


class UiQueue:
    # Takes an optional report(exc) used when a posted callable raises; the remaining callables
    # still run. The shell passes its report_callback_exception path here.
    def __init__(self, report=None):
        self._q = queue.SimpleQueue()
        self._report = report

    # Queues fn(*args) to run on the draining thread. Safe from any thread; never blocks.
    def post(self, fn, *args):
        self._q.put((fn, args))

    # Runs everything queued so far, in order. Called only on the Tk thread.
    # Takes nothing; returns the number of callables run.
    def drain(self):
        ran = 0
        while True:
            try:
                fn, args = self._q.get_nowait()
            except queue.Empty:
                return ran
            ran += 1
            try:
                fn(*args)
            except Exception as exc:  # noqa: BLE001 - reported, then the rest still run
                if self._report is None:
                    raise
                self._report(exc)


class Worker:
    def __init__(self, ui_queue, name="guardianx-worker"):
        self._ui = ui_queue
        self._name = name
        self._lock = threading.Lock()
        self._busy = False

    @property
    def busy(self):
        with self._lock:
            return self._busy

    # Runs job() on a worker thread, then posts on_done(result, error) to the UI queue: exactly one
    # of result / error is meaningful. Takes the job and the callback; returns True when accepted,
    # False when a job is already running (single slot — the caller shows its busy state instead).
    def submit(self, job, on_done):
        with self._lock:
            if self._busy:
                return False
            self._busy = True

        def run():
            result, error = None, None
            try:
                result = job()
            except BaseException as exc:  # noqa: BLE001 - delivered to the UI, never lost
                error = exc
            finally:
                with self._lock:
                    self._busy = False
            self._ui.post(on_done, result, error)

        threading.Thread(target=run, name=self._name, daemon=True).start()
        return True
