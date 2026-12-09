The Cursor, Codex, and DeepSeek fixtures are synthetic/redacted response shapes,
not live account captures. The item specifies the endpoints and Codex window
fields. Cursor's top-level displayMessage and nested planUsage percentages
follow the first-hand response posted at:
https://forum.cursor.com/t/bug-report-dashboard-ui-percentages-frozen-due-to-totalpercentused-calculation-bug-in-get-current-period-usage-api/168210
Cycle timestamps and Codex numbers are synthetic. DeepSeek follows
https://api-docs.deepseek.com/api/get-user-balance (prepaid credit, not rate
windows). No credential is included. The Gemini
fixture is the shape of Antigravity's `agy usage --json` (redacted
descriptions); no credential is involved, because agy reads its own login. `gemini-no-credits.json` is the
live `agy -p /credits --output-format json` reply for an account without AI
credits. `gemini-pro.json` is the live `agy usage --json` reply for a Google AI
Pro account (a 5h and a weekly bucket per model group; an unused bucket has an
empty reset time). `gemini-credits.json` has the live `/credits` shape of that
account with a synthetic balance (the real one was 0).
