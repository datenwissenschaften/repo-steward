# The console

The console is where you talk to the steward: an installable web app that `repo-steward inbox` serves itself on port 8000, behind your TLS proxy at `console.url`. RetroSpeedLab's runs at `steward.retrospeedlab.com`, in its brass-on-ink theme.

## What it shows

Every screen is described as [A2UI](https://a2ui.org) messages, protocol v1.0 with its basic catalog. The steward builds them with [`a2ui-core`](https://pypi.org/project/a2ui-core/) 0.8.0 and streams them over Server-Sent Events; the page renders them with the official Lit renderer, `@a2ui/lit` and `@a2ui/web_core` 0.17.0. Your button presses go back as A2UI `action` messages.

The console reads like a chat with the maintainer. Threads, Bugsink alerts, approvals, plan news, reports and the cards of other services each arrive as a message, sorted by what they ask of you:

| Section | What it holds |
| --- | --- |
| **Needs you** | Threads that wait for your answer, approval or merge, open interviews, paused plans, and cards of other services |
| **Working on it** | Threads a session works on or that are queued, pull requests with their CI, and the plan step in progress |
| **Done** | Finished threads, folded until you open the section |
| **Replies** | What the maintainer answered to a command, and the cards of report shortcuts |

The input sits at the bottom: a request opens a new thread, a command such as `pause plans` answers at once. Its *⋯* menu holds *Pause plans* or *Resume plans*. The [shortcuts](#shortcuts), when you have any, sit above it as chips.

A message's title opens its thread. A thread is a conversation of its own: your notes on one side and the maintainer's on the other, oldest first, then what the thread waits for, and a reply input at the bottom. On a wide screen the open threads are listed on the left by section, each with its latest line; on a phone the page is one column.

![The console in RetroSpeedLab's theme: an interview, an approval and an alert under Needs you, the threads on the left](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/console/retro-desktop-board.webp)

## How it writes

Each message says first what it is and what you have to do, in at most about twelve words, then at most one short line of why. Everything else waits behind *More*, whole: a text is summarised, never cut off with an ellipsis. Sessions, summaries, thread notes, plan news and alerts all follow the same style guide, `prompts/CONSOLE.md`.

- A raw address reads as a chip: a pull request as *PR #41*, any other page as its host. A thread's pull requests show as *PR #41 · title · CI running*.
- A Bugsink alert is titled with what happened, and its id and level, such as *RETRO-SPEEDLAB-OPS-3 · error*, follow in small text.
- Code in a sentence keeps its code style and wraps with the line.
- Times are relative, *2 h ago*, *yesterday 21:40* or *Tue 08:15*, in `console.time_zone`.

## The buttons

A message shows at most two buttons, the step you most likely take first. The rest wait in its *⋯* menu.

| Button | Shown | Effect |
| --- | --- | --- |
| *Approve* / *Deny* | Always, on a proposed server step | Opens your backend's decision page (see [Approvals](#approvals)); the thread's own buttons go to the menu |
| *Retry* | On a thread that needs you; in the menu on an alert | Queues the thread first and starts a session on it |
| *Done, check again* | On an alert that needs you; in the menu otherwise | You say the task is done: a session verifies the result and answers with ✅ only when it really passed |
| *Work on it now* | On a queued thread | Starts the thread first |
| *Dismiss* | On a finished thread; in the menu otherwise | Deletes the thread and its queued requests |
| *Work on it again* | In a finished thread's menu | Opens the work again |
| A reply in the thread | Always | Continues the thread's work with your message and the thread so far |

A button that no longer fits the thread's state, for example *Retry* while a session already works on it, answers with what is happening instead.

## Interviews

A running session can ask you a product decision in its thread and wait for the answer in the same run, the way Claude Code asks with its questions. It asks one to four questions, each with two to four options, a label and a short description, its recommendation first. The question is pushed to your phone, the thread moves to *Needs you* and shows each option as a button and an *Other* field for an answer in your own words.

Your answers go back to the session at once and stay in the thread. When `sessions.interview_minutes` pass without them, the session goes on with its recommendation and the thread says so. The session's brief tells it to interview only for real product decisions, never for routine work.

![An interview on a phone: the question, three options with their descriptions, and Other](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/console/retro-phone-interview.webp){ width="320" }

## Shortcuts

`console.shortcuts` puts chips above the input, so a frequent question is one tap. With `shortcuts: []` no chips show. Each is one of two kinds.

**A form** opens inline above the input with its fields: a short text, a long text or a choice. *Send* fills the form's `request` template with the answers, `{name}` for each field, and opens a normal thread with it, exactly like a request you typed. A field left empty sends nothing and asks you to fill in every field.

**A report** fetches its `url` with `Authorization: Bearer <key>`, the key read from the environment variable `key_env`, and shows the JSON as a card under *Replies*. A failure, such as a timeout after 15 seconds, an error status or JSON in another shape, shows on the card with its reason. *Refresh* fetches again; *Close* removes the card.

A report answers with the day its numbers are for, or `null`, and its groups. A group is either numbers or a table:

```json
{
  "day": "2026-12-03",
  "groups": [
    {
      "name": "Audience",
      "items": [
        {
          "label": "Twitch average viewers",
          "yesterday": 12,
          "rolling_7d": 10.5,
          "change_percent": 20.0,
          "direction": "up",
          "good_when": "up",
          "unit": ""
        }
      ]
    },
    {
      "name": "cta_copy · visit · running",
      "columns": ["Variant", "Visitors", "Goal rate", "Lift"],
      "rows": [["watch_live", 1204, "3.1%", null], ["beat_the_ai", 1190, "3.6%", "+16%"]]
    }
  ]
}
```

| Key | Meaning |
| --- | --- |
| `day` | `YYYY-MM-DD` or `null`: joins the card's title, as in *Weekly numbers · 2026-12-03* |
| `label`, `unit` | The number's name and unit; `%` follows the number, any other unit follows it after a space, `""` is none |
| `yesterday`, `rolling_7d` | The latest value and its 7-day average, or `null` when unknown |
| `change_percent`, `direction` | The change in percent and `up`, `down` or `flat`, each or both `null`; a direction without a percentage, such as a rise from a week of zeros, shows its arrow alone |
| `good_when` | `up` or `down`: which way is good |
| `columns`, `rows` | A table: the column names and one list of cells per row, a string, a number or `null` |

A number shows as `Twitch average viewers: **12** · 7-day 10.5 · 🟢 ▲ +20%`: the dot is green when the move goes the good way, red when it goes the bad way and grey when it is flat. A table row shows as `**beat_the_ai** · Visitors 1,190 · Goal rate 3.6% · Lift +16%`, and any `null` value as –. An unknown key is refused, and the card says so.

## Status lines

Each note the steward writes starts with a mark. A thread's latest line, in its message and in the list of threads, is the latest note with one of these marks, apart from ⏳:

| Mark | Meaning | Pushed |
| --- | --- | --- |
| ⏳ | Queued behind the running session | No |
| 🔧 | A session works on it | No |
| 🔀 | A pull request opened or merged | Yes |
| ⚠️ | CI failed or the change was dropped; it is queued again | Yes |
| ♻️ | Bugsink saw a resolved issue again | Yes |
| ⏸️ | Paused for a usage limit until the reset | No |
| 🧑 | Needs you: an answer, an approval, an interview or an owner merge | Yes |
| ✅ | Done | Yes |
| ⏱️ | An interview went on with the recommendation | No |

## Web Push

Press *Notify me* in the console once on each device. The browser subscribes with the steward's VAPID public key, which the console derives from `VAPID_PRIVATE_KEY`, and the steward keeps the subscription in `/workspace/push.json`. A note with one of the pushed marks above, such as an interview's question, a new Bugsink alert, a plan that stopped and a producer card with `notify: true` reach every subscribed device. A tap on the notification opens its thread.

Pushes are signed with the VAPID key, with `console.url` as the contact, and live for a day: a phone that is off longer misses the note, and the console still shows it. A subscription the push service reports as gone is dropped. On an iPhone, Web Push needs the console installed on the home screen.

Generate the key pair once and keep the private key in your vault:

```bash
npx web-push generate-vapid-keys
```

`VAPID_PRIVATE_KEY` is the private key exactly as printed: 32 bytes in base64url. The steward refuses to start with any other length.

## Discord sign-in

Discord only proves who you are; the session is the steward's own.

1. `GET /login` sends you to Discord with an OAuth2 authorization code request with PKCE (S256), the `identify` scope and `prompt=none`. The state and the code verifier travel in a signed, `HttpOnly` cookie that lasts ten minutes.
2. Discord sends you back to `GET /auth/discord`. The steward checks the state, exchanges the code with the verifier, and asks Discord's API for your user id.
3. Only when the id equals `console.owner` does the steward set its session cookie, `__Host-steward-session`: signed with `CONSOLE_SESSION_SECRET`, `Secure`, `HttpOnly`, `SameSite=Strict`, valid for 30 days. Everyone else gets 403, and the attempt is logged.

Every `POST` needs the session's CSRF token in the `X-CSRF-Token` header and the console's own `Origin`. Every response carries a strict Content-Security-Policy that lets the page run only its own bundled script and talk only to the steward, plus HSTS, `nosniff`, `no-referrer` and a same-origin opener policy.

Changing `CONSOLE_SESSION_SECRET` signs every device out.

## Approvals

A destructive server step needs your signature, and the steward never holds the key that makes it. *Approve* and *Deny* on a message are links to your backend's decision page, `GET {backend.url}/maintainer/decisions/{component}`, with `approve_<id>`, `deny_<id>` or `enable_<commit>` as the component. The backend shows the step from its own record, signs you in with Discord itself, checks your user id, signs or records the decision with [ops-gate](https://github.com/datenwissenschaften/ops-gate), and redirects you to `{console.url}/?decided=<component>`. The console then tells the steward, which fetches the signature from the backend and runs the step once. So a session that took over the steward still cannot approve its own commands. The backend's calls are listed in the [reference](reference.md#backend).

## Routes

| Route | Purpose |
| --- | --- |
| `GET /login`, `GET /auth/discord` | Discord OAuth2 sign-in |
| `GET /` | The page; without a session it redirects to `/login` |
| `GET /session` | The session's CSRF token and the VAPID public key |
| `GET /stream`, `GET /stream/{thread}` | The A2UI stream of the board or one thread |
| `POST /actions` | Your A2UI actions |
| `POST /decisions` | The decision the backend sent you back with |
| `POST /push` | A Web Push subscription |
| `POST /logout` | Signs out |
| `GET /theme.css` | The colours and hooks of `console.theme` |
| `GET /theme/heading.woff2` | The heading font of `console.theme`, when set |
| `/api/...` | The [producer API](producer-api.md), with its own key |

## Theme

The package's look is neutral. `console.theme` sets a light or dark scheme, five colours and two hooks: a heading font, a WOFF2 file next to the config that the steward serves itself, since the page loads nothing from elsewhere, and faint CRT scanlines over the page. RetroSpeedLab's brass on ink with its cabinet's Silkscreen pixel font:

```yaml
console:
  time_zone: Africa/Johannesburg
  theme:
    scheme: dark
    accent: "#e6b85c"
    on_accent: "#120f12"
    background: "#120f12"
    surface: "#1d171c"
    text: "#fff8e8"
    heading_font: fonts/Silkscreen-Regular.woff2
    scanlines: true
```

Without a theme the console looks like this:

![The console without a theme: the same conversation in neutral blue on light grey](https://raw.githubusercontent.com/datenwissenschaften/repo-steward/main/assets/console/default-desktop-board.webp)
