# The dashboard

It shows the Worker at work, and it is where a human decides. It is not a page of risk charts: the
subject of every screen is something the Worker did, wants to do, or may not do.

Open http://localhost:8010 and sign in with `local-reviewer-key`. To fill it with made-up cases:

```bash
uv run python scripts/live.py
```

The script reports a transaction every few seconds and answers questions as the customer. It never
decides anything. That is for the person at the screen.

| Screen | What it answers |
|---|---|
| Cases | What needs me, and what has the Worker found and done in this case? |
| Results | Does the Worker reach its [targets](business-goal.md) on live cases? |
| Activity | What was blocked, what failed and recovered, what did humans decide, in all cases? |
| Versions | Which version works, which one watches, and may it take over? |
| Permissions | What may the Worker do at each level, and who decided that? |

**One case.** The proposal is on top, because that is what a reviewer has to act on. Below it are the
facts, the assumptions and what is not known, each with a link to its evidence.

![A case with a proposal](images/case.png)

**What happened** has three lanes: outside, Worker and human. Every handover is visible as a change of
lane.

![The story of a case](images/story.png)

## See it recover

```bash
DEMO_PAUSE_SECONDS=3 docker compose up --build --detach   # slow enough to stop it halfway
uv run python scripts/live.py                             # in a second terminal
docker compose kill worker                                # while cases are being investigated
docker compose start worker
```

In PowerShell, set the pause first: `$env:DEMO_PAUSE_SECONDS = "3"`.

After 20 seconds the dashboard says that the Worker is silent and how many cases are waiting. When it is
back, they go on where they stopped. *Activity, Failures and recovery* shows which ones.

![Recovered cases](images/recovery.png)

To see the Worker earn level 3 and lose it, run `uv run python scripts/demo_autonomy.py`. The cases it
cleared alone and a human has to check get their own group in the list.

To see an action being blocked, set the level to 1 under *Permissions* and send more cases. The Worker
then has no permission to ask customers.

## How it is built

- Plain HTML, CSS and JavaScript in `src/investigator/web`, served by the API. There is no build step
  and nothing to install.
- It has no rights of its own. It calls the same endpoints as any other client, with the reviewer's key,
  and the API checks every decision. The key stays in the browser tab.
- The table under *Permissions* is made by the real policy check, so it cannot show something else than
  what is enforced.
- A customer can type anything into a note, including HTML. Text is only ever inserted as text, a test
  forbids the alternatives, and the browser is told to run no script from elsewhere.
- It asks for news every two seconds and redraws only what has changed, so a note that someone is
  typing stays where it is.
- The challenger's opinion is not shown on a case. It would influence the reviewer and spoil the
  comparison.

## What is missing

- No search, and only the last 30 finished cases.
- Reviewers all have the same rights, as in the API.
- It was tried in Chromium, at desktop and phone size. GitHub tests its data and headers, not clicks.
