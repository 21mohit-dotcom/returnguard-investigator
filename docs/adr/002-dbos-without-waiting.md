# 2. DBOS for durable steps, and no workflow that waits for a person

**Decision.** Investigations are DBOS workflows. DBOS is a library that keeps its queue and
checkpoints in our Postgres, so there is no extra server to run, as Temporal would need.

**The first plan** was one long workflow per case, which would pause inside `DBOS.recv()` for up to
48 hours until a human answered. That was dropped before building it. In the open-source version, a
waiting workflow keeps its thread and its place in the queue. With four places, four unanswered
cases would stop the Worker.

**Instead** a workflow ends when it asks a question. The case row says what it is waiting for and
until when (`state`, `follow_up_at`). An answer starts a new round, and a scheduled job finds
overdue cases. Any number of cases can wait at no cost, and the state of a case is visible in one
row.

**Also decided.**
- Steps use DBOS's datasource, so a step's writes and its checkpoint commit together.
- The workflow version is fixed by hand. By default DBOS derives it from the source code and only
  resumes work from the same version, so deploying a fix would strand open cases.
