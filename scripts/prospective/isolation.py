"""Linux role confinement and peer-checked local request framing."""

import ctypes
import errno
import os
from pathlib import Path
import platform
import socket
import struct

from scripts.prospective.contracts import Rejected, Request

# Linux UAPI numbers are shared by the x86-64 and AArch64 targets below.
LANDLOCK_CREATE, LANDLOCK_ADD, LANDLOCK_RESTRICT = 444, 445, 446
READ_TREE = (1 << 2) | (1 << 3)
WRITE_TREE = READ_TREE | (1 << 1) | (1 << 4) | (1 << 5) | (1 << 7) | (1 << 8) | (1 << 13) | (1 << 14)
PR_SET_NO_NEW_PRIVS = 38
SCMP_ALLOW = 0x7FFF0000
SCMP_ERRNO = 0x00050000 | errno.EPERM
MAX_FRAME = 8192


class PathRule(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def checked(result):
    if result < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return result


def kernel_filesystem(read_only, writable, readable_files=()):
    """Install a fail-closed Landlock policy in a dedicated worker process."""
    if platform.system() != "Linux" or platform.machine() not in {"x86_64", "aarch64"}:
        raise Rejected("Kernel isolation has not been verified on this platform.")
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    abi = checked(libc.syscall(LANDLOCK_CREATE, 0, 0, 1))
    if abi < 3:
        raise Rejected("Landlock ABI 3 or later is required to restrict truncation.")
    mask = ctypes.c_uint64((1 << 15) - 1)
    rules = checked(libc.syscall(LANDLOCK_CREATE, ctypes.byref(mask), ctypes.sizeof(mask), 0))
    try:
        rules_by_kind = ((read_only, READ_TREE, os.O_DIRECTORY),
                         (writable, WRITE_TREE, os.O_DIRECTORY), (readable_files, 1 << 2, 0))
        for paths, access, flags in rules_by_kind:
            for path in paths:
                path = Path(path).absolute()
                if path != path.resolve():
                    raise Rejected("Role roots must be canonical directories.")
                fd = os.open(path, os.O_PATH | flags | os.O_NOFOLLOW | os.O_CLOEXEC)
                try:
                    rule = PathRule(access, fd)
                    checked(libc.syscall(LANDLOCK_ADD, rules, 1, ctypes.byref(rule), 0))
                finally:
                    os.close(fd)
        checked(libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0))
        checked(libc.syscall(LANDLOCK_RESTRICT, rules, 0))
    finally:
        os.close(rules)


def seal_socket_creation():
    """Keep an inherited, authenticated local stream usable without new network I/O."""
    lib = ctypes.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.argtypes = (ctypes.c_uint32,)
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = (ctypes.c_char_p,)
    lib.seccomp_rule_add.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint)
    lib.seccomp_load.argtypes = (ctypes.c_void_p,)
    lib.seccomp_release.argtypes = (ctypes.c_void_p,)
    context = lib.seccomp_init(SCMP_ALLOW)
    if not context:
        raise Rejected("Cannot initialize the role network filter.")
    try:
        # No new sockets, outbound connections, descriptor passing, or alternate async I/O.
        for name in (b"socket", b"socketpair", b"connect", b"bind", b"listen", b"accept", b"accept4",
                     b"sendmsg", b"recvmsg", b"sendmmsg", b"recvmmsg", b"io_uring_setup", b"pidfd_getfd"):
            number = lib.seccomp_syscall_resolve_name(name)
            if number == -1 or lib.seccomp_rule_add(context, SCMP_ERRNO, number, 0) != 0:
                raise Rejected("Cannot enforce the offline role network filter.")
        if lib.seccomp_load(context) != 0:
            raise Rejected("Cannot install the offline role network filter.")
    finally:
        lib.seccomp_release(context)


def close_inherited(stream=None):
    """Discard any private input file or unexpected inherited socket."""

    allowed = {0, 1, 2}
    if stream is not None:
        if stream.family != socket.AF_UNIX or stream.type != socket.SOCK_STREAM:
            raise Rejected("Only a local stream may cross the worker boundary.")
        stream.getpeername()
        allowed.add(stream.fileno())
    # A launcher must use clean stdio and pass at most the authenticated broker stream.
    # The worker is single-threaded before entry, and may not inherit directory or data FDs.
    for entry in os.listdir("/proc/self/fd"):
        fd = int(entry)
        if fd not in allowed:
            try:
                os.close(fd)
            except OSError as failure:
                if failure.errno != errno.EBADF:
                    raise


def seal_role(read_only=(), writable=(), *, stream=None):
    """Enter the kernel policy before processing untrusted requests or paths."""
    close_inherited(stream)
    seal_socket_creation()
    kernel_filesystem(read_only, writable)


def authenticate_peer(stream, expected_uid):
    if stream.family != socket.AF_UNIX or stream.type != socket.SOCK_STREAM:
        raise Rejected("Expected an authenticated local stream.")
    try:
        credentials = stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
    except OSError:
        raise Rejected("The OS did not disclose authenticated local peer credentials.") from None
    _pid, uid, _gid = struct.unpack("3i", credentials)
    if type(expected_uid) is not int or uid != expected_uid:
        raise Rejected("Local peer is not the permitted workstation identity.")


def _read_exact(stream, size):
    content = bytearray()
    while len(content) < size:
        data = os.read(stream.fileno(), size - len(content))
        if not data:
            raise Rejected("Incomplete local request frame.")
        content.extend(data)
    return bytes(content)


def read_request(stream, expected_uid):
    authenticate_peer(stream, expected_uid)
    length, = struct.unpack("!I", _read_exact(stream, 4))
    if not 0 < length <= MAX_FRAME:
        raise Rejected("Invalid local request length.")
    return Request.decode(_read_exact(stream, length))
