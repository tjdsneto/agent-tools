---
name: sentry
description: Fetch and analyze Sentry error reports. Use when the user shares a Sentry URL, asks about Sentry issues, or wants to investigate production errors from Sentry.
user-invocable: true
argument-hint: "<sentry-url-or-issue-id>"
---

# Sentry Error Reports

Fetch and analyze error reports from Sentry using the Sentry API via `curl`.

## Prerequisites

- `sentry-cli` installed: `brew install getsentry/tools/sentry-cli` (only for `sentry-cli login`; the API calls below use `curl`)
- A user auth token, either in `SENTRY_AUTH_TOKEN` or in `~/.sentryclirc` (created via `sentry-cli login` or manually); these are the places `sentry-cli` itself reads
- Token needs scopes: `project:read`, `event:read`, `org:read`
- Self-hosted Sentry: set `SENTRY_URL` to its base URL (default `https://sentry.io`)

## Authentication

The auth token comes from `SENTRY_AUTH_TOKEN` when it is set, otherwise from `~/.sentryclirc`:

```ini
[auth]
token=sntryu_...
```

Extract the token for API calls, without printing it:

```bash
SENTRY_TOKEN="${SENTRY_AUTH_TOKEN:-$(grep '^token=' ~/.sentryclirc | cut -d'=' -f2)}"
SENTRY_API="${SENTRY_URL:-https://sentry.io}/api/0"
```

Never echo the token or paste it into a command's output.

## API Usage

Always use `curl` with the Sentry REST API. The `sentry-cli` tool is limited to releases/sourcemaps and cannot fetch issue details.

### Base URL

```
${SENTRY_URL:-https://sentry.io}/api/0/
```

### Common Endpoints

| Action | Endpoint |
|--------|----------|
| Get issue summary | `GET /issues/{issue_id}/` |
| Get latest event | `GET /issues/{issue_id}/events/latest/` |
| List events | `GET /issues/{issue_id}/events/` |
| Get specific event | `GET /projects/{org}/{project}/events/{event_id}/` |
| List project issues | `GET /projects/{org}/{project}/issues/?query=is:unresolved` |
| Get issue tags | `GET /issues/{issue_id}/tags/` |

### Extracting Issue ID from URL

Sentry URLs follow the pattern:
```
https://{org}.sentry.io/issues/{issue_id}/?project={project_id}&...
```

Extract the numeric `issue_id` from the URL path.

### Fetching an Issue

```bash
SENTRY_TOKEN="${SENTRY_AUTH_TOKEN:-$(grep '^token=' ~/.sentryclirc | cut -d'=' -f2)}"
SENTRY_API="${SENTRY_URL:-https://sentry.io}/api/0"

# Get issue summary (title, count, first/last seen, status)
curl -s -H "Authorization: Bearer $SENTRY_TOKEN" \
  "$SENTRY_API/issues/{issue_id}/" | python3 -m json.tool

# Get latest event with full stacktrace
curl -s -H "Authorization: Bearer $SENTRY_TOKEN" \
  "$SENTRY_API/issues/{issue_id}/events/latest/" | python3 -m json.tool
```

### Parsing Event Data

The event response is large. Extract the important parts with Python:

```bash
curl -s -H "Authorization: Bearer $SENTRY_TOKEN" \
  "$SENTRY_API/issues/{issue_id}/events/latest/" | python3 -c "
import json, sys
data = json.load(sys.stdin)

# Extract exception chain
for entry in data.get('entries', []):
    if entry.get('type') == 'exception':
        for exc in entry['data']['values']:
            print(f\"Exception: {exc['type']}\")
            print(f\"Message: {exc['value']}\")
            print()
            if exc.get('stacktrace'):
                frames = exc['stacktrace']['frames']
                print('Stacktrace (app frames):')
                for f in frames:
                    if f.get('inApp'):
                        print(f\"  {f.get('absPath', '')}:{f.get('lineNo', '')} in {f.get('function', '')}\")
            print('---')

# Extract breadcrumbs
for entry in data.get('entries', []):
    if entry.get('type') == 'breadcrumbs':
        crumbs = entry['data']['values'][-10:]  # last 10
        print('\nRecent breadcrumbs:')
        for c in crumbs:
            print(f\"  [{c.get('category', '')}] {c.get('message', c.get('data', ''))}\")

# Extract request info
for entry in data.get('entries', []):
    if entry.get('type') == 'request':
        req = entry['data']
        print(f\"\nRequest: {req.get('method', '')} {req.get('url', '')}\")
"
```

## Workflow

When the user provides a Sentry URL or issue ID:

1. Extract the issue ID from the URL
2. Fetch the issue summary to understand scope (count, first/last seen, status)
3. Fetch the latest event for the full stacktrace
4. Parse and present:
   - Exception type and message
   - App-only stacktrace frames (skip vendor/framework frames)
   - Request info (method, URL, parameters)
   - Relevant breadcrumbs
   - Occurrence count and time range
5. If the user wants to investigate further, look at the codebase files referenced in the stacktrace

## Troubleshooting

- **403 Forbidden**: Token lacks required scopes. User needs to create a new User Auth Token at `https://sentry.io/settings/account/api/auth-tokens/new-token/` with `project:read`, `event:read`, `org:read` scopes.
- **404 Not Found**: Issue ID may be wrong, or token doesn't have access to that project/org.
- **No token** (no `SENTRY_AUTH_TOKEN` and no `~/.sentryclirc`): ask the user to run `sentry-cli login`, which is interactive, or to set `SENTRY_AUTH_TOKEN` themselves.
