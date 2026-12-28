# plane-prismatic-tour

Claude Code skills for the Plane board of the Iconic Spark workflow. One skill so far:

| Skill | Use it to |
|---|---|
| `plane-ticket` | write and create tickets that both people and agents understand |

## Install

Type in Claude Code, on any account or machine:

```
/plugin marketplace add Kyle8Bits/plane-prismatic-tour
/plugin install plane-ticket@plane-prismatic-tour
```

Claude Code then asks for two values. Everyone enters their own:

| Asked for | What to enter |
|---|---|
| Plane workspace slug | the `<slug>` in `app.plane.so/<slug>/` |
| Plane personal access token | create it in Plane → Profile Settings → Personal Access Tokens (the input is hidden) |

Then start a new session. If it did not ask, or to change a value:
`/plugin configure plane-ticket@plane-prismatic-tour`. The token is kept in the machine's credential
store, never in this repo.

Update: `/plugin marketplace update plane-prismatic-tour`, then `/plugin update plane-ticket@plane-prismatic-tour`.

## Set up

The project ID is looked up from the slug and the token; you do not enter it.

1. **Access.** Your Plane account must be a member of the workspace and the project.
2. **Once per code repo.** Open Claude Code in the repo and say: "connect this repo to Plane, project
   `<KEY>`". This writes `.plane.json`, which holds no secret; commit it.
3. **Once per Plane project.** Say: "create the missing labels on Plane".

## Use

Just say it, for example "log this bug in Plane" or "write a ticket for the Excel export".
Tickets are written in English unless you ask for another language.

| Type label (exactly one) | Meaning |
|---|---|
| `bug` | behaves differently from what was intended |
| `feature` | something new |
| `update` | changes something that already works |
| `chore` | refactor, dependencies, configuration |

Area labels (one or more): `ui`, `api`, `db`, `infra`. A bug in the interface is `bug` + `ui`.

Tickets go to **Backlog**. A person reads the ticket and moves it to **Todo**; only then may an agent start.
To skip that step, say so: "create a ticket for ... and start right away". The ticket then goes straight to Todo.
For a ticket already in Backlog: "move IFM-4 to Todo".

What each column means: [`board.md`](plugins/plane-ticket/skills/plane-ticket/references/board.md).

## Test

```bash
python3 -m unittest discover -s tests
```

The tests use a fake Plane: no real API calls, no token needed.
