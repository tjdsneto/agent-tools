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
credits. `gemini-credits.json` is synthetic: no account here has credits, so
it follows agy's documented tab-separated record for print-mode slash commands.
