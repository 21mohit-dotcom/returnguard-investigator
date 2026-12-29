# 11. A lock per Worker process instead of a heartbeat

**Situation.** One Worker process was the limit. DBOS resumes unfinished work only for the process that started it, known by its
executor id, and the id was fixed. With a second process, somebody has to decide that the first one is dead.

**Options**

| | Good | Bad |
|---|---|---|
| Heartbeat: write the time every few seconds | Easy to explain | A guess. Too short, and a slow process is declared dead. Too long, and cases wait |
| DBOS Conductor | Ready-made | A service outside this system that has to be paid for and trusted |
| A Postgres lock held by the connection | Gone the moment the process dies. No clock, no new table, no new service | Each process keeps one more connection open |

**Decision.** The lock. A process takes the first free seat, 1 to 32, and uses its number as executor id. Every five
seconds it looks for unfinished work of a seat that nobody holds, reserves that seat, and hands the work back to the queue.

**What if the lock is wrong?** It can be: a network failure ends the connection, and the process lives on. Then two processes may
work on one case. That was already safe, because a step and its checkpoint are one commit and only one of two can save it. The
process also checks its own seat, and stops if somebody else has it.

**Consequence.** Recovery no longer needs a restart. A single Worker still recovers its own work when it starts again.
