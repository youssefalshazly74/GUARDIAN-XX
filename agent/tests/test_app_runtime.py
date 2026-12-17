"""Stage 4.1: the cross-thread UI queue, the single-slot worker and second-launch activation.

Requirements (`.claude/phase3/UX_INTERACTION_MODEL.md` §4, §6):
- All Tk work happens on the main thread. Other threads (worker, pystray, activation listener) only
  POST callables; the Tk thread drains them.
- Session actions from Home, enrollment and Windows writes run on ONE worker (single-slot): while a
  job runs, another is refused, and its result is delivered back through the queue.
- A second launch signals the running agent through a named event next to the agent mutex, then
  exits. The running agent's listener turns the signal into an activation on the Tk thread.
  Test-only event names are used; the real agent's names are never touched.
"""

import threading
import time
import uuid

import pytest

from agent.src.app import activation
from agent.src.app.runtime import UiQueue, Worker


def _drain_until(q, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        q.drain()
        if predicate():
            return True
        time.sleep(0.01)
    return False


# ----------------------------------------------------------------------------- UiQueue

def test_callables_posted_from_another_thread_run_on_the_draining_thread():
    q = UiQueue()
    ran_on = []
    t = threading.Thread(target=lambda: q.post(lambda: ran_on.append(threading.get_ident())))
    t.start()
    t.join()
    assert ran_on == []            # nothing runs until the owner drains
    q.drain()
    assert ran_on == [threading.get_ident()]


def test_posted_callables_run_in_order_with_their_arguments():
    q = UiQueue()
    seen = []
    for i in range(5):
        q.post(seen.append, i)
    q.drain()
    assert seen == [0, 1, 2, 3, 4]


def test_a_failing_callable_is_reported_and_does_not_stop_the_rest():
    errors = []
    q = UiQueue(report=lambda exc: errors.append(type(exc).__name__))
    seen = []
    q.post(lambda: 1 / 0)
    q.post(seen.append, "after")
    q.drain()
    assert errors == ["ZeroDivisionError"]
    assert seen == ["after"]


# ----------------------------------------------------------------------------- Worker

def test_the_worker_runs_off_the_ui_thread_and_delivers_through_the_queue():
    q = UiQueue()
    w = Worker(q)
    ui_thread = threading.get_ident()
    job_thread, delivered = [], []

    def job():
        job_thread.append(threading.get_ident())
        return 42

    assert w.submit(job, lambda result, error: delivered.append((result, error, threading.get_ident())))
    assert _drain_until(q, lambda: delivered)
    assert job_thread[0] != ui_thread
    assert delivered == [(42, None, ui_thread)]


def test_the_worker_is_single_slot_and_refuses_a_second_job_while_busy():
    q = UiQueue()
    w = Worker(q)
    release = threading.Event()
    done = []
    assert w.submit(lambda: release.wait(5), lambda r, e: done.append("first"))
    assert w.busy
    assert w.submit(lambda: None, lambda r, e: done.append("second")) is False
    release.set()
    assert _drain_until(q, lambda: done == ["first"])
    assert not w.busy
    assert w.submit(lambda: None, lambda r, e: done.append("third"))
    assert _drain_until(q, lambda: done == ["first", "third"])


def test_a_job_that_raises_delivers_the_error_not_a_result():
    q = UiQueue()
    w = Worker(q)
    delivered = []
    w.submit(lambda: (_ for _ in ()).throw(RuntimeError("boom")), lambda r, e: delivered.append((r, type(e).__name__)))
    assert _drain_until(q, lambda: delivered)
    assert delivered == [(None, "RuntimeError")]
    assert not w.busy


# ----------------------------------------------------------------------------- activation

@pytest.fixture
def mutex_name():
    return "GuardianX_TEST_activation_" + uuid.uuid4().hex


def test_a_second_launch_signals_the_running_agent(mutex_name):
    q = UiQueue()
    activated = []
    listener = activation.ActivationListener(mutex_name, lambda: q.post(activated.append, "activate"))
    listener.start()
    try:
        assert activation.signal_running_instance(mutex_name) is True
        assert _drain_until(q, lambda: activated == ["activate"])
        assert activation.signal_running_instance(mutex_name) is True
        assert _drain_until(q, lambda: activated == ["activate", "activate"])
    finally:
        listener.stop()
    assert not listener.is_alive()


def test_signalling_with_no_running_listener_reports_failure(mutex_name):
    assert activation.signal_running_instance(mutex_name) is False


def test_the_event_name_derives_from_the_mutex_name():
    assert activation.event_name("GuardianX_Agent") == "GuardianX_Agent_Activate"


def test_stopping_the_listener_ends_its_thread_promptly(mutex_name):
    listener = activation.ActivationListener(mutex_name, lambda: None)
    listener.start()
    t0 = time.monotonic()
    listener.stop()
    assert not listener.is_alive()
    assert time.monotonic() - t0 < 2.0
