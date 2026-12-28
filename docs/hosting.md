# A public demo in one container

The real setup is `docker-compose.yml`: every part has its own container, and the Worker has no way out. Free hosting
plans run a single web service, so `hosting/run.py` starts all parts in one container. It is for made-up data only.

```bash
docker build -f hosting/Dockerfile -t returnguard-investigator-demo .
```

| Setting | Meaning |
|---|---|
| `INVESTIGATOR_OWNER_DATABASE_URL` | A Postgres database of its own, with pgvector. Its name must end in `_demo`, because **every start empties it** |
| `INVESTIGATOR_OWNER_KEY` | A long secret. Sign in with it to change the Worker |
| `INVESTIGATOR_RETURNGUARD_URL`, `_USERNAME`, `_PASSWORD` | ReturnGuard, for the gateway |
| `PORT` | Where it listens, 8000 if not set |

**On Render and Neon.** `render.yaml` holds all settings except the database address, which Render asks for. The
database needs a Neon project of its own, so that its compute hours are not shared with ReturnGuard's.

**Visitors.** The sign-in page gives everybody a key that is new at each start. With it they can decide cases. They cannot
switch the Worker off, change its level or its version, and their notes are not kept, because the next visitor would
read them.

**Fresh start.** The database is emptied at every start and once a day. Then the made-up transfers of `scripts/live.py`
arrive, and ten held returns from ReturnGuard.

**What is weaker than in the real setup.** The Worker has a way out, and shares a machine with the gateway that holds
ReturnGuard's login. Each process still gets only its own settings, and the limits in the database stay.

**Tried so far.** On one computer, with 512 MB of memory and a tenth of a processor, as in Render's free plan, and a
database owner without superuser rights: ready after 45 seconds, about 310 MB used, a killed Worker is started again.
