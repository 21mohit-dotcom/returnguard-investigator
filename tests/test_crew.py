"""Several real Worker processes on one queue. Some of them are killed or cut off halfway."""

import os
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator

import pytest
import sqlalchemy as sa

from investigator.config import worker_settings
from investigator.crew import LOCK, Seat
from tests.conftest import Api, kinds, wait_until
from tests.test_crash_recovery import story

Start = Callable[..., subprocess.Popen[bytes]]


@pytest.fixture
def start(clean: sa.Engine) -> Iterator[Start]:
    processes: list[subprocess.Popen[bytes]] = []

    def one(pause: float = 0) -> subprocess.Popen[bytes]:
        settings = {
            "INVESTIGATOR_DEMO_PAUSE_SECONDS": str(pause),
            "INVESTIGATOR_LOOK_AFTER_SECONDS": "0.2",
        }
        process = subprocess.Popen(
            [sys.executable, "-m", "investigator.worker"],
            env=os.environ | settings,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        processes.append(process)
        wait_until(lambda: seats(clean) == len([p for p in processes if p.poll() is None]))
        return process

    yield one
    for process in processes:
        process.kill()
        process.wait()


# Postgres lists the locks of all its databases, so look only at this one.
HELD = f"""FROM pg_locks WHERE locktype = 'advisory' AND classid = {LOCK} AND granted
    AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"""


def seats(database: sa.Engine) -> int:
    with database.connect() as connection:
        return int(connection.scalar(sa.text(f"SELECT count(*) {HELD}")) or 0)


@pytest.fixture
def sit_down(clean: sa.Engine) -> Iterator[Callable[[], Seat]]:
    taken: list[Seat] = []

    def one() -> Seat:
        taken.append(Seat(worker_settings().worker_database_url))
        return taken[-1]

    yield one
    for seat in taken:
        seat.leave()


def test_seats_are_numbered_and_freed(sit_down: Callable[[], Seat]) -> None:
    first, second, third = sit_down(), sit_down(), sit_down()
    assert [s.number for s in (first, second, third)] == [1, 2, 3]
    second.leave()
    with first.empty_seats({"worker-1", "worker-2", "worker-3"}) as empty:
        assert empty == ["worker-2"]
        late = sit_down()
        assert late.number == 4, "a seat stays reserved while its work is being taken over"
    assert sit_down().number == 2


def cut_off(database: sa.Engine) -> None:
    """Break the connection that holds seat 1, like a network failure."""
    mine = f"{HELD} AND objid = 1"
    with database.connect() as connection:
        connection.execute(sa.text(f"SELECT pg_terminate_backend(pid) {mine}"))

        def gone() -> bool:
            return not connection.scalar(sa.text(f"SELECT count(*) {mine}"))

        wait_until(gone)


def test_a_process_that_was_cut_off_takes_its_seat_again(
    clean: sa.Engine, sit_down: Callable[[], Seat]
) -> None:
    seat = sit_down()
    cut_off(clean)
    assert seat.still_mine()
    cut_off(clean)
    thief = sit_down()
    assert thief.number == 1
    assert not seat.still_mine()


def reads(api: Api, case_id: int) -> int:
    return kinds(api.file(case_id)).count("tool_call")


def wait_for_a_read(api: Api, case_id: int) -> None:
    """Returns just after a step. With a pause before the next one, the process is then asleep."""
    before = reads(api, case_id)
    wait_until(lambda: reads(api, case_id) > before)


def test_another_worker_takes_over_at_once(api: Api, start: Start) -> None:
    victim = start(pause=3)
    case_id = api.send(risk_score=50)
    wait_for_a_read(api, case_id)
    start()
    victim.kill()
    file = api.wait_for(case_id, "awaiting_approval")
    assert kinds(file).count("resumed") == 1
    assert len(file["evidence"]) == 3
    assert len(file["actions"]) == 1


def test_a_second_worker_leaves_the_first_ones_work_alone(api: Api, start: Start) -> None:
    start(pause=3)
    case_id = api.send(risk_score=50)
    wait_for_a_read(api, case_id)
    start()
    file = api.wait_for(case_id, "awaiting_approval")
    assert "resumed" not in kinds(file)


def test_a_worker_that_comes_back_from_the_dead_repeats_nothing(
    api: Api, clean: sa.Engine, start: Start
) -> None:
    """It hangs, loses its connection, and wakes up when another one has done its work."""
    undead = start(pause=3)
    case_id = api.send(risk_score=50)
    wait_for_a_read(api, case_id)
    start()
    wait_for_a_read(api, case_id)
    undead.send_signal(signal.SIGSTOP)
    cut_off(clean)
    before = story(api.wait_for(case_id, "awaiting_approval"))

    undead.send_signal(signal.SIGCONT)
    later = [api.send(risk_score=50) for _ in range(8)]  # keeps both busy for a while
    for other in later:
        api.wait_for(other, "awaiting_approval")
    file = api.file(case_id)
    assert story(file) == before
    assert len(file["evidence"]) == 3
    assert len(file["actions"]) == 1


def test_many_cases_survive_the_loss_of_two_workers_out_of_three(api: Api, start: Start) -> None:
    victims = [start(pause=1), start(pause=1)]
    ids = [api.send(risk_score=50) for _ in range(12)]
    wait_until(lambda: any(reads(api, case_id) for case_id in ids))
    for victim in victims:
        victim.kill()
        victim.wait()
    start()  # takes the first seat itself, and finds the second one empty
    files = [api.wait_for(case_id, "awaiting_approval") for case_id in ids]
    assert any("resumed" in kinds(file) for file in files)
    for file in files:
        assert len(file["evidence"]) == 3
        assert len(file["actions"]) == 1
        assert kinds(file).count("assessment") == 1
