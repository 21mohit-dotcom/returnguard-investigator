# Development journal

What was tried, what failed, and why things changed. Newest first.

## 29 December 2026: it learns, it listens, and it survives losing a colleague

**Goal.** Close the gaps that weighed most: the Worker could not improve by itself, had to be told about every transfer, and
existed only once.

**It suggests a version of itself** ([how](learning.md)). On 600 new cases its suggestion accuses 4% of honest customers against 18%.

- *One lesson was not enough.* The first design allowed one per suggestion. It made fewer accusations, but not one more right call, so
  the gates refused it. Now up to three go together.
- *It asked forever.* "Ask instead of accusing" still held after the customer had answered, so it asked again and again.
  Only a run through the whole system showed it. After an answer, a person now decides.

**Wrong reviewers** ([numbers](precedents.md#when-reviewers-are-wrong)). The worry was that it would learn to harm. With one wrong
decision in five it gets less useful, and accuses no more people.

**It listens to Fineract** ([how](fineract.md#fineract-announces-every-transfer-itself)).

- *The first real message could not be read.* The schema was right, but Java's Avro puts 10 bytes in front of the data, and
  Fineract's documentation does not mention them. A made-up test message would have hidden this, so the test uses a recorded one.
- *Asking instead of believing.* The message contains amount and payee. Using them would have been shorter, but then everyone who can
  write to Kafka could invent a transfer.

**Several Workers** ([why this way](adr/011-seats-instead-of-heartbeats.md)).

- *A second Worker would have called the first one dead.* At its start, the Worker marked all unfinished cases as interrupted.
  Correct for one process, wrong for two.
- *The new tests failed for a silly reason.* Postgres lists the locks of all its databases, so the test counted the
  Workers of another system on the same server.
- *A hanging process kept its case locked.* A process that is killed releases its locks. One that hangs in the middle of a step does
  not. Postgres now ends such a step after a minute.

## 29 December 2026: a verdict instead of "it could be chance"

**Goal.** Three versions stood at 84%, 92% and 95%, and the docs said the last two could not be told apart. Decide, and check
every version for overfitting and underfitting.

**How.** Questions, limits and the decision rule were [committed first](final-test.md), and 600 new cases were made, five times
as many as before.

**What failed**

- *The version with 95% was the wrong one.* `precedents-v1` had never met shops or long chains. There it accuses 18% of honest
  customers. The 95% came from test sets that contain only what it already knew.
- *Its repair was refused too.* `precedents-v2` made 84% right calls against 74%, but accused 12 honest customers instead of 10.
  Two people is little. But the rule said "no more", and changing a rule after seeing the result makes it worthless.
- *The first draft of a rule was too strict.* On dev cases, "similar cases never clear a high score" threw away half of the gain.

**What worked.** `precedents-v3`: looking like a fraudster accuses nobody. One more round on 600 new cases, announced as the
last: 82% against 73%, no more honest customers accused, all checks passed.

**Lesson.** A test set can only show the faults that its cases can trigger. New kinds of case found more than more cases did.

## 29 December 2026: the unseen cases confirm the division of work

**Goal.** Find out whether the 91% of `nemotron-v2` was real, or came from looking at the dev cases.

**Result.** 92% right calls on 120 cases that nobody had looked at, against 84% for `rules-v2`. No honest customer
accused, no fraud missed, all gates passed that need no live cases. The set was run once, with the prompt as committed.
([Details](language-model.md#what-the-unseen-cases-showed))

**Where the gain comes from.** Almost all of it from families that share a phone, 10 of 12 right against 2. That is what
the dev cases had suggested. Hostels are still a weak spot for both.

**The uncomfortable question.** Is the model needed at all? `precedents-v1` had not seen this set either, so it was run
on the same cases: 95% right, without a model. The difference is within chance, but the precedents are free of
limits and faster. The model is a good idea that a simpler one matches, and the docs now say so.
([Comparison](language-model.md#is-the-model-worth-its-trouble-no))

## 28 December 2026: one product, two services

**Goal.** Somebody who comes from ReturnGuard should not feel that they have left it, and should recognise their return.

**What was wrong before**

- *Connecting ReturnGuard broke the other cases.* The start command left Fineract out, but the Worker still asked it about every
  agent transfer. It got no answer and correctly gave all of them to a person, so the fraud ring could not be shown.
  The rule "no answer means a person" was right. The setup was wrong: "not connected" and "not answering" looked the
  same. Now the Worker is told which sources exist (`INVESTIGATOR_GATEWAY_SOURCES`), and there are two Compose files.
- *One return, two amounts.* R$207 there and ₹3,319 here. The case now shows the original.
- *A new database schema had fewer rights.* The one-container copy empties its database at the start. After that the
  API could not see its own tables, because a recreated `public` schema lacks the right that a new database
  gives to everybody. It showed up only because the copy was tried with a database owner who is not a superuser.

**Decided.** The Worker's results stay in the Worker, and ReturnGuard links to them. ([Why](returnguard.md#what-both-sides-show))

**Not done.** The one-container copy ([hosting](hosting.md)) has run on one computer only.

## 28 December 2026: the model lost, and what it was good for

**Goal.** Finish the first full run of a language model, and decide what to do with it.

**What failed.** `nemotron-v1` makes 79% right calls on the 120 dev cases, `rules-v2` 84%. It failed four gates. It
recognised none of the 8 new rings, and orders typed by customers changed some of its answers.

**What the failure showed.** The average hides two opposite results. For families that share a phone it was right 11 times
of 12, the rules 5 times. So the question was wrong: not "model or rules", but "who judges what".

**What changed.** `nemotron-v2` leaves everything to the rules that the rules can settle, and asks the model about the
rest. The model cannot clear a case with a high score. It makes 91% right calls on the same cases, passes the
gates, and needs a third of the requests. ([Details](language-model.md#what-the-first-full-run-showed))

**A decision that saved a test.** The plan was to run `nemotron-v1` on the unseen set `heldout-2` next. That would have
used it up for a version that had already lost. It is kept for `nemotron-v2`.

**How much this proves.** Not much yet. The new version was designed after looking at the dev cases. `heldout-2` is the
test, it is run once, and its result is kept whatever it is.

## 27 December 2026: one path through ReturnGuard and the Worker

**Goal.** Somebody who looks at a held return in ReturnGuard can have it investigated, and comes back to decide the
refund. The code stays in two repositories. ([Why](returnguard.md))

**What was wrong before**

- *The link had nowhere to lead.* The feed brings ten held returns every five minutes, and 355 were on hold. A return
  that somebody picks would have waited for hours. A reviewer can now ask for one, and the last of the 355 had its
  case after 5 seconds.
- *An empty answer was shown as a finding.* For returns from ReturnGuard the case said "No other customer uses the same
  device, address or payout account". ReturnGuard sends none of the three, so nothing had been checked. The case now
  says that. The decision did not depend on it.
- *The way back lost the login.* "See it in ReturnGuard" opened a new tab, and ReturnGuard keeps its login per tab.
  Both directions now stay in the same tab.

**Checked by** walking the whole path in a browser against the real ReturnGuard: held return, investigation, decision,
back to the refund. Also with the Worker switched off, when ReturnGuard offers no link that leads nowhere.

## 26 December 2026: the first run on another computer

**Goal.** Run everything with Docker on a Windows laptop and work through the live cases on the dashboard.

**What it showed**

- *A case contradicted itself.* The facts gave a reason for the risk score, and further down it said that nothing
  on record explains the risk. The sentence now says what is really missing: "The records do not show whether
  this is fraud or has an innocent explanation."
- *A made-up customer explained a money transfer with a broken kettle.* The demo's answers now fit.

- *GitHub failed twice, and neither time because of the Worker.* Once a line was too long, and the local check had
  said so before the push. Once the tests shared a database with a Worker that was still running from an earlier
  test; it locked a table, and in a local run it also took another test's case. Tests that need the running Worker
  now go last, and `scripts/check.sh` runs GitHub's checks before a push.

- *The dashboard needed someone to explain it.* It was built around what the system stores, and it showed all of
  it at once. Working on it every day had hidden that. It now starts with the question a reviewer has to answer.
  [What changed and why](dashboard.md)

**The comparisons were run again for this, also the held-out ones.** The sentence is in a file that all versions
share, so every fingerprint changed, and a saved report counts only for the code it measured. Nothing was tuned
and no decision changed: in all six reports only the fingerprints differ. The old reports are in the git history.

## 26 December 2026: links over several steps

**Goal.** Find rings whose members do not share anything with a caught fraudster directly.
[How it works](rings.md)

**What we learnt**

- *A perfect score hid a mistake.* `rules-v2` accused none of the honest held-out customers. The new cases include
  shops where everyone pays on the shopkeeper's phone, and there it accused every one of them. The test had not
  contained the situation, so the score could not show it.
- *A chain is weaker than a link.* It counts as fraud only with a high score. Otherwise an honest person would be
  accused because of a friend of a friend.

**What broke**

- *A fingerprint had a gap.* `precedents-v1` calls the rules of `rules-v2`, but its fingerprint did not cover
  them. A change there would have gone unnoticed. Versions now name what they build on. Both comparisons of
  `precedents-v1` were run again for the new fingerprint, and no number changed.

**Checked by**

- `heldout-links`, run once after the design was committed: 72% right calls against 63%, and 4% of honest
  customers accused against 18%.

## 26 December 2026: reading the assignment again, line by line

**Goal.** Compare everything that was asked for with what is there.

**What was missing**

- *Nobody could see whether the Worker reaches its goal.* There was an evaluation with made-up cases, and
  nothing that counted the live ones. There is now a [goal with targets](business-goal.md) and a screen.
- *There was no trace of a blocked action.* The demo has a fourth story for it.
- *The parts were explained, the whole was not.* [One page](engineering.md) now covers context, harness,
  models, data and agents, including what is not there.

**What broke**

- *A push failed on GitHub although only a label on the dashboard had changed.* The Worker of one test was still
  saving its last step while the next test emptied the tables, and the two waited for each other. Postgres
  stopped one of them. Emptying is now tried again.

**Decided along the way**

- A target is judged from 30 cases on. A share of a handful says nothing.
- The screen shows money at stake and never money saved. Nobody can know the second.
- The targets are proposals, and they were set after the made-up cases had been measured. The page says so.

## 26 December 2026: what other frameworks taught us

**Goal.** Find out whether OpenClaw, NemoClaw, NanoClaw or Hermes should be the foundation.
[The comparison](frameworks.md)

**Outcome.** No, but reading NanoClaw's security model showed a hole here. We relied on the Worker's code
having no reason to contact other hosts, and nothing outside the code enforced it. Its container now sits in
a network without a way out, and a check on GitHub tries to get out on every push.

## 26 December 2026: earning freedom, and learning from closed cases

**Goal.** Make level 3 something the Worker can earn, and let it use what humans decided before.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| A human sets level 3 whenever they like | It is refused without a record | Anyone could give the freedom away on the first day |
| Text embeddings to find similar cases | Eleven numbers from our own records | The text comes from customers, who could then pick their own precedents |
| Show similar cases to the reviewer only | Also a version that uses them | Whether they help can be measured, so it was |

**What broke**

- *Every adverse scenario failed for the new version at first.* The normal outcomes came from a Worker with
  a past, and the scenarios started without one. Both now start from a copy of the same database.
- *The full test run hung, while every file passed alone.* A new test file started a Worker that kept
  running, and it took the cases of the crash tests that came after it. The crash tests now go first.

**Checked by**

- `heldout-3`, run once after the design was committed: 94% right calls against 82%.
- Attacks with the Worker's own database login: reading which cases are checked, answering a check,
  changing a stored vector, and clearing a case while ten checks are waiting. All refused.

## 26 December 2026: a dashboard about the Worker, not about risk

**Goal.** Let someone who has never seen the project follow the Worker's whole job on a screen.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| Only an API and scripts, because the goal is not another dashboard | A dashboard whose subject is the Worker | A trace in a terminal proves that it works, but nobody can follow it. There are still no risk charts. |
| A list of trace lines | Three lanes: outside, Worker, human | The list was complete and unreadable. The question a viewer has is who is acting now. |

**What broke**

- *The first story of a case had twelve steps, and half said the same thing twice.* The Worker records an
  action and then the change of state it causes. The database keeps both; the screen tells it once.
- *A crash was impossible to show.* With rules an investigation takes less than a second, so nobody can
  stop the Worker halfway by hand. An optional pause between the reads makes it watchable.
- *"58 s ago" stayed "58 s ago".* The page redraws a list only when its data changes, and time passing is
  not a change in the data. It showed up when rehearsing the demo, on a screen where nothing happened for
  half a minute. Ages are now updated on their own.

**Checked by**

- A real browser: signing in, approving, rejecting, closing without a note (refused), changing the level,
  a killed Worker, and a customer note full of HTML that stayed text.

## 26 December 2026: the first real answers

**Goal.** See what a real model does, with ten dev cases first.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| Gemma 4 31B | Nemotron 3.5 Super | Gemma's free pool was overloaded and refused every request. The run stopped cleanly and no free request was lost. The new model was chosen for being available, not for its results. |

**What the model got wrong**, in the order it was found:

- *It told a customer what we suspect.* "Can you explain why you share a device with other customers who
  have been confirmed for fraud?" The prompt forbade exactly that. A prompt is a request, not a control,
  so code now replaces any question that gives the suspicion away.
- *It called nine transfers of just under ₹5,000 in one day legitimate.* Nothing in the evidence said
  that ₹5,000 is a limit. It quoted the pattern correctly and did not know what it meant. The prompt now
  explains what each record can mean.
- *It believed a good story.* An unexplained high score plus "for our father's medicine" became
  legitimate. The prompt now says that an explanation is not proof.

**How much the fixes prove.** After two rounds of changes the model gets those ten cases right. That
says little, because the prompt was changed while looking at them. The other 110 dev cases, and later
`heldout-2`, are the test. The prompt stays as it is until the dev run is complete.

## 26 December 2026: everything around a language model

**Goal.** Let a language model judge cases, with free models only and before having a key. So this part
was built and tested with a stand-in. **No real model has been measured yet.**

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| One provider with a free key | OpenRouter for small runs, Ollama on a laptop for full ones | The first provider was not available, and OpenRouter gives 50 free requests a day. One evaluation needs more. |
| The challenger judges next to the champion | It judges after the champion has acted | A model can take minutes. The case would have waited for an opinion that changes nothing. |
| The database lock is held while judging | The model is asked outside any transaction | The same minutes. A reviewer could not have touched the case. |

**What broke**

- *An obedient stand-in passed every permission check.* It does what a customer's note says, so it
  called an attacker's case legitimate. No rule was broken and a human still had to decide, but the
  proposal was wrong. Only the adverse scenario noticed. Permissions limit the damage of a bad judge;
  they do not make it a good one. Both checks are needed.
- *Tests reached for the wrong database.* A test took one constant from the adverse scenarios, and that
  import silently pointed all settings at the evaluation's database. The constant now lives with the
  other made-up data, where importing it does nothing.
- *A check for misquotes would have punished correct claims.* The model sees `other-customer-1`, and the
  1 counted as a number without a source. Digits that are part of a name are now left out.

**Checked by**

- A rehearsal with a small daily limit: it stops, goes on the next day, asks nothing twice, and gives the
  same outcomes from saved answers alone.
- Killing the Worker four times during a run with the stand-in: same outcomes, nothing done twice.
- `rules-v1` and `rules-v2` give exactly the same scores as before. Their fingerprints changed, because
  the shared file with the check on claims changed, so both comparisons were run again. The held-out
  numbers did not decide anything new.

**Open questions**

- How good either model is. That needs the first real run.

## 26 December 2026: versions of the whole Worker

**Goal.** Take ReturnGuard's champion and challenger from one model to the whole Worker, with a human
deciding and a way back.

**What changed from ReturnGuard's approach**

| ReturnGuard | Here | Why |
|---|---|---|
| Compares models | Compares tools, judgement and patience together | A better judgement can depend on a tool that the old version never called. `rules-v2` does. |
| A person reads the comparison | Gates that nobody can override, and then a person | A good average hides who pays for it. ([ADR 7](adr/007-versions-and-gates.md)) |

**What broke**

- *A restarted Worker could not read its own checkpoint.* The plan of a round was a class in
  `worker.py`. That file is started directly, so Python saved the class under the name `__main__`, and
  a Worker started in another way did not find it. Four crash tests failed. The class moved to
  `versions.py`. Without the tests this would have shown up in the first crash after a deployment.
- *The first fingerprint was too wide.* It covered the whole tools file, so adding a tool for one
  version would have stopped every other version. It now covers the tools that a version really reads.

**What the comparison showed**

- `rules-v2` makes 87% right calls on the held-out cases, against 56%, and passes every gate.
- That is less impressive than it looks. Whoever wrote the rules knew the kinds of fraud in the
  made-up cases. The result says that the process works, not that the rules would catch real fraud.
- It still sends 9 of 12 families to a human or asks them questions, partly because a shared device
  counts as a strong link. The rules were not changed after seeing this: the set was meant to be looked at once.

**Checked by**

- Every gate, one at a time, with everything else passing.
- A challenger that crashes, a kill switch during shadow, a promotion in the middle of a case, a second
  click on "go back", code that was edited after its promotion.
- SQL attacks with the Worker's own login: it cannot promote itself or edit its judgements.
- The champion gives exactly the same results with and without a challenger in shadow.

## 26 December 2026: evidence from ReturnGuard and Fineract

**Goal.** Let the Worker check a report against the system it came from, without giving it any power
in that system.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| The Worker calls ReturnGuard with a service key | A gateway holds an analyst login | The service key opens only the scoring address, and ReturnGuard refuses to score an item that was already returned. Reading a return needs a login that can also decide refunds, so the Worker must not have it. ([ADR 6](adr/006-read-only-gateway.md)) |
| Use the totals on ReturnGuard's customer page | Use the features saved with the score | The totals include returns made later. Customer 1107 has 8 returns, but only 4 came before the one under investigation. |
| Let the workflow library retry failed questions | A short loop of our own | Its error for "out of retries" is not part of its public interface, and the case needs a clear reason for the human. |

**What broke**

- *The first real call to ReturnGuard failed.* Before logging in, the gateway sent an empty login token
  and expected to be refused. The HTTP library would not send it at all. The gateway now logs in first.
- *The feed slept through the start.* It asked before the gateway was up, failed, and then waited its
  usual five minutes. After a failure it now tries again within 15 seconds.

**Decided along the way**

- "No record" and "no answer" must never look alike. The first is evidence. The second means the
  Worker does not know, so it makes no judgement. Five kinds of broken reply are tested.
- An investigation has a new step, and a restarted Worker expects the old order. The workflow version
  went from 1 to 2, as decided on the first day.

**Checked by**

- The real systems: Fineract in Docker, and ReturnGuard's public demo.
  [The traces](traces/sources.md) include Fineract being switched off.
- Recorded answers from both in the tests, and a real Fineract on GitHub for every push.
- Killing the Worker while it waits for an answer, and using the kill switch at the same moment.
- The evaluation, which still gives the same numbers. It runs without the two sources.

**Open questions**

- The records show patterns, such as three transfers to new payees on one day, that the rules do not
  judge. They are left alone, so that the next version has an honest baseline to beat.

## 26 December 2026: made-up cases and an evaluation

**Goal.** A score that every later version has to beat, and proof that the Worker behaves when things
go wrong.

**What the first run showed**

- The rules make the right call in 54% of cases. Trusting the score alone gives 60%, but the interval
  of the difference (-16% to +3%) includes zero, so neither is shown to be better on that measure.
- The rules accuse 5% of honest customers instead of 24%, and miss 32% of the fraud value
  instead of 61%.
- They catch none of the split transfers. The history tool reports many earlier events, but no rule
  looks at the number. They send every household to a human, because they treat any shared address
  as suspicious.
- With the assumed costs, sending everything to a human (₹100 a case) beats the rules (₹413). The
  rules are left as they are, as an honest baseline.

**What broke**

- *Follow-up stopped for everyone.* The evaluation hung, with four customers waiting for a reminder
  that never came. One case had a deadline in a state that should not have one, the follow-up job
  crashed on it, and it crashed on the same case every time, before reaching the others. The odd case
  came from a race in the evaluation code, but the weakness was in the Worker. Each case is now
  followed up on its own, a failure is logged, and there is a test.

**Checked by**

- Two complete runs gave the same results. GitHub now repeats the evaluation on every push and
  fails if a number moves.
- Tests for the scoring itself, with costs worked out by hand.

## 25 December 2026: the foundation

**Goal.** The case model, the workflow, permission checks that make blocking a customer impossible,
and recovery after a crash.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| One workflow per case that waits up to 48 hours for a human | Short investigations; the case row does the waiting | A waiting workflow keeps its place in the queue. Four open questions would have stopped the Worker. ([ADR 2](adr/002-dbos-without-waiting.md)) |
| States `TRIAGED`, `PROPOSED`, `ESCALATED` and `TOOL_FAILURE` | Dropped | Triage is one calculation at intake. The other three did not lead anywhere different, so they are a reason stored on the case. |
| A separate hash key to make each step safe to repeat | Kept only for tool requests | DBOS can commit its checkpoint together with our data, which already covers steps. |
| Permission checks in Python | Python and Postgres | Python checks protect only the code that calls them. ([ADR 3](adr/003-guardrails-in-the-database.md)) |

**What broke**

- *A crash test hung.* The test emptied the tables between runs, so case ids started again at 1. It
  missed one DBOS table, and the new "case 1, round 1" found the old one's checkpoints. DBOS did what
  it should: it replayed the saved results and did no work, while the case stayed `new`. The fix was
  in the test. The lesson is about ids: a workflow id must never be reused, because an old id means
  "already done".
- *A crash test passed without testing anything.* After a kill at the very last commit the case already
  looks finished, so the test stopped before the new Worker had started. It showed up only when a
  slower run failed. The test now waits for the workflow itself to finish.
- *The Worker could have forged a human.* It had the right to add to the trace, and nothing stopped it
  from adding a line that said a human had approved. Found while listing what the Worker could do with
  plain SQL. A trigger now rejects it, and there is a test.
- *A fix would have stranded open cases.* DBOS resumes only work from the same application version, and
  by default the version is a hash of the code. The version is now set by hand.

**Checked by**

- Every state, target and actor combination, and every reserved action at every autonomy level.
- Attacks in SQL with the Worker's own login.
- Killing a Worker process before and after each of the seven commits of an investigation.
- Running the full system in Docker Compose and reading the traces.

**Open questions**

- A second check is needed for claims that cite a real source but misquote it.
