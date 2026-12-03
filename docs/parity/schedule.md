# Parity: Schedule (`web/pages/2_🗓️_Schedule.py`) -> `web-react/src/pages/schedule/`  (admin only)

Endpoints: `GET /admin/jobs/kinds`, `GET/POST /admin/jobs`, `POST /admin/jobs/{id}/cancel`, `GET /admin/jobs/{id}/log` (SSE), and new
`GET /admin/schedule/overview`, `GET /admin/schedule/runs` (`api/routers/admin_ops.py`, view `portfolio_agent/services/views/admin_ops_view.py`).
Nothing in the tests ever starts or queues a real job: Vitest uses fakes, Playwright stubs the job POST and the dev seed only adds a finished job.

## Run controls
- [x] One button per job kind from the server list, with its icon and title (index.tsx)
- [x] While a job is queued or running the other buttons are disabled and the running kind becomes "Stop <Kind>" (tested)
- [x] Cancel (stop) posts to the cancel endpoint
- [x] 409 shows "A job is already queued or running."; 429 shows "Job limit reached (5 per hour). Try again in N minutes." from Retry-After (`describeJobError`, tested in Vitest and Playwright)
- [x] Running banner ("Morning pipeline is running...") and Refresh button
- [x] Jobs are polled every 3 s only while one is active

## Schedule cards and output
- [x] Schedule cards per batch with LATEST / FAILED highlight, last start time, cadence appended to the Morning description (phases.ts `SCHEDULE_DEF`, overview endpoint)
- [x] Live Output / Last Run Output card: phase progress view only when the latest pipeline run is running, plus the log viewer
- [x] Log tail over EventSource (GET): auto-scroll checkbox, stops on `end` or `error`, batches lines, keeps the last 1000 lines and says how many were omitted
- [x] Saved Checkpoint card (pending tickers per phase, saved-at)
- [x] Job History table (kind, status colour, requested, started, duration) with "View log"; empty state "No jobs yet. Run a job to get started."
- [x] Historical Runs table (limit 40) with run selector and the progress view for the chosen run; "News 11/12 (1 failed)" style phase summary
- [x] Loading, empty and error states for each query

## Not ported
- [ ] Runs found by scanning log files that have no pipeline_runs row (legacy runs): the API does not read log files for history
- [ ] Raw log of a past pipeline run that was not started as a job: the log path is deliberately not exposed
- [ ] Linking a phase run to its job: `JobOut` has no run id, so progress is shown for the latest running run, not "the run of this job"
- [ ] News filter breakdown parsed out of the log text
- [ ] "Running but already finished in the log" status correction
- [ ] PID display (not exposed)
