# Proposed interfaces and contracts

This is the first shared contract for web, cloud, Pi, and ESP32 work. The **onboarding routes are implemented** (demo mode only) with schemas in [`packages/contracts/src/onboarding.ts`](../packages/contracts/src/onboarding.ts). The serial envelope, capability manifest, sensor snapshot and action request/status are **specified** as v1 schemas in [`serial.ts`](../packages/contracts/src/serial.ts) and [`device.ts`](../packages/contracts/src/device.ts) but **not implemented** on any Pi, ESP32 or cloud route. The walker assistant's routes are **specified** in [`walker.ts`](../packages/contracts/src/walker.ts) and explained in the [walker assistant guide](subsystems/walker-assistant.md). All of them are **built** (in-memory and Postgres stores, tested against a local Postgres, and deployed on Render at https://sophi.work, also reachable at https://steady-walker.onrender.com, where it was checked end to end 2026-10-23). The two turn routes were checked live on 2026-10-23 with the model the server used then; Claude answering them, with Cartesia transcribing the clip first, has not yet been checked live. Cartesia speech was checked live on the deployed server before its protocol date label was normalized to 2026-10-23. The normalized label has not been checked live. Everything else here is still a proposal. Define each new schema in `packages/contracts/`, assign a protocol version, and validate on **both** sides. Prefer generated types where practical.

## Rules shared by all transports

**Optional USB GPS:** the Pi reserves `WALKER_GPS_PORT` so its ESP32 scanner ignores that tty. A connected serial device at that path is reported as a `location.gps` part; this says nothing about satellite fix or sharing consent. `walker gps` reads one NMEA RMC fix locally. The running service samples for caregiver sharing only after `location_sharing_enabled: true` in a heartbeat response, then may include one fresh `{latitude, longitude, age_ms}` fix in a heartbeat, with `simulated: true` when it is the simulator's walk, and, while a route is on, `route` (`SharedRouteSchema`: destination, phase, metres and minutes left, the route ahead as at most 200 points, the destination's point, `simulated`; added 2026-10-25). Deploy the server before the Pi that sends `route`: an older server parses heartbeats strictly and would refuse it. The server saves only the latest fix (and the route that came with it) while sharing is on and presents it only to an approved caregiver phone (`PhoneWalkerView.location` and `.route`), for up to 60 seconds while the walker is online. `PUT /api/v1/circle/location-sharing` with `{enabled, consent: true}` is accepted only from the approved walker user's phone; turning it off or removing that phone clears the fix. Separately, when a spoken Talk turn explicitly asks for the current location, the model requests `get_location`; the cloud response carries `tool_call: {name: "get_location"}` (no coordinates in that turn). The Pi reads one fix, then sends the coordinates from the Pi to a reverse geocoder over HTTPS; its result is spoken and captioned. For distance questions the model requests `get_distance`, and the cloud reads all current validated ToF zones in the turn's Pi snapshot; unknown or stale zones stay unknown, and a bounded spoken summary uses only these tool values. Neither tool gives motor authority. The location lookup does not enable caregiver sharing or persist coordinates. The assistant sees the GPS part but never the coordinates. Nominatim is the single-prototype default, with a 1 request/second limit, a short memory cache, app identification and visual OpenStreetMap attribution beside the location caption; set `WALKER_GEOCODER_URL` to switch providers. Its nearest mapped object may have a different street address, so the spoken result always says “near.” On 2026-10-24 the u-blox 7 receiver sent valid RMC sentences at 9600 baud on the Pi, without an indoor fix; outdoor fix, spoken lookup and sharing remain unverified.

**Current weather:** a spoken question about weather near the walker may request `get_weather`. The device turn response carries `tool_call: {name: "get_weather"}` with no coordinates. The Pi obtains a GPS fix on demand, sends its coordinates directly to Open-Meteo over HTTPS and builds a bounded spoken summary from the current conditions. A missing fix or failed lookup yields an explicit unavailable line. No location sharing is enabled by this request, and neither the assistant model nor the cloud server receives these coordinates. Open-Meteo's public API requires no key for this noncommercial prototype. This path is not yet verified on the Pi.

