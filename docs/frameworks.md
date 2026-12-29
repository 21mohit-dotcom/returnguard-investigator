# This Worker next to OpenClaw, NemoClaw, NanoClaw and Hermes

**In short.** These four run a general assistant that decides for itself what to do. This Worker does one
job with a fixed set of steps, where every step has to be allowed, repeatable and recorded. So none of them
is its foundation. Several of their ideas are in it, and one of them could one day run around it.

This is a comparison by reading, not by testing: their documentation and source on 25 December 2026, at
the versions listed at the end. Nothing here was installed.

## What each one is

| Project | What it is | Where its safety comes from |
|---|---|---|
| **OpenClaw** | A personal or team assistant in your chat apps, with tools, skills and schedules | A trusted gateway. Tool rules and command approvals are enforced in code. Sandboxing exists and is off by default. |
| **NanoClaw** | The same idea in a codebase small enough to read | Every agent runs in its own container and sees only what is mounted. It never holds real credentials: a gateway adds them. |
| **Hermes Agent** | An assistant that remembers, and writes and improves its own skills | It says plainly that only the operating system is a boundary, and that its approval gate is a help and not containment. |
| **NemoClaw** | Not an agent. It deploys OpenClaw or Hermes into NVIDIA OpenShell sandboxes from a YAML file | OpenShell's rules for files, system calls and network, outside the agent's reach. |

## What this job needs

| Need | This Worker | What the four offer |
|---|---|---|
| Never block a customer or move money | No such tool, and no database right to record it | Rules about commands, files, hosts and tools. What a "refund" is would have to be built on top. |
| A human approves, and it can be proven later | The answer sits in columns the Worker cannot write | OpenClaw, NanoClaw and Hermes have approvals, for commands, tools or credentials rather than for a verdict on a case |
| A crash loses and repeats nothing | Each step and its checkpoint are one database transaction | Hermes has a durable task board with retries, and OpenClaw's Lobster has pipelines that resume after an approval. We found no promise that a business record and its checkpoint are saved together. |
| The same evidence for every case | Fixed reads, so cases and versions can be compared | The model chooses its steps. That is the point of an assistant, and it makes two runs hard to compare. |
| Get better without surprises | A new version is measured, watches in shadow, passes gates, and a human promotes it | Hermes writes and changes its own skills. Asking a human first is an option, and off by default. |
| Facts apart from assumptions | Every claim has a label, and code checks its citation | Not something they set out to do |

## What we took from them

- **Limits belong outside the model.** All four say it in some form, and Hermes says it best. Here the limits
  are in the policy check and in Postgres, and no prompt is counted as one.
- **The agent never holds the keys.** NanoClaw and OpenShell add credentials at a gateway. Our
  [read-only gateway](adr/006-read-only-gateway.md) does the same for ReturnGuard and Fineract.
- **When unsure, refuse.** In NanoClaw every failure in an approval ends in "no". Here a failed read or an
  unavailable model ends with a human.
- **A closed network around the process.** NanoClaw's agents have no route except through its gateway. This
  comparison showed that nothing stopped our Worker's container from reaching other hosts. Now it can only
  reach the database and the gateway, unless a language model is switched on.
- **Small enough to read.** NanoClaw's reason to exist, and a good rule for something that has to be
  explained to an auditor.

## What we did not take

- **Skills that rewrite themselves.** Useful for a personal assistant. In risk work, a Worker that changed how
  it judges overnight could no longer explain yesterday's decision. Ours learns from
  [closed cases](precedents.md), as data a reviewer can open. It can also [suggest a version of itself](learning.md), and then a
  person decides, after the same tests as for every other version.
- **A shell, a browser and plugins.** Each is a way around every other limit.
- **Several agents.** One case takes a handful of short reads. Splitting it would add messages that can be
  lost or misread, and no speed. The second opinion that does help, the challenger, is a second judgement of
  the same evidence and not a conversation.

## Where one of them would help

- **OpenShell around the Worker process.** With a language model, the Worker's container can reach the whole
  internet, although it needs one host. OpenShell can allow exactly that host and add the key on the way.
- **OpenClaw or NanoClaw as a doorbell.** A reviewer could be told in a chat app that a case is waiting. The
  decision itself should stay in the dashboard, next to the evidence.

## If the job changed

With open questions such as "find out what is going on with this merchant", a fixed list of reads would no
longer be enough. Then a general agent makes sense for the *investigating*, in a sandbox and with read-only
tools, while deciding, approving and recording stay as they are here.

## Sources

| Project | Read at | What |
|---|---|---|
| [OpenClaw](https://github.com/openclaw/openclaw) | `5fed4e3` | [Why OpenClaw](https://docs.openclaw.ai/start/why-openclaw), [exec approvals](https://docs.openclaw.ai/tools/exec-approvals), [automation](https://docs.openclaw.ai/automation) |
| [NanoClaw](https://github.com/nanocoai/nanoclaw) | `622e16e` | [README](https://github.com/nanocoai/nanoclaw), [security model](https://github.com/nanocoai/nanoclaw/blob/main/docs/SECURITY.md) |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent) | `b75a06d` | [Security policy](https://github.com/NousResearch/hermes-agent/blob/main/SECURITY.md), and its pages on skills, the curator and the Kanban board |
| [NemoClaw](https://github.com/NVIDIA/NemoClaw) and [OpenShell](https://github.com/ai-openshell/openshell) | `a6e59ea`, OpenShell on the same day | READMEs, and NemoClaw's pages on what is out of scope and on state |
