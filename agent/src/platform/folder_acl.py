"""User-only permissions for the agent's data folder (finding N4; Policy P07 "The agent's data folder SHALL be
readable and writable by the participant's own account only"; P15 "... with user-only folder permissions").

Security remediation 2026-10-21. Until now `%USERPROFILE%\\.guardianx` simply inherited its parent's
permissions (typically the user, SYSTEM and the Administrators group). `restrict_to_current_user(path)`
replaces the folder's DACL with a PROTECTED one (inheritance from the parent cut) holding a single entry:
full control for the current user's SID, inherited by every file and subfolder created inside it.

Win32 calls only (advapi32 through ctypes): the agent's startup path must start no child process
(test_no_platform_shell_out.py), so `icacls` is not an option here.

Limits stated plainly: an administrator can still take ownership and change the DACL; a program running as
the participant's own account can still read the folder (same-user access is out of reach of any ACL). The
`icacls` check on a dedicated account is the installed-runtime evidence (P17); the tests here run on a
temporary folder.

STATUS: function and tests only; applying it to the live data folder is wired with the consent-gated
store opening (finding N7), never before consent.
"""

import ctypes
from ctypes import wintypes

_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x00000004
_PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
_SDDL_REVISION_1 = 1
_ERROR_SUCCESS = 0


def _advapi():
    lib = ctypes.WinDLL("advapi32", use_last_error=True)
    lib.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    lib.OpenProcessToken.restype = wintypes.BOOL
    lib.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
    lib.GetTokenInformation.restype = wintypes.BOOL
    lib.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    lib.ConvertSidToStringSidW.restype = wintypes.BOOL
    lib.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.ULONG)]
    lib.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
    lib.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                              ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    lib.GetSecurityDescriptorDacl.restype = wintypes.BOOL
    lib.SetNamedSecurityInfoW.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    lib.SetNamedSecurityInfoW.restype = wintypes.DWORD
    lib.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD,
                                          ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                          ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                          ctypes.POINTER(ctypes.c_void_p)]
    lib.GetNamedSecurityInfoW.restype = wintypes.DWORD
    lib.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.ULONG)]
    lib.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    return lib


def _local_free(pointer):
    ctypes.windll.kernel32.LocalFree(ctypes.cast(pointer, ctypes.c_void_p))


# The current process user's SID as a string (S-1-5-21-...). Takes nothing; returns a str.
def current_user_sid():
    lib = _advapi()
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    token = wintypes.HANDLE()
    if not lib.OpenProcessToken(kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = wintypes.DWORD(0)
        lib.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        if not lib.GetTokenInformation(token, _TOKEN_USER, buf, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid_pointer = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]   # TOKEN_USER.User.Sid
        text = wintypes.LPWSTR()
        if not lib.ConvertSidToStringSidW(sid_pointer, ctypes.byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return text.value
        finally:
            _local_free(text)
    finally:
        kernel32.CloseHandle(token)


# The SDDL this module applies. Takes a SID string; returns the SDDL: protected DACL, one allow-ACE,
# full file access, inherited by files (OI) and folders (CI).
def user_only_sddl(sid):
    return f"D:P(A;OICI;FA;;;{sid})"


# Replaces the folder's DACL with user-only access. Takes a folder path; returns the SDDL applied.
# Raises OSError when Windows refuses.
def restrict_to_current_user(path):
    lib = _advapi()
    sddl = user_only_sddl(current_user_sid())
    descriptor = ctypes.c_void_p()
    if not lib.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, _SDDL_REVISION_1,
                                                                    ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        present, defaulted = wintypes.BOOL(), wintypes.BOOL()
        dacl = ctypes.c_void_p()
        if not lib.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present), ctypes.byref(dacl),
                                             ctypes.byref(defaulted)):
            raise ctypes.WinError(ctypes.get_last_error())
        status = lib.SetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT,
                                           _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION,
                                           None, None, dacl, None)
        if status != _ERROR_SUCCESS:
            raise ctypes.WinError(status)
    finally:
        _local_free(descriptor)
    return sddl


# Reads a path's DACL as SDDL. Takes a path; returns the "D:..." string. For checks and evidence.
def dacl_sddl(path):
    lib = _advapi()
    descriptor = ctypes.c_void_p()
    dacl = ctypes.c_void_p()
    status = lib.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None,
                                       ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if status != _ERROR_SUCCESS:
        raise ctypes.WinError(status)
    try:
        text = wintypes.LPWSTR()
        if not lib.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, _SDDL_REVISION_1,
                                                                        _DACL_SECURITY_INFORMATION,
                                                                        ctypes.byref(text), None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return text.value
        finally:
            _local_free(text)
    finally:
        _local_free(descriptor)
