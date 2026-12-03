# Parity: Profile (web/pages/12_Profile.py + components/investor_profile.py + notifications.py -> web-react/src/pages/profile/)

## Header, flash, status strip (GET /profile, GET /investor/options, GET /notifications)
- [x] Title "Profile" and subtitle; success flash (scrolled into view)
- [x] Pre-clearance: Required (green) / Disabled (amber)
- [x] Blackout window: "start → end" ("open" for a missing end, "none"), "active today" computed in the profile timezone
- [x] Notifications summary line (same rule as notifications_view.summary_line, computed client-side)
- [x] Last saved, formatted "%b %d, %Y %H:%M %Z" in the profile timezone (new field `updated_at` on GET /investor/options)

## Investor profile (optional, starts Moderate)
- [x] Title + badge; "Your profile" card: display name, source note, "above your quiz result" flag, description, target-allocation bars (with min–max band) and "your own allocation / profile default" note (new endpoint GET /investor/options)
- [x] Emergency reserve: number input, Save, "Reset to default ($x)" when it is your own amount, help tooltip -> POST /investor/reserve
- [x] 3-question quiz (questions from the API; unanswered = middle answer), result message incl. "your time horizon is the limiting factor" -> POST /investor/quiz
- [x] Pick a profile: radios, description, above-cap warning + "I understand — use it anyway", disabled until acknowledged -> POST /investor/profile
- [x] Custom target allocation: per-class target/min/max, running total, Save / "Use profile default" -> PUT/DELETE /investor/allocation (new)
- [x] Concentration limits: profile vs own numbers table, "My profile's limits / My own numbers" -> PATCH /profile limits_source with If-Match
- [x] Goals: list (name, type, amount, date, done), Done (If-Match row version), Remove (confirm + If-Match), add form -> /goals
- [x] "educational tool, not investment advice" caption

## Profile form (Save profile -> PATCH /profile, If-Match)
- [x] Identity: display name, base currency, timezone
- [x] Mandate limits: four numbers, read-only (showing the effective profile limits) while limits come from the investor profile, info banner; sector exclusions (GICS list plus custom names)
- [x] Compliance: employer, pre-clearance switch, blackout start/end, disclaimer checkbox with accepted-at tooltip (-> POST /profile/disclaimer, new, If-Match; stamp kept while ticked)
- [x] Prediction horizons 5d / 21d / 63d / 250d with the same help text
- [x] Client validation messages identical to _validate; 412 -> "This changed since you loaded it — reload"
- [x] "Profile saved."

## Notifications (own contacts; saved by their own buttons)
- [x] Where to reach me: sign-in email and alternate email rows (masked address exactly as the API returns it), badge Verified / Not verified yet / Opted out, Opt out / Opt back in, Remove (confirm), 6-digit code + Send code + Verify, "Add one alternate email" + Add email
- [x] Phone push: Set up, steps, topic (shown only from the setup / replace response), secrecy warning, Opt out/in, "I got it", Replace topic (confirm)
- [x] Routing grid with editable/disabled cells, "Coming later" label, tooltips, "Save routing", "Nothing changed.", "Why some switched-on alerts won't arrive yet"
- [x] Preferences: message detail, daily digest time, quiet hours + mode, min severity, conviction floor; same validation messages; "Preferences saved."
- [x] Send test email / push (disabled rules), WhatsApp/SMS note, recent notifications table + empty state
- [ ] Phone-push QR code: the API returns no QR; and the topic is not shown again after the setup response (the API deliberately never returns it from a GET). The page says so and offers "Replace topic"
- [ ] Your own sign-in address in full: the API returns it masked only (kept masked)

## Admin sections (rendered only for admins; every API route also answers 403 to a member)
- [x] Users table (email, owner, role, enabled, status "bound" / "pending first login", last_login_at) -> GET /admin/users
- [x] Invite (email, role, optional owner; blank = fresh owner id generated server-side, differs from Streamlit's LOCAL_OWNER default) -> POST /admin/users
- [x] Disable a user (select + confirm) -> POST /admin/users/{id}/disable
- [x] Access Requests: pending list, owner + role, Approve, Deny (confirm) -> /admin/access-requests (+ "N pending" / "none pending" badge, empty text)
- [ ] "Investor settings" admin editor (11 tabs: default reserve, profiles, quiz JSON, fund data, health thresholds, horizons by type, return buckets, schedule cadence, trade plan, fund sources, chat): no API endpoints exist for them and the editor is large; not ported
- [ ] "Notification settings" admin section (global settings, secret env var status, outbox with retry): no API endpoints; not ported
