# Board columns of the agent workflow

One workspace is shared; each code repo has its own project in it, with these columns. A board may not
have all of them yet: read the board before relying on a column.

`Backlog -> Todo -> In Queue -> In Progress -> PR -> UAT -> Done`, plus `Escalation` and `Cancel`.

| Column | Meaning | Moved by |
|---|---|---|
| Backlog | draft, agents ignore it | this skill creates here by default |
| Todo | approved: an agent may start | a person, or this skill when the person says to start right away |
| In Queue | picked up, waiting its turn | watcher |
| In Progress | an agent is working on it | orchestrator |
| PR | pull request into `uat`, CI and review running | orchestrator |
| UAT | merged into `uat`, deployed there | orchestrator |
| Done | on PROD | orchestrator, after a person approved the release |
| Escalation | needs an answer from a person, question in a comment | orchestrator |
| Cancel | dropped | a person |

Branch `main` holds the Done tickets; branch `uat` holds Done + UAT.

A project without UAT has no UAT column: Done then means merged into its integration branch (for example `dev`).
