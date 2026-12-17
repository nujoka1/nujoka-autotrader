"""Linux local-filesystem processing lock; legacy exclusive-file guard retained."""
import fcntl
import os
import stat
from contextlib import contextmanager

@contextmanager
def lock(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    # A persistent inode is essential: never unlink the flock file.
    # Old versions use the original path as an exclusive-create lock.
    guard=path.with_name(path.name+".flock")
    fd=os.open(guard,os.O_CREAT|os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW,0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("invalid lock inode")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        # Legacy locks are ambiguous. Never automatically remove one.
        # New writers do not create legacy markers, so all processing writers
        # must be upgraded together before using this protocol.
        if os.path.lexists(path):
            raise FileExistsError("legacy lock requires operator inspection: "+str(path))
        yield fd
    finally:
        os.close(fd)
