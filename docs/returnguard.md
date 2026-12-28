# ReturnGuard and the Investigator

Two services with one path through them:

```mermaid
flowchart LR
    score[ReturnGuard scores a return<br>and puts it on hold] -->|Investigate this return| page["/returnguard/8137"]
    page --> case[Case: evidence, suggestion,<br>decision by a person]
    case -->|Decide the refund| refund[ReturnGuard: refund<br>approved or refused by a person]
```

## Why the code stays apart

| | ReturnGuard | Investigator |
|---|---|---|
| Work | scores one return in about 0.1 seconds | investigates for minutes or days, and waits for people |
| After a crash | the shop sends the request again | goes on from the last saved step |
| Refunds | an analyst approves or refuses them | has no way to do it |
| Sources | its own data | ReturnGuard, Fineract, and others through the gateway |

ReturnGuard's analyst login can also decide refunds. In one codebase the Worker would sit next to it. Here only
the gateway has that login, and the gateway can only read.

## How a chosen return gets its case

The feed brings ten new held returns every five minutes. With hundreds on hold, one that somebody picks could wait
for hours. So a reviewer can ask for it:

1. ReturnGuard links to `/returnguard/<return id>`. The address knows nothing else, so ReturnGuard sends no key.
2. The reviewer presses *Investigate it now*. The API saves the request in `requested_returns`.
3. The feed looks for requests every three seconds, reads the return through the gateway, and opens the case.
4. If the return is not on hold, or its score is too low for a case, the page says so.

The API never talks to ReturnGuard, and a request survives a restart. While ReturnGuard's free server is asleep,
the request waits.

Following a link must not start work, because browsers and chat apps open links by themselves. That is why
step 2 is a button.

## What both sides show

- **The same number.** ReturnGuard counts in Brazilian real, the Worker in rupees at a fixed demo rate. A case shows
  "R$207.46" as ReturnGuard does, with the rupees below it. Ranking and limits use the rupees.
- **How far the investigation is.** ReturnGuard's pages read `GET /returnguard/progress` in the browser: being
  investigated, waiting for the customer, needs your decision, or closed. No login is needed for it, so it never says
  what came out.
- **Results stay here.** *Results* shows how good the Worker's answers are. ReturnGuard's Analytics page is about
  returns, and gets one line with a link. Otherwise the same numbers would live in two places, and the
  Worker's quality would be mixed up with that of the score.

## What the link does not carry

- **Names.** They stay in ReturnGuard. Here the customer is "Customer 1107".
- **Devices, addresses and payout accounts.** ReturnGuard sends none, so links to other customers cannot be
  checked for its returns. The case says that, instead of saying that there are no links.
- **The decision.** Closing a case as fraud changes nothing in ReturnGuard. The refund is a second, separate
  decision by a person.

`INVESTIGATOR_RETURNGUARD_WEB_URL` is where the links back lead.
