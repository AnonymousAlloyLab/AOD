"""Prepare the SQLite account file and check its sidecars before opening it."""
import os
from pathlib import Path
import stat


def _private_windows_acl(path, *, directory=False):
    """Require an owner and DACL limited to the service user and Windows admins.

    Use SIDs, independent of the OS language. Python's Windows mkdir(0700)
    grants inheritable access to SYSTEM, Administrators and OWNER RIGHTS.
    SQLite creates journals directly, so a private file alone is insufficient.
    """
    import ctypes as c
    from ctypes.wintypes import DWORD, HANDLE, LPWSTR

    api = c.WinDLL('advapi32', use_last_error=True)
    kernel = c.WinDLL('kernel32', use_last_error=True)

    def check(success):
        if not success:
            raise c.WinError(c.get_last_error())

    def sid_text(sid):
        result = LPWSTR()
        check(api.ConvertSidToStringSidW(sid, c.byref(result)))
        try:
            return result.value
        finally:
            kernel.LocalFree(result)

    # TOKEN_QUERY, TokenUser. TOKEN_USER starts with a pointer to the user SID.
    token, size = HANDLE(), DWORD()
    check(api.OpenProcessToken(HANDLE(-1), 0x0008, c.byref(token)))
    try:
        api.GetTokenInformation(token, 1, None, 0, c.byref(size))
        user = c.create_string_buffer(size.value)
        check(api.GetTokenInformation(token, 1, user, size, c.byref(size)))
        trusted = {sid_text(c.c_void_p.from_buffer(user)), 'S-1-5-18', 'S-1-5-32-544'}
    finally:
        kernel.CloseHandle(token)

    owner, dacl, descriptor = c.c_void_p(), c.c_void_p(), c.c_void_p()
    # SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION.
    status = api.GetNamedSecurityInfoW(str(path), 1, 5, c.byref(owner), None,
                                      c.byref(dacl), None, c.byref(descriptor))
    if status:
        raise c.WinError(status)
    error = ('Use a private account_db folder on a local NTFS drive. Let AOD create '
             'a new subfolder or grant inheritable access only to the AOD user, '
             'SYSTEM and Administrators.')
    try:
        if not owner or not dacl or sid_text(owner) not in trusted:
            raise PermissionError(error)
        trusted.add('S-1-3-4')  # OWNER RIGHTS, after checking the actual owner.
        # ACL.AceCount is a WORD at byte 4. Accept only basic ACCESS_ALLOWED_ACE
        # entries (4-byte header, 4-byte mask, SID), fail closed on other shapes.
        count = c.c_ushort.from_address(dacl.value + 4).value
        inheritable = False
        for index in range(count):
            ace = c.c_void_p()
            check(api.GetAce(dacl, index, c.byref(ace)))
            kind, flags = (c.c_ubyte * 2).from_address(ace.value)
            if kind != 0 or sid_text(c.c_void_p(ace.value + 8)) not in trusted:
                raise PermissionError(error)
            if flags & 1:  # OBJECT_INHERIT_ACE
                inheritable = True
        if not count or (directory and not inheritable):
            raise PermissionError(error)
    finally:
        kernel.LocalFree(descriptor)


def _windows_directory(path):
    import ctypes

    if not hasattr(os.path, 'isreserved'):
        raise OSError('Use Python 3.13 or newer for a public Windows deployment.')
    if (len(path.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3
            or os.path.isreserved(path)):
        raise OSError('Set account_db to a regular file on a fixed local NTFS drive.')
    for parent in reversed(path.parents):
        if parent != Path(path.anchor):
            parent.mkdir(mode=0o700, exist_ok=True)
        if parent.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError('Choose an account_db path without Windows junctions or reparse points.')
    _private_windows_acl(path.parent, directory=True)


def _check_file(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError('Use regular files without links for account_db and its SQLite journals.')
    if os.name == 'nt':
        _private_windows_acl(path)


def prepare_account_db(path):
    """Keep the private DB outside the served site, under a trusted parent."""
    path = Path(path).absolute()
    if os.name == 'nt':
        _windows_directory(path)
    else:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for suffix in ('-journal', '-wal', '-shm'):
        _check_file(path.with_name(path.name + suffix))
    _check_file(path)
    if os.name == 'nt':
        # A new database and its sidecars inherit the checked directory ACL.
        with path.open('a+b'):
            pass
        _check_file(path)
    else:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
            if os.fstat(fd).st_mode & 0o077:
                raise OSError('Store the account database on a filesystem supporting private permissions.')
        finally:
            os.close(fd)
    return path
