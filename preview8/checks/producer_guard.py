"""Process-wide tripwire for these CPython producer fixtures (not a native sandbox).
Import this trusted module *before* adding package paths or executing any fixture.
"""
import os
import socket
import sys

violations = []
DENIED = {'socket.connect', 'socket.bind', 'socket.getaddrinfo', 'socket.getnameinfo',
          'socket.gethostbyname', 'socket.gethostbyaddr', 'socket.sendto', 'socket.sendmsg',
          'subprocess.Popen', 'os.posix_spawn', 'os.fork', 'os.forkpty', 'os.exec',
          'os.system', 'os.spawn', 'os.remove', 'os.rename', 'os.rmdir', 'os.mkdir',
          'os.link', 'os.symlink', 'os.chmod', 'os.truncate', 'os.utime'}

def guard(event, args):
    if (event in DENIED
            or (event == 'socket.__new__' and args[1] != socket.AF_UNIX)  # asyncio wakeup
            or (event == 'open' and args[2] & (os.O_CREAT | os.O_RDWR | os.O_WRONLY | os.O_TRUNC))):
        violations.append(event)
        raise AssertionError('offline producer test attempted ' + event)

sys.addaudithook(guard)
