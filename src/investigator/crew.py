"""Several Worker processes at once, and what happens when one of them dies.

Every process holds a numbered seat: a lock in Postgres that lasts exactly as long as its database
connection. A process that dies loses its connection, and with it the seat, so nobody has to guess
from a clock whether it is still alive. Whoever finds an empty seat with unfinished work takes the
work over.

Two processes on one case, for example because the first only lost its connection for a moment, is
safe as well: a step and its checkpoint are saved together, so only one of the two can save it.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

log = logging.getLogger("investigator.crew")
SEATS = 32
LOCK = 0x5EA7  # any number, as long as nothing else in this database uses it for a lock
# If a computer vanishes without closing its connection, Postgres notices after about 25 seconds.
_NOTICE = "-c tcp_keepalives_idle=10 -c tcp_keepalives_interval=5 -c tcp_keepalives_count=3"


def name(seat: int) -> str:
    return f"worker-{seat}"


class Seat:
    def __init__(self, database_url: str) -> None:
        self._engine: Engine = create_engine(
            database_url,
            isolation_level="AUTOCOMMIT",
            connect_args={"options": _NOTICE},
            pool_size=1,
        )
        self._connection: Connection = self._engine.connect()
        self.number = self._sit_down()

    def _sit_down(self) -> int:
        for number in range(1, SEATS + 1):
            if self._lock(number):
                return number
        raise RuntimeError(f"All {SEATS} seats are taken.")

    def _lock(self, number: int) -> bool:
        query = text("SELECT pg_try_advisory_lock(:lock, :seat)")
        return bool(self._connection.scalar(query, {"lock": LOCK, "seat": number}))

    def _unlock(self, number: int) -> None:
        query = text("SELECT pg_advisory_unlock(:lock, :seat)")
        self._connection.execute(query, {"lock": LOCK, "seat": number})

    @contextmanager
    def empty_seats(self, of_interest: set[str]) -> Iterator[list[str]]:
        """Those of the named seats that nobody holds. They stay reserved until the block ends."""
        numbers = [n for n in range(1, SEATS + 1) if n != self.number and name(n) in of_interest]
        reserved = [n for n in numbers if self._lock(n)]
        try:
            yield [name(n) for n in reserved]
        finally:
            for number in reserved:
                self._unlock(number)

    def still_mine(self) -> bool:
        """False if the connection broke and another process has the seat by now."""
        try:
            self._connection.execute(text("SELECT 1"))
            return True
        except DBAPIError:
            log.warning("Lost the connection that holds %s.", name(self.number))
        self._connection.close()
        self._connection = self._engine.connect()  # raises if the database is still away
        return self._lock(self.number)

    def leave(self) -> None:
        """Free at once. Postgres needs a moment to see that a connection is closed."""
        if not self._connection.closed and not self._connection.invalidated:
            self._unlock(self.number)
        self._connection.close()
        self._engine.dispose()


def look_after(
    seat: Seat,
    unfinished: Callable[[], set[str]],
    take_over: Callable[[list[str]], None],
    stop: threading.Event,
    seconds: float,
) -> None:
    """Runs next to the investigations until the process stops, or loses its seat."""
    while not stop.wait(seconds):
        try:
            if not seat.still_mine():
                log.error("Another process has %s now. Stopping, to be started again.", seat.number)
                stop.set()
                return
            others = unfinished() - {name(seat.number)}
            if others:
                with seat.empty_seats(others) as empty:
                    if empty:
                        take_over(empty)
        except Exception:
            # Whatever it is, the next round tries again. Without this thread, a dead process's work
            # would wait until somebody notices.
            log.exception("Could not look after the other seats.")
