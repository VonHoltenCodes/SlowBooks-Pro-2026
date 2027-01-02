# ============================================================================
# One migration at a time in this process.
#
# Alembic keeps the run in hand in names on its own modules (alembic.context,
# alembic.op): one set for the whole process, put there when a run starts and
# taken away when it ends. Two runs that overlap in one process, on two
# threads, leave the second one's clean-up deleting names that are already
# gone, and it raises KeyError('script') though both migrations worked.
#
# The desktop app's window answers each call from its page on a thread of its
# own, and the program as installed migrates inside its own process, so two
# opens of a company at once were two overlapping runs. Every in-process
# `command.upgrade` takes this lock first. A migration in a child process
# (`python -m alembic`) has names of its own and needs none.
# ============================================================================

from __future__ import annotations

import threading

_lock = threading.RLock()


def one_at_a_time() -> threading.RLock:
    """The lock, for ``with``: held by one thread at a time, and again by
    the thread that already holds it."""
    return _lock
