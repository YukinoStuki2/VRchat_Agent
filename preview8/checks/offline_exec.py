"""Linux G2 only: refuse network syscalls in the CLR case and every descendant."""
import ctypes as C
import errno
import os
import socket
import sys


def main():
    if sys.platform != 'linux': raise RuntimeError('Linux seccomp required')
    lib = C.CDLL('libseccomp.so.2')  # fail closed; never run an unfiltered fallback
    lib.seccomp_init.argtypes = [C.c_uint32]; lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_rule_add.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    lib.seccomp_load.argtypes = lib.seccomp_release.argtypes = [C.c_void_p]
    lib.seccomp_release.restype = None
    ctx = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
    if not ctx: raise RuntimeError('seccomp_init failed')
    try:
        for name in ('connect','bind','listen','accept','accept4','sendto','sendmsg','sendmmsg'):
            nr = lib.seccomp_syscall_resolve_name(name.encode('ascii'))
            if nr < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
                raise RuntimeError('seccomp rule failed: '+name)
        if lib.seccomp_load(ctx): raise RuntimeError('seccomp_load failed')
    finally: lib.seccomp_release(ctx)
    with socket.socket() as s:
        try: s.bind(('127.0.0.1',0))
        except PermissionError as exc:
            if exc.errno != errno.EPERM: raise
        else: raise RuntimeError('seccomp verification failed')
    os.environ['REPAIR_SECCOMP'] = '1'  # set only after kernel readback probe
    os.execvp(sys.argv[1], sys.argv[1:])

if __name__ == '__main__': main()
