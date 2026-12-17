"""Taskbar pinning guidance (Build Spec §01).

Windows 10/11 restricts programmatic pinning to prevent shell hijack.
Provides clear user guidance for the Ready screen.
"""


def get_taskbar_pin_text():
    return (
        "To keep GuardianX easily accessible, right-click the GuardianX icon "
        "on your taskbar and choose 'Pin to taskbar'."
    )
