"""Second launch → bring the running GuardianX forward (SI-10, Stage 4.1).

A second `GuardianX.exe` finds the agent mutex held. Instead of an "already running" box it opens a
named event that sits next to the mutex, sets it and exits. The running agent's listener thread
waits on that event (no polling: WaitForMultipleObjects on the event and a private stop event) and
calls `on_activate`, which only POSTS to the UI queue; the Tk thread does the showing.

The event name is derived from the mutex name, so tests that use their own mutex names
(conftest.py) also get their own events, and nothing here touches a real agent's objects.
"""

import sys
import threading

_EVENT_MODIFY_STATE = 0x0002
_SYNCHRONIZE = 0x00100000
_WAIT_OBJECT_0 = 0x00000000
_INFINITE = 0xFFFFFFFF


def read_qpc():
    """QueryPerformanceCounter, system-wide; used only to time activation (PF-7). None off Windows."""
    if sys.platform != "win32":
        return None
    import ctypes

    value = ctypes.c_int64()
    ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(value))
    return value.value


def event_name(mutex_name):
    return mutex_name + "_Activate"


def _kernel32():
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenEventW.restype = wintypes.HANDLE
    k.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.SetEvent.argtypes = [wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.WaitForMultipleObjects.restype = wintypes.DWORD
    k.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
                                         wintypes.BOOL, wintypes.DWORD]
    return k


# Signals the running agent. Takes the agent mutex name; returns True when the event existed and
# was set, False when there is no listener to signal (the caller then falls back to a message).
def signal_running_instance(mutex_name):
    if sys.platform != "win32":
        return False
    k = _kernel32()
    handle = k.OpenEventW(_EVENT_MODIFY_STATE | _SYNCHRONIZE, False, event_name(mutex_name))
    if not handle:
        return False
    try:
        return bool(k.SetEvent(handle))
    finally:
        k.CloseHandle(handle)


class ActivationListener:
    # Takes the agent mutex name and on_activate(), which is called on the listener thread and must
    # only post to the UI queue.
    def __init__(self, mutex_name, on_activate):
        self._name = event_name(mutex_name)
        self._on_activate = on_activate
        self._thread = None
        self._event = None
        self._stop = None

    # Creates the named event and starts waiting. Takes nothing; returns True when listening.
    def start(self):
        if sys.platform != "win32":
            return False
        import ctypes
        from ctypes import wintypes

        k = _kernel32()
        # Auto-reset, initially clear: each SetEvent wakes exactly one wait.
        self._event = k.CreateEventW(None, False, False, self._name)
        if not self._event:
            raise OSError(ctypes.get_last_error(), "could not create the activation event")
        self._stop = k.CreateEventW(None, True, False, None)
        handles = (wintypes.HANDLE * 2)(self._event, self._stop)

        def loop():
            while True:
                which = k.WaitForMultipleObjects(2, handles, False, _INFINITE)
                if which == _WAIT_OBJECT_0:
                    self._on_activate()
                    continue
                return  # the stop event, or a wait failure: either way, stop listening

        self._thread = threading.Thread(target=loop, name="guardianx-activation", daemon=True)
        self._thread.start()
        return True

    def is_alive(self):
        return self._thread is not None and self._thread.is_alive()

    # Stops the listener and closes both handles. Takes nothing; returns nothing.
    def stop(self):
        if self._stop is None:
            return
        k = _kernel32()
        k.SetEvent(self._stop)
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        k.CloseHandle(self._stop)
        k.CloseHandle(self._event)
        self._stop = self._event = None
