# Local team pilot

The default installation uses the reserved `local` workspace on loopback with no sign-in. Team mode is optional. It keeps its own workspaces separate from existing single-user runs. Use a trusted workstation, a single Uvicorn process and synthetic or authorized nonsensitive feedback only. Keep the port private.

## Create a local panel

With the server stopped, run these commands in the activated environment in a private terminal. Store the four generated keys separately. Each command displays its key once. Do not put keys in issue reports, Git or screenshots.

```bash
transaudit add-user --workspace pilot --name owner --role manager
transaudit add-user --workspace pilot --name first --role reviewer
transaudit add-user --workspace pilot --name second --role reviewer
transaudit add-user --workspace pilot --name resolve --role adjudicator
```

Add these lines to the project's private `.env`, then start the application normally. The default session lifetime is eight hours.

```dotenv
TRANSAUDIT_TEAM_FILE=data/team.json
TRANSAUDIT_SESSION_SECONDS=28800
```

The application loads the roster at startup. Missing or invalid configured files prevent startup. A custom roster path requires `--file` on each provisioning command. Choose distinct names within a workspace. User and workspace names are 2–40 ASCII characters, starting with a letter and continuing with letters, numbers, underscores or hyphens. Run provisioning commands one at a time.

For Compose, create users in the named volume by prefixing each command with `docker compose run --rm --no-deps auditor` after building the image. A native `data/team.json` is separate from the container volume. Keep the same relative path inside the container. Restart after changing the roster.

| Role | Access |
| --- | --- |
| Manager | Upload, inspect, edit ordinary reviews, assign the independent panel, validate, export, view activity and delete runs in the current workspace |
| Reviewer | Receive only assigned candidates, their source, optional reference and blind alias. Submit one independent judgment per candidate |
| Adjudicator | See conflicting judgments with anonymous comments after both reviewers submit. Record one resolution |

1. The manager creates a complete run and chooses **Validation → Assign reviewers**. Each assignment applies to all candidates. Once submitted, assignments and ballots are fixed.
2. Use separate browser profiles or sign out between roles. Each reviewer marks **No translation error** or selects severities for the relevant categories and submits. Avoid identifying details in comments. The other reviewer cannot see this submission.
3. The adjudicator uses **Refresh** to view disagreements. Exact matches need no third vote. For an erroneous submission, document the incident and start a fresh evaluation.
4. The manager selects **Refresh** and **Evaluate panel decisions** to check coverage, then downloads **Panel labels** and **Validation JSON**. Unresolved cases remain excluded. Ordinary **Human review** corrections are separate from this panel.
5. **Activity log** shows the actor, action, UTC timestamp, run ID and operational details for starts, cancellation requests, review changes, assignments, votes, validations, exports and deletions. Deleting a run removes its rows, votes and assignments. Activity metadata remains.

## Keys and recovery

The roster contains random-key digests, names, workspaces and roles. Sessions are in memory and use a same-site HttpOnly cookie. Restart invalidates sessions. To revoke a key, stop the process, remove its entry from the protected roster and restart with a valid roster. To rotate it, retain the exact workspace, name and role when issuing the replacement. Avoid reassigning identities to other people. For a one-person roster, provision a second manager before removing the original. Protect the roster, SQLite database, environment files and backups with operating-system access controls.

```bash
transaudit backup --out backups/before-upgrade.sqlite
transaudit restore --backup backups/before-upgrade.sqlite --out data/recovered.sqlite
transaudit retention --workspace pilot --days 90
```

Backup and restore use the SQLite backup API with integrity and foreign key checks. They refuse existing destinations. Store backups in a protected location and back up the roster separately. A database copy covers every workspace. Test recovery by pointing `TRANSAUDIT_DATABASE_URL` at `sqlite:///data/recovered.sqlite` with the server stopped, then checking counts and reviews after restart. Preserve the previous database until verified. Use database-native backup tools with PostgreSQL.

Retention lists eligible run IDs by age since creation. It excludes running or judging jobs. Stop the server, review a fresh backup and the dry run, then append `--apply` only if deletion is intended. The command does not erase exported files, backups or activity metadata. Set separate retention procedures for each.

## Limits and release review

This pilot uses application-level workspace filtering in one shared database. The operator of the host and CLI has privileged access. The log is a local operational history without tamper protection. A shared browser or text that names a model can compromise blinding. This build provides no managed identity, encryption at rest, public TLS termination, centralized monitoring, or hosted isolation. Keep the service bound to loopback.

Before any broader use, arrange access and incident reviews, document lawful data use and deletion, review model licensing, test restores and revoked access, and benchmark the target server. If an incident occurs, stop the service, restrict access to files, preserve necessary logs privately, rotate affected keys, verify a known-good restore and follow the organization's notification process. Do not use patient or confidential company data in this pilot.