**Walking directions** *(added 2026-10-24, [navigation guide](subsystems/navigation.md))*: a walker with a position source (the USB GPS, or the labelled simulated position) sends `navigation: {route}` on every device turn and continuation (`DeviceTurnRequestSchema`): `route` is null, or the route in progress as `RouteSummary` (the destination's name, phase, next instruction, metres to it and to the end, minutes left, `simulated`), never coordinates. Only for such a turn does the server offer the model `start_route` (with `destination`, her words, at most 80 characters, one line) and `stop_route`; an older Pi sends no `navigation` and never receives either. The response carries `tool_call: {name: "start_route", destination}` or `{name: "stop_route"}`. The Pi then searches Nominatim near her position, plans a walking route on OpenStreetMap's foot router (both over HTTPS, straight from the Pi), starts its own spoken guidance and returns a summary as the tool result. At most one route tool runs in a turn: the server ends the loop once one is in `tool_results`. Neither tool moves a motor or needs Confirm. Guidance lines are the Pi's own fixed words, spoken locally, never sent to the server as walker lines and logged by length only; guidance keeps going offline. The walker screen draws the route (`navigating` state, local only). Its page may load images only from the Pi, so the Pi's screen server answers `GET /tiles/{z}/{x}/{y}.png` (whole numbers, z 0 to 19, loopback Host and Origin rules, refused when `Sec-Fetch-Site` says another site asked) from a disk cache (`WALKER_TILE_DIR`, 200 MB cap) and fetches a missing tile from tile.openstreetmap.org with the project's user agent; offline it serves only what's cached. `WALKER_TILES=cache` never fetches, `WALKER_TILES=off` serves none, and `walker tiles --around <lat>,<lon>` warms an area (about one tile a second, at most 300). A simulated position is never put in a heartbeat, even with sharing on.

**Show on screen (2026-10-24):** a spoken question that asks Sophi to pull something up on the walker's screen may request `show_on_screen` with one `view`: `weather`, `location`, `sensors`, `message`, `parts` or `companion` (`ShowViewSchema`). The response carries `tool_call: {name: "show_on_screen", view}` and nothing else: the model names the view, never the words. The Pi offers it by sending `screen: {views}` on each device turn while a screen page is connected, listing only the views it can fill now; the server offers the tool only then, and only those views, so an older Pi never receives it. The Pi fills the card (`ShowCardSchema`, the `showing` screen state in `circle.ts`) from its own GPS lookups, sensor snapshot, held message or manifest, draws it, and continues the turn with a `show_on_screen` tool result. A caretaker message's words stay on the Pi and the screen; the result names only the sender. The `companion` view is offered only while the Pi holds a still-valid walker-user phone code; the model receives only that the code was shown, never the digits. The card stays up while Sophi answers (with the caption under it) and `SCREEN_SHOW_MS` after. Design and status: [show on screen](subsystems/show-on-screen.md).

**Tool continuation:** a device turn with a `tool_call` (read-only, show_on_screen, or one route tool) is unfinished and is not stored as a final conversation turn. The Pi executes that tool, then repeats `POST /api/v1/devices/{id}/turns` with the same `client_turn_id`, the original transcript as text, `original_audio`, and an ordered `tool_results` array. The cloud includes those results as data in the next Claude step, and may request another tool. `get_distance` runs on the cloud from validated snapshot zones; its result is returned to the Pi in `tool_results` if a later Pi tool is needed. Up to eight tool results are accepted; repeated reads are permitted when a fresh observation is needed. The cloud replaces any Pi-supplied `get_distance` text with its own current validated summary. A final reply is saved once and may open one alert-setting proposal; Confirm remains separate. Raw coordinates never appear in this contract, but location descriptions and weather summaries are sent to the cloud and Claude for a multi-tool turn. This path has not yet been run with real hardware.

**Lift requests:** a spoken device turn may end with `motion_offer: {preset: "ground" | "up"}`, `{delta_mm: N}` for a signed relative displacement of 1–800 mm. “Move up 20 mm” is relative. An absolute request such as “move to 70 mm” needs clarification because this build has no measured origin. The named `ground` and `up` trial presets remain 5 and 105 mm. The cloud sends intent, never a motor command, speed or hold lease. The Pi computes relative targets from the ESP32's stored estimate and checks its configured 5–950 mm soft range; the ESP32 checks again. A request outside that installed range is refused, even if its spoken amount is valid. Since 58dfc86 a spoken offer starts the move directly, with no Confirm target and no screen hold: the right Talk press that recorded the turn is the user initiation, and the Pi rechecks position, soft limits, faults, arm stow and link before it starts. The Pi's control loop then names the request in every lift heartbeat (`hold_source: "local_voice_request"`, `initiated_by: "talk"`) until it finishes. A left Confirm press, the screen's Stop lift (`stop_lift`), any other stop source, a fault, lost serial, a stalled Pi loop or the motion deadline stops it; a Talk press does not. Terminal and screen lift targets still need Confirm plus the screen hold. With no position sensor or end switches, a manually moved carriage, missed step or interrupted move can invalidate the estimate. On 2026-10-25 a direct supervised bench tool moved the physical carriage 5 → 10 → 30 mm upward; the Pi-mediated voice flow and travel beyond 30 mm remain unverified.

**Spoken Circle message:** a walker turn can end with `message_offer: {client_message_id, to_member_id, to_name, text}` when Claude requests `send_message`. The cloud validates the exact approved caregiver, the joined walker-user phone, and the 30-character one-line text; it has not sent anything. The Pi reads the offer aloud, then after speech plus 1.5 seconds accepts a fresh left Confirm press for 30 seconds. It POSTs `{client_message_id, to_member_id, text}` to `/api/v1/devices/{id}/messages` with its Bearer credential; the server rechecks membership and stores an idempotent Circle message (24-hour retention). Talk, offline, motion Confirm, service stop or restart discard the draft. A lost turn response is not recoverable; ask again. This is Circle in-app messaging, not SMS. The sender must check the phone if the POST times out, because delivery may have succeeded. The flow is implemented but has not yet been verified on the Pi.

**Companion code on the walker:** the authenticated `GET /api/v1/devices/{id}/messages` response optionally includes `companion_code: {code, expires_at} | null`. When no walker user has joined, the cloud creates an expiring `walker_user` invite for the paired device if none is active, then returns it; it never returns a caregiver invite. The Pi keeps it in memory, shows it under the clock on the physical ambient/home screen, and hides it at expiry using its own clock, on redemption, or when unpaired. The paired walker causes the cloud to mint the one-time code automatically. Once the walker user joins, no new owner invite is generated. No code enters model context, logs or tool results. Saying “show my companion code” uses the existing `show_on_screen` tool only while that code is active.

**Her incoming messages, read aloud** *(added 2026-10-24)*: after each heartbeat that succeeds, the Pi calls `GET /api/v1/devices/{id}/messages` with its Bearer credential. The answer (`DeviceMessagesResponseSchema`) is the newest `WALKER_MESSAGES_KEPT` (5) messages an approved caretaker sent to her phone that the server still holds, oldest first, each `{message_id, from_name, text}`: no member ids, no times, and never her own replies. It is empty when her phone isn't in. The Pi reads each new message aloud once in its own voice (Piper): "Message from Maya. Dinner at six. I'll get you." It waits while Talk is held or her turn is waiting, and while a spoken message draft waits for Confirm. Messages already there at the first answer after start or pairing are not read out. A Confirm press with nothing to confirm (no open proposal, no draft, no motion target) reads her newest message again, offline too, since the words are already on the walker. A message deleted on the server (24 hours, or a phone removed) drops out of the next answer and is neither read nor heard again; a walker that goes offline before then can still replay it until it is back online. The words never go to a model, to Cartesia, to the owner's page (they are not walker lines) or into a log (the Pi logs a `message` line by length only). The walker screen shows the words while they are read and for 20 s after (`message` state, "Press Confirm to hear it again."). It is a separate route, not a heartbeat field, so an older Pi never sees it and a newer Pi treats an older server's 404 as "no messages" and asks again after a minute. Checked 2026-10-24: unit tests, the simulator against the fake cloud (`test/sim/messages.walk`, 3 runs in a row), and the simulator against a local `next dev` server with two phones linked over HTTP (3 runs in a row). On Render (2026-10-24, circle in SpacetimeDB): the simulator paired to `steady-walker.onrender.com`, two test phones linked over the real routes, Maya's message read aloud and replayed on Confirm, then gone once her phone was removed; the walker was forgotten afterwards and every credential then got 401. Not yet run on the real Pi.

- Each event has a schema version, origin, timestamp, request/event ID, and correlation ID. Avoid embedding raw audio/images in ordinary JSON events.
- Commands have idempotency keys and explicit deadlines. A retry must not start the same motion twice.
- Acknowledgement means receipt/validation, not task completion. Completion or failure is a later event.
- Reject unknown command types or unsupported major versions. Allow only documented optional fields within a version.
- Validate length, numeric ranges, enum values, and payload size before using data. Do not treat a device's self-reported capability as sufficient authorization.
- Timestamps help ordering; use local monotonic timers for watchdogs because wall clocks can jump.

## Cloud API surface

Base path proposal: `/api/v1`. User routes require proof of who is calling: a signed-in session, or for demo sessions and the walker page, a secret in an `httpOnly` cookie. Device routes require a distinct revocable device credential bound to one device. Pairing uses a short-lived, one-time challenge; never copy a user's session cookie to the Pi.

| Route | Caller | Purpose | Status |
| --- | --- | --- | --- |
| `POST /onboarding/sessions` | User web app | Start a session with consent and chosen input mode | Built (demo) |
| `POST /onboarding/sessions/{id}/turns` | User web app or approved integration | Answer, skip or revisit a question; returns the assistant turn, the acknowledgement and the updated session with recommendations | Built (demo), text only |
| `GET /onboarding/sessions/{id}` | User web app | Restore transcript/summary/recommendation after refresh | Built (demo) |
| `PATCH /onboarding/sessions/{id}/profile` | User web app | Edit or remove one item of the draft profile ("What I understood"); recommendations are recomputed | Built (demo); the one-page demo changes answers with `revisit` instead, so no page calls it now |
| `POST /onboarding/sessions/{id}/confirm` | User web app | Confirm the reviewed selection as configuration version 1 | Built (demo) |
| `DELETE /onboarding/sessions/{id}` | User web app | Delete the session and its answers now | Built (demo) |
| `POST /onboarding/sessions/{id}/checkout` | User web app | Mock purchase of the confirmed configuration: returns a Stripe **test-mode** hosted Checkout URL. Web-only; shapes in `apps/web/src/lib/checkout.ts` | Built (demo), test mode only |
| `GET /checkout/status` | User web app | Whether the mock purchase is on (an `sk_test_` key is set) and why not | Built (demo) |
| `POST /walkers/pairing-codes` | Owner's page (`walker_owner` cookie) | A one-time 6-digit pairing code, valid 10 minutes (`PairingCodeResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `GET /walkers`, `GET /walkers/{id}` | Owner's page | The owner's walkers as status views (`WalkerStatusViewSchema`). `GET /walkers` also carries `activity` (`WalkerActivityViewSchema`), for the page only: per walker of this owner, the turns the server is working on now (`transcribing` for a clip, then `hearing`, then `voicing`) and a trace of each recent saved turn (timings, the rule code, who answered and voiced; no words). It lives in server memory, so a restart empties it; at most 10 traces a walker, each kept an hour; the key is left out when no walker has any. `GET /walkers` also carries `speech_paces` (`WalkerSpeechPaceViewSchema`, page only): each walker's speaking pace, kept off the status view because the Pi parses that strictly | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23. `activity` built 2026-10-23, tested only (not deployed). `speech_paces` built 2026-10-25, tested only (not deployed) |
| `POST /walkers/{id}/turns` | Owner's page | A typed question to the walker's assistant (`PageTurnRequestSchema` → `WalkerTurnResponseSchema`) | Built ([walker assistant](../services/cloud-api/README.md#walker-assistant)); deployed on Render, checked 2026-10-23 |
| `POST /walkers/{id}/proposals/{proposalId}` | Owner's page | Confirm or decline the open proposal (`AnswerProposalRequestSchema` → `AnswerProposalResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `PUT /walkers/{id}/speech-pace` | Owner's page | How fast Sophi talks in Cartesia's voice: `slower`, `normal` or `faster` (`SpeechPaceRequestSchema` → `SpeechPaceResponseSchema`), in force from the next line, no Confirm. A turn can change it too ("Please talk slower"). Sent to Cartesia as `generation_config.speed` 0.8 / 1 / 1.2; normal sends none | Built 2026-10-25 ([walker assistant](../services/cloud-api/README.md#walker-assistant)); tested with stubs only, not deployed or heard live |
| `DELETE /walkers/{id}` | Owner's page | Forget the walker: delete it, its turns, lines, configurations and proposals, and revoke its credential; `204`, no body | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `POST /devices/pair` | Pi | Claim a pairing code; receive the device id, a device credential (shown once) and configuration version 1 (`PairDeviceRequestSchema`, `PairDeviceResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `POST /devices/{id}/heartbeat` | Pi | Every 5 s: the capability manifest, sensor snapshot and the walker's own lines since the last one; the answer names the current configuration version and the open proposal (`HeartbeatRequestSchema`, `HeartbeatResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `GET /devices/{id}/configuration` | Pi | The current walker configuration (`ConfigurationResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `POST /devices/{id}/turns` | Pi | A voice clip (WAV, ≤ 15 s, ≤ 500,000 bytes) or text, with the current snapshot. A clip is transcribed by Cartesia (`ink-whisper`, 2.5 s limit) and Claude reads the words; the stored turn says `heard_by: "cartesia"`. A clip with no words, or one that couldn't be transcribed, gets a fixed line and no model call. Returns the answer, any proposal it opened, the reply as speech when available, and the status (`DeviceTurnRequestSchema` → `WalkerTurnResponseSchema`) | Built ([walker assistant](../services/cloud-api/README.md#walker-assistant)); deployed on Render; Cartesia speech checked there 2026-10-23 |
| `POST /devices/{id}/speech` | Paired Pi | Voice one short local line (≤ 200 characters) in the same Cartesia voice as a turn; returns `speech` or null (`DeviceSpeechRequestSchema` → `DeviceSpeechResponseSchema`). No model call or stored turn; the Pi falls back to its local voice when unavailable | Deployed on Render and checked from the paired Pi on 2026-10-24 (200, audio present); listening check pending |
| `GET /devices/{id}/messages` | Paired Pi | After each heartbeat: the newest 5 messages an approved caretaker sent to her phone, for the walker to read aloud (`DeviceMessagesResponseSchema`). `POST` on the same path sends her confirmed spoken draft (see above) | Built 2026-10-24; checked with the Pi simulator against a local server and against Render (circle in SpacetimeDB); not yet on the real Pi |
| `POST /devices/{id}/help` | Paired Pi | Ask for help (`DeviceAskForHelpRequestSchema` → `HelpResponseSchema`): `201` new; `200` the open request (this `client_help_id` is kept for it) or a repeated id, even once closed; `409 no_caretaker` keeps nothing. Walker envelope. `GET` on the same path: the open request, or the newest closed within 5 minutes, or null (`DeviceHelpStatusResponseSchema`) | Built 2026-10-24 ([help](subsystems/help.md)); tested locally, not deployed |
| `POST /devices/{id}/help/{help_id}/okay` | Paired Pi | Her second lone Confirm: closes it `okay`, `by` her phone or null with none in (`HelpResponseSchema`); `409 help_closed` carries the request. Walker envelope | Built 2026-10-24; tested locally, not deployed |
| `POST /devices/{id}/proposals/{proposalId}` | Pi | The Confirm button: confirm or decline the open proposal (`AnswerProposalRequestSchema` → `AnswerProposalResponseSchema`) | Built ([`services/cloud-api`](../services/cloud-api/README.md#walker-store)); deployed on Render, checked 2026-10-23 |
| `POST /devices/{id}/actions/{actionId}/status` | Pi | Report local acceptance, progress, completion, cancellation, or fault | Body specified (`ActionStatusReportSchema`), route not built; no route creates an action yet |

**As built (demo mode):** a session's id is in the URL; a separate secret in an `httpOnly`, `SameSite=Strict` cookie scoped to `/api/v1/onboarding` proves the caller started it, and a missing or wrong secret reads as `404`, the same as an unknown id. Sessions live in Supabase Postgres when the server has its three Supabase variables, otherwise in server memory; either way they are deleted an hour after the last change. Postgres keeps only the secret's SHA-256, and only the server reaches demo rows. Without Supabase, a production server answers `POST /onboarding/sessions` with `503 unavailable` unless `ONBOARDING_ALLOW_MEMORY_STORE=true`, because instances don't share memory. With Supabase, it also answers `503` while 500 demo sessions are live, and a turn gets `422 invalid_request` once a conversation reaches 200 turns (except `skip_rest`, so it can still be saved). Store details: [`services/cloud-api`](../services/cloud-api/README.md#supabase-store). Turn inputs are `text` (answers the current question), `answer` (`question_id`, `option_ids`, optional `text`), `skip`, `skip_rest` and `revisit`. Responses carry `ack`, a short acknowledgement (`null` when the agent's question follows straight on without one), besides `assistant_text`, which is the acknowledgement and the next question together, written to read as one chat message ("Got it, knowing what's in your way. Where will you be using your walker?"). The person's own turns are the chosen option labels, written in the first person, then any typed words; a skip records `Skip` and skipping the rest `Show me my walker` (`SKIP_REPLY`, `SKIP_REST_REPLY` in `services/cloud-api`). Typed words that also answer a later topic ("at home", typed for the first question, answers where the walker is used) mark that topic answered, so it isn't asked; editing or removing those words asks it again. Both engines apply the same rule ([covered topics](../services/cloud-api/README.md#how-the-deterministic-conversation-reads)). With `ANTHROPIC_API_KEY` (Claude) set on the server (and `ONBOARDING_ENGINE` unset or `agent`; `deterministic` turns it off), an LLM agent reads `text` and `answer` turns; the wire format is the same either way. Under the agent, `current_question` is still a bank topic (`id` from `QuestionId`) with the bank's `selection` and `text_label`, but its `prompt` and `detail` are the model's words and `options` can be a subset of the bank's, in the model's order; a multiple-choice topic can come back once as a clarifying follow-up, whose answer is added to the earlier one. A turn the model can't complete (refusal or bad reply twice, API error, 15-second deadline) is answered by the deterministic engine instead of failing, so there is no `503` for a model outage on this route. Under the agent, the assistant turns that reply to an answer carry `answered_by`: `"model"` when the model worded them, `"fixed"` when the deterministic engine answered because the model's reply didn't come through; the field is absent with the deterministic engine and on skips and revisits, which never ask the model. The web page shows a quiet note under a `fixed` reply ("Fixed questions: the model's reply didn't come through"), so a fallback turn is never passed off as the model's; a `model` reply has no note since 2026-10-25. Because a model turn takes seconds, a turn's save is conditional on the revision it started from (one Postgres transaction with the Supabase store): of two overlapping turns, the second gets `409 revision_conflict`, and a retried `client_turn_id` gets the stored response. Details: [`services/cloud-api`](../services/cloud-api/README.md#onboarding-agent). Errors use `{ "error": { "code", "message", "trace_id", "session"? } }`; a `409 revision_conflict` includes the current session so the client can recover.

**Voice in onboarding (built 2026-10-25; hasn't run against live Cartesia from the page yet).** Two routes beside the session routes, used by the home page when the server has `CARTESIA_API_KEY`:

- `POST /api/v1/onboarding/voice/hear`: body `audio/wav`, 16 kHz mono 16-bit PCM, at most 30 seconds. Answers `{ "text": "…" }` with Cartesia's words (`""` when it made none out). The page then sends the words as an ordinary `text` turn, so a spoken answer and a typed one look the same to the session and the engine.
- `POST /api/v1/onboarding/voice/speak`: body `{ "text" }`, 1 to 600 characters (a reply the page is showing). Answers `audio/wav`, 24 kHz mono 16-bit, in Cartesia's Sonic voice (the walker's stock voice, or `CARTESIA_VOICE_ID`).

Both answer `503 unavailable` without the key or when Cartesia fails, `403 unauthenticated` to a request a browser marks as from another site (`Sec-Fetch-Site`), and `429 rate_limited` after 40 requests a minute from one address. Bad input is `400`, `413` or `415 invalid_request`. They need no session, since the first answer can be spoken before one exists, and they store nothing: the clip and the reply text go to Cartesia and the result goes straight back. Code: `apps/web/src/server/voice.ts` and `apps/web/app/api/v1/onboarding/voice/`.

**Sign-in and ownership (as built):** the onboarding routes take either of two proofs, and the session's `kind` says which one owns it.

- **Signed in** (Supabase Auth, passwordless): `/login` emails a one-time code and a link (`/auth/confirm`, which redeems it only when its **Sign in** button is pressed); either sets the Supabase session cookies (`sb-…-auth-token`, `httpOnly`, `SameSite=Lax`, `Secure` in production). `proxy.ts` refreshes an expiring access token before each page. Route handlers verify the user with `getClaims()` and read and write account sessions through a database client carrying that user's own token, so Postgres row-level security applies. An account session (`kind: "account"`) is reachable by its owner from any device and by nobody else; signed out, it reads as `404`.
- **Demo** (no account): the session secret in the `walker_demo` cookie, as above. A demo session needs that cookie even when the visitor is signed in, and a signed-in user's id never opens someone's demo session.
- Which kind `POST /onboarding/sessions` creates is decided by the consent the page showed (the one-line notice under the demo's text box), not by whether the visitor happens to be signed in at that moment.

Account pages that aren't part of this API: `/setups` lists a signed-in user's confirmed setups (newest first) with **Delete setup** (deletes the setup and its session) and **Delete my account** (deletes the Supabase user, which cascades to every row). Both are server actions that check the user first.

**Start request consent:** `consent` is `{ "demo_data_notice": true }` or `{ "account_data_notice": true }`, naming the notice the start screen showed, and it picks the session's `kind` (`demo` or `account`), so a session is never kept longer than its notice said. `account_data_notice` needs a signed-in user (`401 unauthenticated` otherwise). A confirmed `configuration.source` is `demo` or `account`; account setups are numbered 1, 2, 3… per user.

An external caller (including a future Codex tool or another app) can call the onboarding agent through the same authenticated session/turn routes. Build a narrow server-side wrapper or OpenAPI description that exposes `start_onboarding`, `send_onboarding_turn`, `get_recommendations`, and `confirm_selection`. The wrapper must pass the end user's auth, never a broad service key. There is no public anonymous tool that can read another person's profile. A demo integration may use ephemeral sessions with no persistent personal data.

Example text turn request:

```json
{
  "client_turn_id": "c38d8b0d-1d17-4baf-9341-f9f93a83b50b",
  "input": { "type": "text", "text": "I have trouble gripping small objects." },
  "last_seen_revision": 2
}
```

Example response (or final streamed event):

```json
{
  "session_id": "session-id",
  "revision": 3,
  "assistant_text": "Would help with picking up objects be useful, or would you rather focus on walker controls?",
  "profile_patch_proposal": { "goals": ["pick up small objects"] },
  "recommendations": [
    { "module_id": "manipulation.arm", "status": "consider", "reason": "Could help with a specific grasping task", "limitations": ["Needs supervised operation"] }
  ],
  "needs_user_confirmation": true
}
```

The profile patch is a proposal until confirmed. Use server-side session revision checks to avoid two tabs overwriting each other. Never place unverified model text directly into a device configuration.

**Walker assistant routes (built; deployed on Render 2026-10-23).** The Pi and the owner's page use separate proofs: device routes take `Authorization: Bearer <credential>`, where the credential is 32 random bytes in base64url, shown once at pairing, with only its SHA-256 kept. Page routes take the `walker_owner` cookie (`httpOnly`, `SameSite=Strict`, path `/api/v1/walkers`). Neither works on the other's routes, and an unknown or someone else's id reads as `404`, the same either way. Errors use `{ "error": { "code", "message", "trace_id", "proposal"? } }` with the codes in `WalkerErrorCodeSchema` and the HTTP status for each in `WALKER_ERROR_STATUS` (`400` invalid request or pairing code, `401`, `404`, `409` walker limit or proposal closed, `429` pairing locked or rate limited, `503`). A Pi that gets `401 unauthenticated` asks to be paired again. `GET /api/v1/health` (no proof) answers `200` once the walker store is ready and `503` while its database can't be reached; Render uses it as the health check. On Render the wrong-code lockout is keyed on Cloudflare's `CF-Connecting-IP` (an IPv6 client by its /64), because a client can forge the leftmost `X-Forwarded-For` entry there; the window slides, lifting 10 minutes after the oldest of the 5 wrong tries. `POST /walkers/pairing-codes` refuses a request another site made the browser send (`Sec-Fetch-Site`), so no other page can replace the owner cookie. Turns are idempotent by `client_turn_id`. The only change a turn can propose is the walker's alert cues (`cues_change`), confirmed by id from the walker's Confirm button or the page, never by voice. Rules: [walker assistant guide](subsystems/walker-assistant.md#the-shared-nouns).

## Sophi Circle and the walker screen (mostly proposed; the lean two-phone server is built)

**Status.** Built: the server side of the lean two-phone app (next subsection), with its tables, routes and tests. Its app screens and the owner page's "Add a phone" are separate pieces. Everything after that subsection is proposed, not built: the schemas are in [`circle.ts`](../packages/contracts/src/circle.ts) and tested as schemas only, and no route, table or page uses them yet. The exception is the walker screen's local contract: the Pi's walker service serves the screen page on 127.0.0.1 with the walker's own states (obstacle, listening, thinking ("One moment", added 2026-10-24), answering, Sophi's offer, Done, offline, not set up, the clock), drawn by [`packages/walker-screen`](../packages/walker-screen/README.md) and run in the simulator ([devices/pi README](../devices/pi/README.md#the-walker-screens-page)); the circle's own screen states are not built. The lean app added `walker_user` to `CircleRoleSchema`, so that role now also appears in the unbuilt v1 shapes that use it (members, invites, joins); the v1 member home (`MemberHomeResponseSchema`) doesn't describe it.

### Built now: the two-phone app (lean)

Two phones for the demo: her own phone (role `walker_user`, a simple mode with big tiles and no typing) and a caretaker's (`caregiver`). Shapes are in `circle.ts` under "The two-phone app"; the service is [`services/cloud-api/src/walker/circle.ts`](../services/cloud-api/src/walker/circle.ts); the phone tables are migration `0003_walker_circle_phones` and the location fields are migration `0004_walker_location_sharing`. The Pi has no join code. It reads (`GET /devices/{id}/messages`) and, after Confirm, sends (`POST`) messages through the device routes above; the optional GPS heartbeat extension is separate.

| Route | Proof | Request → response | Notes and errors |
| --- | --- | --- | --- |
| `POST /walkers/{id}/circle/invites` | `walker_owner` cookie | `AddPhoneRequestSchema` (`name` up to 12 characters, `role` `walker_user` or `caregiver`) → `201` `CreateInviteResponseSchema` | "Add a phone". A 6-digit code, 10 minutes, one use, shown on the owner's page only. Refuses a cross-site request (`Sec-Fetch-Site`). `409 circle_full` at 8 phones or 4 open codes, or a second phone of hers (one per walker; a new code for her phone replaces her earlier unused one) |
| `GET /walkers/{id}/circle` | `walker_owner` cookie | → `OwnerPhonesResponseSchema` (`members`, open `invites` with codes, `joins` waiting for approval) | No messages |
| `POST /walkers/{id}/circle/joins/{member_id}` | `walker_owner` cookie | `ApproveJoinRequestSchema` (`consent.walker_user_agreed: true`) → `{ member }` | Approves a waiting caretaker. The page shows `caregiverConsentLine(...)` beside Approve. Approving one already in answers `200` with it again; `404` when it is gone (lapsed after 5 minutes, removed). Refuses a cross-site request |
| `DELETE /walkers/{id}/circle/members/{member_id}` | `walker_owner` cookie | → `204` | Removes a phone, or declines a waiting caretaker. Every message to or from it is deleted at once; its cookie then answers `401` |
| `POST /circle/join` | none (sets `walker_member`) | `JoinCircleRequestSchema` (`code`, `consent.circle_data_notice: true`) → `201` `PhoneHomeResponseSchema` | Her phone is `member` at once; a caretaker is `waiting` until the owner approves (5 minutes, `PHONE_JOIN_TTL_MS`), then `no_answer`. Wrong codes: `400 invite_code_invalid`, then `429 invite_locked` after 5 within 10 minutes from one address (pairing's limits, its own count). Refuses a cross-site request. A phone that joins again leaves its old membership once the new one is in |
| `GET /circle` | `walker_member` cookie | → `PhoneHomeResponseSchema` | `help`: the walker's open request or one closed in the last 5 minutes (her phone and approved caretakers); an approved caretaker's answer that carries an open one adds that phone to `shown_to`. `waiting`, `no_answer` or `member`: the walker's name, Online/Offline, simulator, the alerts in force, `battery: "not_measured"`, part health for a caretaker only (null on her phone), the people in, and the messages to or from this phone (oldest first). When sharing is on, a caregiver sees one recent GPS fix or `location: null`; when off, location fields are omitted. No conversation, walker lines, or zones. |
| `PUT /circle/location-sharing` | approved `walker_user` member cookie | `{enabled: true, consent: true}` or `{enabled: false}` → `{enabled}` | Enables or revokes caregiver GPS sharing. Off by default; each change erases the prior fix. Caregiver and waiting member cookies cannot call this route. |
| `POST /circle/help` | her approved phone's `walker_member` cookie | `PhoneAskForHelpRequestSchema` → `201` new / `200` the open one or a repeat, `HelpResponseSchema` | `403 not_allowed` from a caretaker or a waiting phone; `409 no_caretaker` keeps nothing. Built 2026-10-24 ([help](subsystems/help.md)), not deployed |
| `POST /circle/help/{help_id}/coming` | an approved caretaker's cookie | no body → `HelpResponseSchema` | "I'm on my way", each phone once; repeating changes nothing. `403` from her phone or a waiting one, `404` unknown or another walker's, `409 help_closed` with the request. Built 2026-10-24 |
| `POST /circle/help/{help_id}/okay` | an approved phone's cookie | no body → `HelpResponseSchema` | Her phone: `okay`; a caretaker: `with_her`. The first close wins; later answers get `409 help_closed` with the request. Built 2026-10-24 |
| `POST /circle/messages` | `walker_member` cookie | `PhoneSendMessageRequestSchema` → `201` `PhoneSendMessageResponseSchema` | A caretaker sends `{ client_message_id, text }` (1 to 30 characters, one line) to her phone; her phone sends `{ client_message_id, preset, to_member_id }` (`okay`, `call_me`, `on_my_way`: `PRESET_REPLIES`) to one caretaker. `403 not_allowed` for the other shape or a phone still waiting; `404` when there's no one to send to. Idempotent by `client_message_id`; a retry of one the 20-message limit cleared gets `409 message_limit`. A walker keeps its newest 20; each is deleted 24 hours after sending |

The walker's Bearer credential works on none of these, the owner cookie only on the owner routes, and the member cookie (`httpOnly`, `SameSite=Strict`, `Secure` in production, path `/api/v1/circle`) only on the phone routes. Errors use the circle envelope (`CircleErrorSchema`). The log has the route, the walker id on owner routes, status and time, and for a message its length; never names, codes, cookies, coordinates or message text. GPS sharing is a separate optional extension to this lean app, described above; a valid outdoor fix and caregiver display have not been checked on hardware.

**Lean compromises, on purpose.**

- **A caretaker's join is approved on the owner's page, not by her Confirm on the walker.** The deployed Pi has no way to show or accept a join without changing a shape it parses, so the owner approves only after asking her, and the page says so in the consent line. Her own phone joins on the owner's code alone. The v1 rule below ("only the walker's device credential can accept a join") is not met by this lean version, and the demo must not claim it is.
- **No "Suggest an alert change" route.** Routing a caretaker's suggestion through today's proposal path isn't clean: `walker_proposals.client_turn_id` is `NOT NULL` and documented as the turn that made the offer (the Pi declines offers from turns it never heard by that id), the owner's page would show it as "Sophi offers" with its own Confirm button (an owner-page accept, and a person's suggestion credited to the agent), and a model offer from her own Talk turn supersedes any open one. A caretaker can send a message instead ("Try short sounds?"), and she can ask Sophi, whose offer she confirms on the walker as today.
- **Messages have no delivered or read state, and no times on the phones.** A walker keeps its newest 20 rather than refusing a new one, so a rehearsal never fills it. A message cleared by that limit keeps only a short record (no text) until its 24 hours are up, so a retried send of it answers `409 message_limit` instead of saving it again.
- **Consent is checked, not stored.** The join's `circle_data_notice` and the owner's `walker_user_agreed` must be `true` for the request to pass, but neither is kept: there is no audit trail of who agreed or when, and nothing should claim one.
- **Re-joining.** A phone that joins again with a new code leaves its old membership (and its messages) only once the new one is in: at once for her own phone, on approval for a caretaker. Until then the old membership stays, though the phone now holds the new cookie; the owner can remove it.
- **Deletion is real.** Expired messages and codes, and joins lapsed a day ago, are deleted from storage by the walker's own sweep (at server start and with heartbeats and page reads, at most once a minute per server process), not only hidden from views.
- **At the venue, run the demo phones on cellular.** Phones behind one public address share the wrong-code lockout (5 wrong codes lock both for 10 minutes), and on Postgres two joins from one address at the same moment get `429 rate_limited` for the second. Off Render every caller shares one lockout, as pairing does.

### The live camera (added 2026-10-24)

A caretaker's phone can watch the walker's camera live while her own phone shares it. Shapes are [`camera.ts`](../packages/contracts/src/camera.ts); the relay is [`services/cloud-api/src/walker/camera.ts`](../services/cloud-api/src/walker/camera.ts); the Pi's side is `devices/pi/src/camera/` ([Pi guide](../devices/pi/README.md)). In plain words: the server is a relay that holds only the newest picture, the Pi opens its camera only while someone is watching, and the phone reads a stream of JPEG pictures.

| Route | Proof | Request → response | Notes and errors |
| --- | --- | --- | --- |
| `GET /devices/{id}/camera?source=camera\|test_pattern` | walker Bearer credential | → `{ wanted }` | A long wait: answers at once when a caretaker is watching, else `wanted: false` after 25 s (`CAMERA_WAIT_MS`) and the Pi asks again. Each wait (and each frame) marks the walker's camera link fresh for 35 s, which is how the phones know a camera is there. `401`/`404` as every device route |
| `POST /devices/{id}/camera/frames` | walker Bearer credential | body: one JPEG, `Content-Type: image/jpeg`, header `X-Walker-Camera-Source` → `{ keep_sending }` | At most 256 KB, must start with SOI and end with EOI, else `400`. Kept only while someone watches; `keep_sending: false` tells the Pi to close its camera. Not logged per frame (only failures) |
| `GET /circle/camera` | approved `walker_member` cookie | → `CameraStatusViewSchema` | `sharing`, `can_change` (her phone), `can_watch` (a caretaker, while sharing), `walker_camera` (online, link fresh), `source`, and `watching` (names of the caretakers watching now). `403 not_allowed` for a caretaker still waiting for approval |
| `PUT /circle/camera` | her own phone's cookie | `{ enabled: true, consent: true }` or `{ enabled: false }` → `{ enabled }` | `403 not_allowed` from a caretaker. Refuses a cross-site request |
| `GET /circle/camera/live` | an approved caretaker's cookie | → `multipart/x-mixed-replace; boundary=walker-camera-frame` | Each part: `Content-Type`, `Content-Length`, `X-Frame-Seq`, `X-Frame-Source`, `X-Frame-Age-Ms`, the JPEG. A part goes out only when a newer frame arrives. `403 not_allowed` before the stream starts while sharing is off or from her own phone; `429 rate_limited` past 8 open watches. Ends when sharing turns off, either phone is removed (re-checked every 5 s), the phone hangs up, or after 5 minutes (`CAMERA_WATCH_MAX_MS`) |

**Consent, retention and access.** Sharing starts off, and only her own phone can turn it on, with a tap on "Share my camera with approved caretakers" (`consent: true`); her phone shows who is watching on every screen, and the caretaker's consent line now says the caretaker can watch the camera only while camera sharing is on. The owner's page never sees a frame. Nothing is recorded: the server keeps the newest frame of each walker in memory only while someone watches, drops it when the last viewer leaves or sharing turns off, and never writes a frame to the database, disk or a log (the log has one line per sharing change and one per watch: the walker id, how many frames, how long, and why it ended). Sharing itself is in server memory, so a server restart turns it off; it also turns off when her phone leaves the circle.

**Lean compromises, on purpose.** One server process (Render runs one instance; with more, a phone and the walker could reach different relays). No walker-screen indicator yet: people near the walker can't see that the camera is live; only her phone shows it. JPEG over HTTPS rather than WebRTC: simpler through Render's proxy, at the cost of bandwidth (about 40 to 90 KB a frame at 640 x 480, so up to about 0.9 MB/s at 10 frames a second; an estimate, not measured on the walker) and some latency. The simulator sends ffmpeg's test pattern, labelled "Test pattern" on the phone and never called a camera.

**Checked (2026-10-24, on a Mac, not on the Pi or its cameras):** `next dev` with the memory store, and the Pi simulator (`walker simulate --camera test-pattern`, ffmpeg 8.1.1's generated picture) paired to it. Scripted: Maya's watch got its first frame 988 ms after asking with the camera closed (ffmpeg starting) and 355 ms on a later watch, then 9.7 frames a second, about 22 KB each, numbers rising, none older than 1 ms when sent; Rose's status listed Maya while she watched and nobody after; the simulator logged "camera off reason=nobody_watching" within a second of the watch ending, and no ffmpeg was left running. In the browser pane at 390 x 844, Maya's phone: "Camera sharing is off" before Rose shared; Watch live showed the picture at about 10 frames a second with "Live" and the Test pattern tag; stopping the simulator dimmed it to "No new picture for 5 seconds" (announced once) and restarting it brought "Live" back; Rose turning sharing off ended the watch with "Rose turned camera sharing off." and focus on Watch live. Rose's phone: the sharing card, and "Sam is watching your walker's camera now." at the top of every screen, light and dark. Not yet: the Pi, its InnoMaker cameras (whether their MJPEG omits the Huffman tables, their real sizes and rates, USB bandwidth with three open), Render (whether its proxy passes the stream frame by frame), a real iPhone, VoiceOver.

### The care circle on SpacetimeDB (added 2026-10-24)

When the server has the four `SPACETIME_*` settings below, the circle's state lives in a SpacetimeDB database (`sophi-care`, the TypeScript module in [`services/care-db`](../services/care-db/README.md)) instead of in Postgres or memory: the phones, the one-time codes, caretakers waiting for approval, the messages, and the wrong-code tries. Every change to it is one SpacetimeDB transaction, and the phones and the owner's page get each change pushed to them over a WebSocket the moment it is committed, instead of asking the server every 2 or 3 seconds. Without those settings nothing changes: the circle stays in Postgres or memory, as above.

**Who calls what.**

- **Sophi's server keeps every route above, unchanged.** It still checks the cookies, the request shapes, the consent ticks, and who may send what (`CircleService`). Its `CircleStore` becomes `SpacetimeCircleStore`, which calls one SpacetimeDB procedure per store step over HTTP (`POST <uri>/v1/database/<db>/call/<procedure>`). Each procedure is one transaction with the same rules as the memory and Postgres stores, and returns its result as JSON. Expected outcomes (a wrong code, a full circle, a message already cleared) come back as results, never as errors, because an error thrown inside a procedure answers `500`.
- **What stays with the walker:** the walker's own rows (pairing, heartbeats, configurations, turns) stay in Postgres. So does the GPS sharing setting and fix, because the heartbeat reads them. When her phone is removed, or replaced on approval, SpacetimeDB reports it and the server turns sharing off. When the owner forgets a walker, the server deletes its circle in SpacetimeDB after Postgres.
- **The phones and the owner's page** each ask the server for a short-lived token (`POST /circle/live` with the `walker_member` cookie; `POST /walkers/{id}/circle/live` with the `walker_owner` cookie), connect to SpacetimeDB with it, and subscribe to their views. They still send through the server's routes. The live part replaces polling for the circle: a phone renders its people and messages from its views, and refreshes from `GET /circle` when its membership changes or every 10 seconds for the walker's status (online, alerts, parts, GPS). The owner's page refreshes its list the moment its views change.

**Proof of identity: JWTs signed by Sophi's server.** The server signs ES256 JWTs with `SPACETIME_JWT_PRIVATE_KEY` and publishes the public key as an OpenID issuer at `<SPACETIME_ISSUER>/.well-known/openid-configuration` and `/.well-known/jwks.json`. SpacetimeDB fetches those and checks each token's signature; the module checks the issuer and the audience (`sophi-care`) against its `config` row, and the subject:

| Subject | Who | Lifetime | What it can do |
| --- | --- | --- | --- |
| `sophi-server` | the server itself | 1 hour, renewed by the server | call the procedures; it never opens a WebSocket |
| `member:<member_id>` | one phone, waiting or in | 1 hour; the phone asks for a new one when it reconnects | subscribe to `my_membership`, `my_people`, `my_messages`, `my_help` |
| `owner:<device_id>` | the owner's page for one walker | 1 hour, as above | subscribe to `owner_members`, `owner_invites` |

A connection without such a token is refused. A token stays valid until it expires even after its phone is removed, but the views read the membership on every change, so a removed phone's views empty at once.

**The views.** The tables are private: no client can subscribe to them. Each view finds the caller's subject from the `session` row that `clientConnected` wrote for its identity, and returns only that caller's circle. `my_membership` is this phone's own row (it changes from `waiting` to `member` the moment the owner approves). `my_people` and `my_messages` are empty until the phone is in, and never include cleared messages. `my_help` (added 2026-10-24) gives a phone that is in one row per help request of its walker, `{ help_id, rev }` only; `rev` goes up on every change the phones can see, and the phone then fetches `GET /circle`. No view returns the cookie hash, the invite digits, or another walker's rows. Expired rows leave the views when the sweep deletes them (the server's sweep, and the module's own every minute), so one may show for up to a minute after its time.

**Settings** (server only): `SPACETIME_URI` (such as `https://maincloud.spacetimedb.com`), `SPACETIME_DATABASE` (`sophi-care`), `SPACETIME_ISSUER` (the server's public origin, such as `https://steady-walker.onrender.com`; the deployed module still uses that one, even though the site's main address is now `https://sophi.work`), and `SPACETIME_JWT_PRIVATE_KEY` (a P-256 private key, PKCS#8 PEM; a secret, generated by `node scripts/care-db.mjs keygen`). After publishing the module, its publisher runs `configure` once with the issuer and audience; until then nobody can connect or call it.

**Limits of this version.**

- **Two systems, two writes.** A circle change and the walker's GPS setting are in different databases. Turning sharing on checks her membership in SpacetimeDB and then writes Postgres, and checks again after the write, switching sharing back off if her phone was removed in between.
- **Join lockout keys** are the server's keyed hash of the client address, as before; they are kept in SpacetimeDB for 10 minutes. The Postgres `busy` answer (two joins from one address at once) doesn't exist here, because SpacetimeDB runs transactions one at a time.
- **Free Maincloud** pauses a database after a week without use; the first connection then wakes it in about a second.
- **When SpacetimeDB can't be reached** the phones and the owner's page can't load or change the circle (`503 unavailable`), but the walker keeps working: `GET /health` stays `200` and reports `care_db: "unreachable"`, a turn waits at most 1.5 s for the circle's people and goes on without them, and the walker's sweep skips the circle (the module sweeps itself every minute).
- **SpacetimeDB fetches the server's key from the server**, so while the server is starting or asleep a new connection or call waits for it.
- **A phone's token is visible to the page's scripts** (unlike the `httpOnly` cookie). It lasts an hour and can only read that phone's own views. An open connection stays open past its token's expiry; the views still check the membership on every change.
- **Refusals:** the connect check refuses with `403`; a procedure called by anyone but the server answers `500` ("fatal error"), with no data.
- **Forgetting a walker** deletes its circle in SpacetimeDB first and then the walker, so a failure leaves a walker with an empty circle, never a circle with no walker. Half-set `SPACETIME_*` settings are logged and ignored, never a reason for the server not to start.

**What it is.** The walker's own screen belongs to the person who walks with it ("Nan" below). Family and caregivers join her circle from a web app on their phones. Family can send short messages and suggest one change at a time to her screen or to Sophi's voice. Nothing reaches her walker until she presses Confirm on it. This proposed screen and messaging system remains separate from the walker assistant. The GPS extension above deliberately adds optional heartbeat fields; deploy the updated Pi before a server that sends `location_sharing_enabled` because the earlier Pi parsed responses strictly.

**The rule everything rests on: only a call made with the walker's device credential can accept a join or a suggestion.** That call comes from the handle's Confirm or the screen's Confirm button, both through the Pi. No owner-cookie or member-cookie route accepts anything, so the rule holds by construction. The cloud piece adds a test that an owner-cookie accept is refused.

### Callers and proofs

| Caller | Proof | Path prefix |
| --- | --- | --- |
| The walker (Pi) | `Authorization: Bearer <device credential>`, as today | `/api/v1/devices/{id}/circle` |
| The owner (the browser that paired) | The `walker_owner` cookie. Its path is `/api/v1/walkers`, so owner routes must sit under it | `/api/v1/walkers/{id}/circle` |
| A member (family or caregiver), in the web app | A new `walker_member` cookie: `httpOnly`, `SameSite=Strict`, `Secure` in production, path `/api/v1/circle`. It holds a random secret, and the server keeps only its SHA-256. One membership per browser | `/api/v1/circle` |

None of the three proofs works on another's routes. An unknown id, or one that belongs to someone else, reads as `404`. Errors use `{ "error": { "code", "message", "trace_id", "item"?, "settings"? } }` with `CircleErrorCodeSchema` and `CIRCLE_ERROR_STATUS`. This is a separate list, so `WalkerErrorCodeSchema` is unchanged:

- `400` `invalid_request`, `invite_code_invalid`
- `401` `unauthenticated`
- `403` `not_allowed` (a caregiver sending or suggesting)
- `404` `not_found`
- `409` `circle_full`, `walker_offline`, `suggestion_waiting` (with the member's own waiting suggestion, as the same projection the member routes return), `unchanged`, `item_closed` (walker only: with the item as it stands), `settings_conflict` (walker only: with the current settings), `message_limit`
- `429` `invite_locked`, `rate_limited`
- `503` `unavailable`

### Routes

Device routes (the walker):

| Route | Request → response | Notes and errors |
| --- | --- | --- |
| `GET /devices/{id}/circle` | → `CircleFeedResponseSchema` | Polled every 2 s (`CIRCLE_FEED_POLL_MS`). Carries `device_id`, her settings and voice, the owner's name, her members, every live message for this walker (oldest first), and at most one waiting item: a suggestion or a join, oldest first. The rest wait their turn on the server. See "The feed" below |
| `POST /devices/{id}/circle/items/{item_id}` | `AnswerCircleItemRequestSchema` (`accept` or `ignore`) → `AnswerCircleItemResponseSchema` (the item, settings, voice) | The only accept. Accepting a screen change adds a settings version, or names the current one if her settings already had that value. Accepting a voice change sets the voice. A join is accepted on her second press. `ignore` is her Not now tap, or a join whose second press never came. Anything not waiting gets `409 item_closed`, so a retried accept that already won sees `accepted`. A `404` means the item is gone (its member was removed or left): the Pi shows and says "Nothing changed." |
| `PUT /devices/{id}/circle/settings` | `OwnSettingsRequestSchema` (`base_version`, all five choices, voice) → `OwnSettingsResponseSchema` | Her own change from My screen, or "Change it back". An old `base_version` gets `409 settings_conflict` with the current settings; the walker puts her change on top and sends it again (her last press wins) |
| `DELETE /devices/{id}/circle/members/{member_id}` | → `204` | She removed someone (two taps on her screen). Deletes their messages and suggestions at once |
| `POST /devices/{id}/circle/messages/{message_id}/opened` | No body → `MessageOpenedResponseSchema` | She opened it (by Confirm or the Read it button), or it was read aloud on arrival because she turned that on |
| `POST /devices/{id}/circle/screen` | `ScreenReportRequestSchema` → `204` | Sent whenever a field changes, and retried until it gets a 2xx. It says whether a screen page is connected, the settings version the page last drew, whether a change of hers was pending on top of it, and the message ids the walker holds (those read as delivered). `settings_version_drawn` is null while a change of hers is pending (what's drawn then is no server version), so a member's "On the walker", which comes only from it, can never claim something her screen isn't showing. Which item is on her screen is never sent: nothing in the cloud needs it, and it would say what she is doing |
| `GET /devices/{id}/circle/voices/{voice}/sample` | → `VoiceSampleResponseSchema` (WAV, as `SpeechSchema`) | "This is how I'd sound." in that voice, synthesised once and cached on the server. Played when a voice suggestion is on screen |

Owner routes (the /walker page):

| Route | Request → response | Notes and errors |
| --- | --- | --- |
| `POST /walkers/{id}/circle/invites` | `CreateInviteRequestSchema` (the person's name, up to 12 characters; their role; the owner's own name, which is how the walker names the owner) → `CreateInviteResponseSchema` | A one-time 6-digit code, good for 10 minutes (`CIRCLE_INVITE_TTL_MS`). An active code for the walker user’s own phone also appears on the walker home screen; caregiver codes stay on the owner page. Refuses a request another site made the browser send (`Sec-Fetch-Site`), as pairing codes do. `409 circle_full` at 8 members or 4 open invites |
| `GET /walkers/{id}/circle` | → `OwnerCircleResponseSchema` | Members, open invites (with their codes) and joins waiting for her. No messages or suggestions: those are hers |
| `DELETE /walkers/{id}/circle/members/{member_id}` | → `204` | The same as her own removal |
| `DELETE /walkers/{id}/circle/invites/{invite_id}` | → `204` | Cancels an unused code |

Member routes (the web app):

| Route | Request → response | Notes and errors |
| --- | --- | --- |
| `POST /circle/join` | `JoinCircleRequestSchema` (the code, and the notice the app showed) → `MemberHomeResponseSchema` (`waiting`) | Needs no cookie, and sets one. Refuses a request another site made the browser send (`Sec-Fetch-Site`), as pairing codes do, so no other page can replace the member cookie. The member's name and role come from the invite, never from them. Wrong codes share the pairing lockout's limits (`PAIRING_MAX_WRONG` within `PAIRING_LOCK_WINDOW_MS`, keyed the same way): `400 invite_code_invalid`, then `429 invite_locked`. Redeeming a code makes a join item for her walker, which lapses after 5 minutes |
| `GET /circle` | → `MemberHomeResponseSchema` | One of `waiting`, `no_answer` (then the cookie stops working) or `member`. A member sees the walker's name (null when it has none: the app then says "the walker"), Online/Offline and last seen, and the alerts in force. Family also see her screen's choices and voice, current and as last drawn on the walker, with no versions or times (the app's "as of" comes from `last_seen_at`); caregivers see part health instead, and the response is refused if it carries both or neither. Members get projections, not the server's rows: their own suggestions as `{item_id, change, created_at, expires_at, outcome}` (no item state, so not whether she tapped Not now) and their own messages with an `outcome` word only (no delivered or opened times). Both see her circle's names. Never her conversation, location, activity or what is on her screen. The app polls it every 1.5 s while something is waiting, otherwise every 5 s |
| `POST /circle/suggestions` | `CreateSuggestionRequestSchema` (one change: `text_size`, `theme`, `greeting` or `voice`) → `MemberSuggestionViewSchema` | Family only (`403 not_allowed`). `409 walker_offline` ("Nan's walker is offline. Try again when it's back."); `409 suggestion_waiting` (one waiting per member, returned in the body); `409 unchanged`. Idempotent by `client_suggestion_id`. Lapses after 5 minutes (`CIRCLE_ITEM_TTL_MS`). There is no suggestion for captions, reading aloud or her circle: those are hers alone |
| `POST /circle/messages` | `SendMessageRequestSchema` (1 to 30 characters, one line) → `SendMessageResponseSchema` | Family only. `409 message_limit` at 20 live messages for the walker, or 3 unopened from this member. Idempotent by `client_message_id`. Waits on the server while the walker is offline |
| `DELETE /circle` | → `204` | Leave the circle. Deletes this member's messages and suggestions now |
| `GET /circle/voices/{voice}/sample` | → `audio/wav` | The same cached clip, labelled "Sample" in the app |

What a member's phone says comes from `suggestionOutcome`, one shared function, so the server and the app agree:

- `waiting`: "Waiting for Nan". The phone never says whether it is on her screen or queued behind something, so it can't tell what she is doing.
- `offline`: still waiting, and her walker is offline.
- `accepted`: she accepted it and her screen hasn't drawn it yet.
- `on_the_walker`: her screen reported drawing the version that carries it. For a voice, accepted.
- `no_answer`: "No answer. Nothing changed." Ignored and expired read the same. (Removing a member deletes their items, so there is no withdrawn state.)

Messages read `waiting` ("Waiting for the walker"), `delivered` ("Delivered to the walker", once the walker's screen report lists it) and `opened`. None of these is styled as an error.

### The feed: polling and `404`

- The new Pi polls `GET /devices/{id}/circle` every 2 s; the old Pi never calls it. A suggestion should reach the walker within about 2 to 3 s (to be measured).
- The feed never touches the link state. Online/Offline comes from the heartbeat only, and the heartbeat handles `401` as today.
- `404` means "this server has no circle yet" (an old server, or a rollback). The Pi keeps her applied settings, shows no circle items or messages, deletes nothing, and asks again after 60 s (`CIRCLE_FEED_ABSENT_RETRY_MS`).
- Any other failure (a timeout, a `5xx`) keeps the cache as it is and retries at the normal interval.
- The Pi keys its cache by `device_id` and clears it when that changes, so re-pairing the walker (the reset between judges) starts the walker with an empty circle.
- The feed is the whole truth. A cached message missing from the feed is deleted on the walker; that is how a removal, or the 24-hour limit, reaches its disk.

### Who owns which state

| State | Owned by |
| --- | --- |
| Members, invites, joins and suggestions (5 minutes to answer), messages (24 hours), screen settings versions, the voice choice, the last screen report | Cloud, in new `circle_*` tables (a migration after 0003, which holds the lean two-phone tables; proposed) |
| Her applied screen settings (including a change not yet sent), cached messages, the circle | Pi, on disk, keyed by device id, for offline use |
| Which screen state shows, Talk, the link, obstacles, cues, the Confirm timing rule, arbitration | Pi. The screen page decides nothing |
| What the screen has actually drawn | The screen page, which tells the Pi (`ScreenShown`) |
| Button presses | The ESP32 hands, as today |

### Accepting on the walker: timing, two presses, arbitration

These are Pi rules. They are written into the contract's constants and comments so that the screen, the Pi and the docs agree.

- **The gate (`SCREEN_ACCEPT_GATE_MS`, 1.5 s).** For a circle item, a Confirm press counts only 1.5 s after the later of two moments: (a) the screen page reporting that it drew that item's revision (`ScreenShown` names the revision and the item id), and (b) the spoken prompt finishing. With no screen page connected, (b) alone opens the gate, so a dead kiosk never blocks a join. An earlier press gets a short low tone and "One moment" (spoken as `circle_prompt`, and shown as `one_moment`). An obstacle or Talk interrupts: the Pi forgets the item's "shown", and when the screen returns to the item with a new revision, the gate starts again.
- **Ignore after every settle (`SETTLE_IGNORE_MS`, 2 s).** After any Confirm settles anything, today's model offers included, presses are ignored for 2 s, each with a low tone. One press settles one item.
- **Joins take two presses.** The first press arms the join, and the screen shows "Press Confirm again" as its own revision with its own gate. Only the second press calls accept. With no second press within 30 s (`JOIN_ARMED_TTL_MS`), the Pi settles it as `ignore` and shows and says "Nothing changed."
- **Saying no.** A suggestion or a join has a Not now button (`not_now`, which the Pi answers `ignore`). On the handles, doing nothing is the way to say no: the item lapses after its 5 minutes. Talk never dismisses it; she can ask Sophi something and the item is still there afterwards.
- **Arbitration: one thing on screen at a time.** An obstacle or her own Talk comes first. Then today's model offer, which keeps the screen and Confirm until it is settled. Then a circle item, then a message notice, then the clock. A model offer that arrives by heartbeat (typed on the owner's page) while a circle item is on screen waits behind it; only an offer from her own Talk turn takes over. A suggestion waiting behind a model offer simply waits, within its own 5 minutes. Confirm during an obstacle screen settles nothing.
- **Today's model offers keep today's Confirm** (no gate), apart from the 2 s ignore after a settle. Confirm with nothing waiting still plays today's "nothing to confirm" sound.
- **Every essential action has a handle path.** Confirm accepts a suggestion or a join, and on "Message from Cooper" it shows the message and reads it aloud. The main line of every screen is spoken when it appears. Touch (the large buttons: Read it, Not now, Change it back, My screen) is for when she is parked or seated. Removing someone is touch only (two taps), or the owner's page.

### Speech, logs and the conversation

**One logging rule, for the Pi's screen server and the cloud alike:** never log `ScreenState` bodies, message text, heard words or replies, in full or in part. Log lengths, kinds, ids and outcomes only. (The Pi's logger already logs replies by length; the simulator, whose replies are the fake cloud's, is the only exception, as today.)

Every line the Pi speaks for the circle names its kind (`CircleSpeechKindSchema`):

- `circle_prompt`: the Pi's fixed circle lines. These are the join and suggestion prompts, "Press Confirm again to let Cooper in.", "One moment", "Done. Larger text is on.", "Nothing changed.", and a voice suggestion's sample clip.
- `circle_message`: a member's message, read aloud. Logged by length only, never its words (like `reply` in the Pi's logger).

Neither kind is ever queued as a heartbeat `WalkerEvent`, so neither reaches the walker's conversation lines or the owner's page. Incoming Circle messages and suggestions never go to a model; a new outgoing message drafted in a Talk turn does. The server applies the voice choice when Cartesia voices her replies; messages and offline lines use the walker's own voice, which doesn't change.

### The walker screen's local contract (Pi ↔ page on 127.0.0.1)

- The Pi serves the screen page and a Server-Sent Events stream on `127.0.0.1` only, so the screen keeps working with no internet (beat 6). Each `state` event's `data:` is a `ScreenStateSchema` object: a `revision` (one higher for each state sent since the Pi started), the content (`screen`: which state, and what it shows), her settings as applied now (`version` is the server version they are built on, and `pending_local` says a change of hers sits on top that the server doesn't have yet), and the status strip (link, simulator, local clock or none).
- The page posts `ScreenShownSchema` to `POST /screen/shown` after drawing a revision, with its circle item id and settings version. It posts `ScreenPressSchema` to `POST /screen/press` for a tap; the Pi ignores a press on an older revision. A touch `confirm` goes through exactly the checks the handle does.
- **Motion** *(added 2026-10-24)*. The Pi draws its motion coordinator's state as four more states: `motion_confirm` (the one pending Confirm target, its title and prompt word for word, and `hold` for a hold-to-run lift target), `motion_running` (the Pi's words for what moves, and the lift's phase), `motion_holding` (Done, Stopped or Not started for a few seconds after) and `motion_fault` (the latched fault codes, and a pending target that clears them). The strip carries `bench_mode`. No motion state offers a touch Confirm or start: only a handle Confirm press starts motion. Priority: an obstacle, then a running motion or a fault, then her own Talk, then the pending target, then the rest.
- **The lift's hold control** (`ScreenHoldSchema`, `POST /screen/hold`, `{ pressed, at }`). Shown only while `holdControlShown(state.screen)` is set. The page sends `pressed: true` at once and every 50 ms while held (the contract asks for at least every `HOLD_CONTROL_REFRESH_MS`, 200 ms), and one `pressed: false` on any of `SCREEN_HOLD_RELEASE_EVENTS`, a keyup, the control leaving the screen, or its stream dropping. The Pi stamps each with its monotonic clock on receipt (`at`, the page's clock, only orders that page's own messages), counts a "still held" only while a stream is open and its last state shows the control (otherwise 409, and a release), and treats a stream closing as a release. It emits `screenHold` on its bus for the motion coordinator, which maps it to the lift client's `holdRefresh` / `holdRelease`.
- **A per-boot token.** 127.0.0.1 is reachable from any page in a browser on the same machine (the simulator runs on a laptop). So the Pi makes a random token when it starts, embeds it in the page it serves, and requires it on every request: as a header (`X-Screen-Token`) on the POSTs (`/screen/hold` too), and as a query parameter on the event stream, because `EventSource` can't set headers. The Pi also refuses a request whose `Host` isn't `127.0.0.1:<port>`, or whose `Origin` (when present) isn't the page's own.
- The Pi's listener for the screen is wrapped so it can never throw into Talk or the heartbeat.

### Consent, retention and deletion

- **Consent.** A member joins only after the app shows "Messages show on Nan's walker screen when she opens them, and are deleted after 24 hours." (`consent.circle_data_notice`). She consents to each member with two Confirm presses. Nothing a member sends shows until she opens it, unless she turned on reading aloud. Her circle screen lists everyone, and says the owner can read her conversations on the Sophi website. A switch for that is not in this version and is never claimed.
- **Retention.** Messages: 24 hours after sending, opened or not (`CIRCLE_MESSAGE_RETENTION_MS`). Suggestions and joins: 5 minutes to answer, deleted 24 hours after they were made. Invites: 10 minutes, one use. Screen reports: only the last one. Settings versions: kept with the walker.
- **Deletion.** Removing a member (from her screen or the owner's page) deletes their messages and suggestions on the server at once, and the next feed deletes them from the walker's cache. A member leaving does the same. Forgetting the walker deletes its whole circle. The member's cookie then answers `401`.
- **Access control.** The server is the only database client and scopes every query by device, owner or member, as the walker tables do. If a circle table is ever exposed to Supabase clients, it needs row-level security first.

## Pi ↔ cloud action protocol

The assistant returns **intent**, never raw joint angles from the general conversation agent. A Pi action request might be:

```json
{
  "action_id": "9c7e35ad-7602-4c6a-8a29-306f69599edc",
  "kind": "manipulation.pick_place",
  "expires_at": "2026-10-23T20:00:00Z",
  "device_configuration_version": 7,
  "parameters": { "object_label": "cup", "destination_label": "tray" },
  "requires_user_start": true
}
```

The Pi verifies action ID, expiry, configuration version, capability, current state, and user start. The manipulation controller produces local bounded trajectories. The Pi reports `accepted`, `rejected`, `started`, `progress`, and terminal `completed`/`cancelled`/`failed` events. On uncertain retry, query action status before resending. `stop` and `cancel` are local controls; cloud cancellation is supplementary.

**Specified, v1** ([`device.ts`](../packages/contracts/src/device.ts), not implemented): `ActionRequestSchema` accepts only `manipulation.pick_place`, with `object_label` and `destination_label` (at most 64 characters each, treated as data to match against camera detections) and `requires_user_start` fixed to `true`, so no v1 request can skip the user's start. `ActionStatusReportSchema` carries `action_id`, a per-action `seq` (so a retried report is recognisable), `status`, `reported_at` and, for `rejected`, `cancelled` and `failed` only, a `reason` (`expired`, `configuration_mismatch`, `capability_unavailable`, `stale_sensors`, `stopped`, `busy`, `user_cancelled`, `cloud_cancelled`, `fault`). `canFollowActionStatus` encodes the order: `accepted` or `rejected` first; `started`, `cancelled` or `failed` after `accepted`; `progress` (repeatable), `completed`, `cancelled` or `failed` after `started`. Each action ends in exactly one terminal status (`rejected`, `completed`, `cancelled`, `failed`) and nothing follows it.

## Pi ↔ ESP32 USB serial

Use one USB serial port per controller. Native USB CDC is possible on some ESP32 variants; other boards expose a USB-to-UART bridge. Confirm the actual board before choosing firmware settings. Assign stable IDs from a provisioned device/module ID plus USB serial/udev mapping; never rely on `/dev/ttyUSB0` staying constant. Cameras and arm drivers may have their own USB protocols and are **not** forced through this ESP32 envelope.

**Framing proposal:** UTF-8 JSON Lines (`\n` terminated), maximum 1 KiB per line for control/sensor messages, version `1`. Simple for a hackathon and human-readable in a serial monitor. If bandwidth is insufficient after measurement, replace the payload codec while retaining the logical schema. Reject malformed/oversize lines and resynchronize at the next newline. Use a monotonic receive time on the Pi to judge freshness; do not rely solely on the ESP32 clock.

Example hello and report:

```json
{"v":1,"type":"hello","module_id":"hand-left-01","module_type":"hand","seq":0,"capabilities":["button.primary","trigger","haptic"]}
{"v":1,"type":"hand.input","module_id":"hand-left-01","seq":42,"uptime_ms":156205,"button":"primary","edge":"pressed","trigger":0.72}
{"v":1,"type":"perception.zones","module_id":"tof-front-01","seq":83,"uptime_ms":26851,"zones":[{"name":"front_left","mm":610,"quality":"valid"},{"name":"front_right","mm":null,"quality":"invalid"}]}
```

Example bounded command and acknowledgement:

```json
{"v":1,"type":"haptic.play","module_id":"hand-left-01","seq":74,"request_id":"cue-172","pattern":"near_obstacle","duration_ms":400}
{"v":1,"type":"ack","module_id":"hand-left-01","seq":75,"request_id":"cue-172","result":"accepted"}
```

Example request for a hello (the Pi sends it when it opens a port), then heartbeat and error (a line the module could not read):

```json
{"v":1,"type":"hello.request","module_id":"any","seq":0}
{"v":1,"type":"heartbeat","module_id":"tof-front-01","seq":84,"uptime_ms":27002,"health":"ok"}
{"v":1,"type":"error","module_id":"hand-left-01","seq":77,"code":"malformed"}
```

**Specified, v1** ([`serial.ts`](../packages/contracts/src/serial.ts)). Implemented by the Pi service ([`devices/pi`](../devices/pi/README.md)) and the ESP32 firmware ([`firmware/`](../firmware/README.md)). One hand ESP32 and the Pi service have run together on their target hardware; the obstacle firmware has not. Fixtures any implementation can run: [`serial-v1.valid.jsonl`](../packages/contracts/test/fixtures/serial-v1.valid.jsonl) (includes every example line above) and [`serial-v1.invalid.json`](../packages/contracts/test/fixtures/serial-v1.invalid.json) (each bad line with the expected problem code).

- Types: `hello`, `heartbeat`, `hand.input`, `perception.zones` (module → Pi), `hello.request` and `haptic.play` (Pi → module), `ack` (module → Pi), `error` (either way). The Pi sends `hello.request` when it opens a port, so a module that didn't reboot when the Pi service restarted still announces itself; the module answers with a `hello` and keeps its `seq` running. Its `module_id` is `any` (`SERIAL_ANY_MODULE`, one module per port) or the module's own id, and no module may be provisioned as `any`. `module_id` names the sender on a module's message and the destination on a Pi command. `uptime_ms` is required on `heartbeat`, `hand.input` and `perception.zones`, optional on `hello`, `ack` and `error`, and absent on `haptic.play`.
- Every object is strict: a field v1 does not list is rejected, not ignored. Add a field to the schema (and update the receiver) before any sender emits it.
- 1 KiB means at most 1024 UTF-8 bytes **including** the `\n`, so a 1024-byte receive buffer holds any valid line. `parseSerialLine` checks size, then JSON, then `v`, then `type`, then fields, and returns one problem code (`oversize`, `malformed`, `unsupported_version`, `unknown_type`, `invalid_field`) without throwing. `ack.reason` and `error.code` use the same codes plus `unsupported` (the module lacks that capability) and `overflow` (a bounded queue was full).
- `hand.input` sends a `button` with its `edge`, a `trigger` value from 0 to 1, or both. `button` names one the module declared as `button.<name>` in its hello.
- The two hand ESP32s share firmware, so GPIO32 reports `button: "talk"` on both. The Pi maps that wire event from a `hand-left-*` module to the Confirm action; a right-hand module keeps the Talk action. The serial schema is unchanged. This side mapping is implemented in the Pi service and still needs a physical two-handle check.
- Zone `quality` is `valid` or `invalid`; `mm` is a number exactly when the reading is valid. Up to 16 uniquely named zones per line.
- `haptic.play`: the pattern must be one of `confirmation`, `recording`, `near_obstacle`, `error`; shape and strength are fixed per pattern in firmware, and no waveform or intensity travels over the wire. `duration_ms` is 1 to `HAPTIC_MAX_DURATION_MS` (1000, a placeholder until the actuator is bench-tested). Only the Pi sends it, from its local cue policy or as feedback for a button press on that same hand; cloud or model text never becomes a haptic command directly. For obstacle cues, the current `right` zone addresses `hand-right-*` and `left` addresses `hand-left-*`; other zone names address all healthy haptic hands. If the matching side is unavailable, the Pi uses the sound cue rather than buzzing the opposite handle. The cue stops when its duration ends; a newer `haptic.play` replaces the one playing instead of queueing (proposal). On USB disconnect or a watchdog reset the firmware stops the cue, as the firmware guide requires.
- Not specified yet: the Pi's reply to `hello` beyond `hello.request` (protocol version and requested report rate), the heartbeat timeout after which the Pi marks a module unavailable, and the near/far thresholds. The Pi service ([`devices/pi`](../devices/pi/README.md)) uses placeholders until they are measured: `unavailable` after 3 s without a heartbeat, near under 750 mm, clear over 900 mm, a reading fresh for 500 ms. It sends no reply to `hello`. The 1 s heartbeat and 10–20 Hz ToF rate are exported as proposals (`SERIAL_HEARTBEAT_INTERVAL_MS`, `SERIAL_TOF_REPORT_HZ`), not enforced per line.

Firmware sends a hello on boot and on each `hello.request`, then heartbeat/health (proposed every 1 second) and events. Pi responds to hello with protocol version and requested report rate. Sensor reports should be bounded (proposed 10–20 Hz for ToF and edge-triggered controls); tune from measurements. Haptic commands expire after their duration and cannot be queued indefinitely. Sequence numbers detect drops; a reboot resets `seq` and is signaled by a new hello/boot ID. If heartbeats stop, Pi marks the module unavailable and acts on stale state conservatively.

**Safety path:** a physical stop must interrupt actuator power or driver enable through a hardware path independent of USB serial and cloud software. A Pi process may additionally issue a stop. Do not implement the physical stop as only a JSON message.

## Pi ↔ lift ESP32 USB serial (proposed)

The no-switch `lift_tof_demo` firmware has run on the walker; the switched production `lift` configuration remains unverified on hardware. The Pi client is in use with the demo. See [current build](../hardware/current-build.md) for the measured travel and present limitations. Where to find the details:

- the schemas and the firmware's exact rules (numbered 1 to 10 in its header): [`lift-serial.ts`](../packages/contracts/src/lift-serial.ts)
- the limits: [`motion.ts`](../packages/contracts/src/motion.ts)
- the rules in plain language: the [manipulation guide](subsystems/manipulation.md#the-lift-proposed)
- fixtures: [`lift-serial-v1.valid.jsonl`](../packages/contracts/test/fixtures/lift-serial-v1.valid.jsonl) (includes every example below) and [`lift-serial-v1.invalid.json`](../packages/contracts/test/fixtures/lift-serial-v1.invalid.json)

The lift ESP32 (`lift-01`) drives the stepper driver's step, direction and enable lines. In the current two-sensor demo, the same physical board also announces `tof-front-01` and reports left/right distances. The demo has no end or stop switches and restores a journaled estimated position only after a clean idle state; normal lift installations read their switches and stop-sense input. Lift motion follows the [rule](subsystems/manipulation.md#the-rule): it starts only from a handle Confirm press on the walker and runs only while a person holds the screen's hold control. Over serial, that hold is a lease in every Pi heartbeat. Both virtual module protocols share the same USB JSON Lines stream in the demo.

**Transport.** The lift uses the same transport and envelope as the other modules: JSON Lines, 1 KiB a line, `v: 1`, `module_id`, `seq`, strict objects. It shares their `hello.request` and `error` lines, but every other type starts with `lift.`:

- **Parsers.** Today's `parseSerialLine` answers `unknown_type` to every lift line. So a deployed Pi ignores a lift board, and a hand or obstacle board never acts on a lift line. The lift's own parser is `parseLiftSerialLine`.
- **Ids.** Lift module ids must start with `lift-`. Request ids carry the Pi service's boot prefix, six lowercase letters or digits followed by a counter (`k3x9q2-17`), so an id from before a restart never matches.

Example lines (from the fixtures, not captured from a board):

```json
{"v":1,"type":"lift.hello","module_id":"lift-01","seq":0,"firmware_version":"0.1.0","uptime_ms":0,"config":{"microsteps":8,"soft_min_mm":5,"soft_max_mm":600,"max_speed_mm_s":20,"max_accel_mm_s2":50,"top_switch_mm":null},"stop_sense":"wired"}
{"v":1,"type":"lift.heartbeat","module_id":"lift-01","seq":3,"hold_request_id":null}
{"v":1,"type":"lift.heartbeat","module_id":"lift-01","seq":5,"hold_request_id":"k3x9q2-2"}
{"v":1,"type":"lift.home","module_id":"lift-01","seq":6,"request_id":"k3x9q2-2"}
{"v":1,"type":"lift.done","module_id":"lift-01","seq":212,"request_id":"k3x9q2-2","uptime_ms":31800,"outcome":"completed","position_mm":5}
{"v":1,"type":"lift.move","module_id":"lift-01","seq":310,"request_id":"k3x9q2-3","target_mm":250,"speed_mm_s":20}
{"v":1,"type":"lift.status","module_id":"lift-01","seq":260,"uptime_ms":34000,"state":"moving","homed":true,"position_mm":121.5,"target_mm":250,"driver_enabled":true,"limits":{"top":"released","bottom":"released"},"stop_sense":"released","faults":[],"request_id":"k3x9q2-3","heartbeat_age_ms":60}
{"v":1,"type":"lift.stop","module_id":"lift-01","seq":330,"request_id":"k3x9q2-4"}
{"v":1,"type":"lift.ack","module_id":"lift-01","seq":291,"request_id":"k3x9q2-9","result":"rejected","reason":"not_held","uptime_ms":36100}
{"v":1,"type":"lift.status","module_id":"lift-01","seq":450,"uptime_ms":42000,"state":"fault","homed":false,"position_mm":null,"target_mm":null,"driver_enabled":true,"limits":{"top":"released","bottom":"released"},"stop_sense":"pressed","faults":["stop_circuit_opened"],"request_id":null,"heartbeat_age_ms":40}
```

**Lift → Pi**

- **`lift.hello`**, on boot and on every `hello.request`. It carries the soft limits, speed, acceleration and microstep setting built into the firmware, and whether a stop-sense input is wired. The Pi refuses lift motion if these differ from its own configuration (`lift_config_mismatch`). Nothing sent over serial can raise them.
- **`lift.status`**, at `LIFT_STATUS_HZ` (20 Hz) and on every change. It is also the lift's heartbeat. It reports:
  - the state: `unhomed`, `homing`, `idle`, `moving`, `stopping` or `fault`
  - whether it is homed, and its height (counted in steps, not measured)
  - the target and the request being carried out
  - whether the driver is enabled, both limit switches, and the lift's own stop-sense reading
  - the latched faults, and the time since the last Pi heartbeat
- **`lift.ack`**, for every command. A rejection names a reason: a serial problem code, or `stale_seq`, `request_used`, `no_heartbeat`, `not_held`, `stop_pressed`, `fault_latched`, `busy`, `driver_disabled`, `not_homed`, `out_of_range`, `cause_present` or `disable_unsafe`.
- **`lift.done`**, once per accepted move or homing:
  - `completed`;
  - `stopped`: by a stop, a disable, a `hello.request`, or the person letting go;
  - `failed`, with the fault that caused it.

**Pi → lift**

- **`lift.heartbeat`**, every `LIFT_HEARTBEAT_INTERVAL_MS` (100 ms), from the motion coordinator's control loop. Its `hold_request_id` is the request a person at the walker is holding the screen's hold control for, or null when nobody is.
- **Commands:**
  - `lift.home` and `lift.move` (`target_mm` from 0 to 1000, `speed_mm_s` up to 50)
  - `lift.set_position` (`target_mm` from 5 to 950 on this demo): only after an explicit local Talk request to set the **current position reference**. It sends no motor steps. The Pi first verifies the stopped demo lift; the firmware requires a fresh heartbeat naming the request, no activity or fault, and an in-range value. It journals the new count before acknowledging it. It is not a homing measurement and cannot recover physical clearance after lost steps.
  - `lift.stop`
  - `lift.enable`
  - `lift.clear`, sent only for a confirmed local `fault.clear`

**Rules the firmware follows**

- **Sequence.** Every Pi line's `seq` must be above the last one the lift accepted since the last `hello.request`. A stale heartbeat is ignored; a stale command is rejected with `stale_seq`. A `hello.request` stops any move and starts sequence tracking again.
- **Hold-to-run.** A move or homing R is accepted only if the latest heartbeat, received within `LIFT_WATCHDOG_TIMEOUT_MS` (300 ms), names R.
  - While R runs, a heartbeat naming anything else means the person let go: the lift ramps down at `LIFT_STOP_DECEL_MM_S2` and holds, with no fault.
  - No heartbeat for 300 ms stops it the same way and latches `watchdog_expired`.
  - The driver always stays enabled while it holds.
  - A stopping or finished request never resumes, whatever later heartbeats name. A move or homing whose request id counter isn't above the highest the lift accepted under the same boot prefix is rejected with `request_used`.
  - The Pi stops heartbeating after 300 ms without a `lift.status`, so a break in either direction stops the lift.
- **Always accepted.** `lift.stop` is accepted whatever the state, sequence number or heartbeat. `lift.enable(false)` skips the same checks but frees the motor only when the bottom switch reads pressed or the firmware was built disable-safe (`WALKER_LIFT_DISABLE_SAFE=1`, set only after a recorded passed drop test or with a brake fitted); then it frees the motor and clears homed. Otherwise it is rejected `disable_unsafe`, the driver stays enabled, and any running move or homing ramps down and holds. The Pi sends it only for a confirmed `lift.disable`.
- **Homing,** in four phases:
  1. A fast approach down at 15 mm/s to the bottom switch.
  2. A back-off up 5 mm at 2 mm/s. The switch must release within 8 mm.
  3. A slow approach down at 2 mm/s until the switch presses again. That point is 0 mm.
  4. A back-off up 5 mm at 2 mm/s. That point is home.

  `homing_failed` latches if a press or release doesn't come within its distance, if the travel over all phases goes past `LIFT_HOMING_MAX_TRAVEL_MM`, or if the top switch presses.
- **Switches.** Limit switches and the stop-sense input are all normally closed.
  - A limit switch pressing while the lift is homed latches `limit_hit` and stops it at once.
  - Both pressed latches `limit_wiring`.
  - The stop-sense input is read on an edge interrupt, and any press latches `stop_circuit_opened`.
  - Every latched fault clears homed.
- **Boot.** The lift boots not stepping, unhomed and with the driver enabled, so the motor holds the carriage. ENA is wired so that a resetting or unpowered ESP32 leaves the driver enabled: on most TB6600s, ENA is an active-disable input. Check this on the received unit.
- **Pins.** PUL, DIR, ENA and the inputs never use an ESP32-WROOM-32 strapping pin (GPIO 0, 2, 5, 12, 15) or a flash pin (GPIO 6 to 11). GPIO 34 to 39 are input-only, with no internal pull-ups.
- **Not specified yet:** the exact pins, the step pulse timing, and the TB6600's enable polarity. The firmware owner records them after checking the received unit.

## Sensor and voice data

The Pi publishes a capability manifest with module IDs, protocol/firmware versions, and current availability. A sensor snapshot sent to cloud includes zone, value, quality, capture time, and expiry; omitted or stale data means unknown. Both are **specified, v1** in [`device.ts`](../packages/contracts/src/device.ts) (not implemented): `CapabilityManifestSchema` lists each detected part by catalog `module_id`, hardware `instance_id`, firmware and serial protocol versions (null where the part has none), `health` (`ok`, `degraded`, `fault`, or `unavailable` when the Pi stopped hearing from it), fault codes, `observed_at` and `simulated` (a fake adapter stands in for the part), plus `simulator` for a whole walker simulated on a computer. Device v1 is unreleased until a walker ships, so fields can still be added, with the Pi and cloud updated together. The Pi also reports the parts it hosts itself, under fixed instance ids with `protocol_version: null`: the coordinator as `base.walker` (`pi-coordinator`, or `sim-coordinator` in the simulator), its USB mic and speaker as `voice` (`pi-usb-audio` / `sim-audio`), and its GPIO buttons as `controls.hand` (`pi-gpio-buttons`) only when the installer declares them wired. `SensorSnapshotSchema` holds per-zone `mm`, `quality`, `captured_at` and `expires_at`, and `readZone(snapshot, zone, now)` returns `unknown` for a missing, invalid or expired zone, never clear. Store high-rate raw streams locally only if needed for debugging and consented. The cloud normally receives a compact snapshot, not continuous ToF samples.

Audio clips and camera frames use bounded uploads to private storage or authenticated streaming endpoints, with MIME type, duration/size checks, consent, and a short expiry. Return opaque media references in API JSON. Never log raw media URLs or location coordinates in ordinary application logs. Speech output carries text as a fallback; voice cannot be the only way to understand a reply.

## Failure semantics

| Failure | Expected behavior |
| --- | --- |
| Cloud timeout / network loss | Pi ends the pending turn with an offline cue; local controls and alerts continue; no delayed motion starts on reconnect |
| ESP32 unplug / malformed frames | Pi marks capability unavailable and raises a user-visible service status; stale obstacle values are unknown |
| Camera unavailable | Manipulation request is rejected or paused; no blind continuation |
| Arm/lift fault or limit hit | Motion stops and holds (or that arm is released), per the [fault table](subsystems/manipulation.md#faults); stop reason logged, user informed, local inspection and `fault.clear` required (proposed, `motion.ts`) |
| Duplicate command | Same action ID produces same status; never repeats physical motion |
| Invalid auth/ownership | API rejects without revealing another user's device or session |

## Implementation checklist

When writing `packages/contracts/`, add schemas for module catalog, profile, configuration, serial envelope, capability manifest, sensor snapshot, action request/status, and agent tool arguments. Written so far: catalog, onboarding profile and configuration, serial envelope, capability manifest, sensor snapshot, action request/status, and (proposed, not built) the motion contract and the lift's serial lines (`motion.ts`, `lift-serial.ts`). Still to write: agent tool arguments and the Pi's reply to `hello`. Define compatibility rules and fixtures. Document exact byte limits, timeout values, and error codes after device measurements. The examples above are contract proposals, not permission to skip validation.


## Standalone phone teleop HTTP interface (2026-10-25)

The imported [phone harness](subsystems/phone-teleop.md) owns this existing local
interface; it does not implement the cloud action protocol or `motion.ts`.
Both Python server and browser client are imported together from the revision
recorded in `devices/pi/phone-teleop/UPSTREAM.json`. There is no wire-version field
in this prototype API. Future cross-component integration needs an explicit shared
schema/version before another caller relies on it.

- Receiver `GET /state` (8766 for follower 1, 8765 for follower 2): phone identity,
  connection/tracking, B1, A3, XYZ phone delta, controller message and enabled state.
- Receiver `POST /control`: JSON `action: "pause" | "release"`; release requires
  `supported: true`. Writes only that arm's command file, accepted by its controller
  for less than two seconds. HTTP 204 means queued, not motor completion.
- Combined `GET /api/state` (8767): `{arms, checked_at}`. Each arm has its expected
  identity/port, `available`, optional receiver `state` or `error`, and `session`
  with reset availability, busy flag, phase/message and optional request ID.
  Malformed HTTP replies and non-finite JSON numbers (including overflowing
  floats) make only that receiver unavailable, with no `state`; the response
  still includes the other arm. Unavailable status does not imply motors are off.
- Combined `POST /api/arms/{follower_1|follower_2}/control`: same actions plus
  `"reset"`, which requires `supported: true` and a UUID `request_id`. Reset is
  available only with `--manage-sessions` on the controller host. HTTP 202 means
  reset accepted; poll `session` for `complete` or `failed`. Repeated request IDs
  are deduplicated in bounded process memory (100 requests), not across restarts.
- Control requests require the server's loopback Origin and JSON Content-Type,
  with a nonempty body under 1024 bytes. The combined server also validates Host,
  expected receiver identity, and fixed destinations. It has no CORS or arbitrary
  command/URL endpoint. Unknown arm/path is 404; malformed input 400; disallowed
  origin/host 403; unavailable reset/busy/non-centered phone 409; receiver outage
  503; unconfirmed forwarding 502. Pause/release forwarding returns 200 on receipt.
  Broken HTTP replies during forwarding also return 502; the dashboard does not
  automatically retry a command whose receipt is uncertain.

Reset commands come from validated local configuration, never request JSON. It
serializes each arm's resets, waits for the old owner to exit and report torque
off, and requires a new matching `controller_pid` with fresh status before claiming
completion. Runtime logs, calibration, phone addresses and serial paths are local,
gitignored installation data. See the [operator command and failure table](subsystems/phone-teleop.md#command-authority-and-failure-behavior).
