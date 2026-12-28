# Complaint portal verification

## Findings and fixes

| Area | Failure | Change |
| --- | --- | --- |
| Complaint links | The details query requested a missing department column. Database errors appeared as missing complaints. | Fetch available fields by ID or ticket number. Show separate states for missing records, denied access and failed requests. |
| Notifications | Officers in a different state could receive a link they could not open. | Use the same department and state scope for assignments, notifications, queues and detail views. Opening a notification marks it read. |
| Attachments | The preview and submission paths checked different inputs. A later attachment could escape validation. | Decode each JPEG, PNG or WebP and check it against the final category and description. Limit each file to 5 MB and each set to five. Reject mismatches and retain uncertain photos for review. |
| Routing | Unrecognized descriptions defaulted to GHMC. | Normalize Indic text, classify common local terms, and ask for a category if the issue is unclear. |
| Localization | Language controls differed across pages. Dates, notifications and staff controls retained English text. | Use a shared language list and localize common messages, labels, chart dates and forms. Preserve complaint text, names and officer remarks. |
| Location | Late geocoder results could overwrite edits. Ambiguous localities were assigned to arbitrary areas. Rapid navigation could crash Leaflet. | Keep the latest request, preserve coordinates on lookup failure, ask for missing areas, and stop map animation during teardown. |
| Dashboards | Some deployed tables, joins, comment fields and resolution columns were missing. Escalated cases could not move to In Progress in the government portal. | Load department names in batches, derive leaderboard entries from available tables, and support both comment formats. Store proof as a tagged resolution record in the JSON images array when dedicated proof fields are absent. |

## Verification

- Run `node --test tests/*.test.js` from `backend` and `npm.cmd run build` from `frontend`.
- Read-only Supabase checks covered the public feed, matching a complaint by ID and ticket number with the view counter suppressed, admin users and statistics, officer queue and leaderboard queries. The officer leaderboard had no live officer rows.
- Chrome automation used isolated test accounts, a disposable in-memory database and simulated GPS. It covered citizen filing, registration, notifications, language switching, invalid and mismatched uploads, map pinning and reset, GPS denial, comments, support toggling, filters, pagination, dashboard links, officer progress and resolution with proof, government portal updates, account administration, rejection and deletion. Public pages were also opened against the running app.
- Live GPS resolution used sample Hyderabad coordinates. A local CLIP check rejected an unrelated cat photograph for a water complaint. The model is probabilistic and can miss unrelated images. Only a successful full image and text check can mark a photo verified.
- Coverage excludes a manual click on every control, real microphone and speech output, actual device GPS accuracy, external message delivery, production writes and a successful Gemini response. Translation catalogs include machine-translated copy and need native-speaker review. Custom messages and some generated text can still appear in English.

## Local setup

Install backend dependencies after updating the project to pick up `sharp`. Start the local category model with `backend/clip_service/start_clip_service.bat` on Windows. It can use a local `CLIP_MODEL_PATH` or download the configured model. The backend defaults to port 5000 and CLIP to 5001. Supply a working `GEMINI_API_KEY` and enable the Gemini layer for full text and image verification. Restart the backend after changing its environment.

The QA session disabled scheduled escalation, email, SMS and Gemini through process settings. The backend environment file was left intact. The ordinary application uses the configured database. Use isolated data before repeating any destructive checks.
