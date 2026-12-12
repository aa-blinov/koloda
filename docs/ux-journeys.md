# Koloda user journeys and clicks

An assessment of how clear the UX is on monos-ui 3.5.3. Journeys reference the
catalog in `docs/user-paths.md` (the IDs there) and the markup in `ui/src`.

Counting rules:

- **Click** — one press on a control. Typing and scrolling are not clicks; they
  are listed separately. A gesture (swipe, pull) counts as one action.
- Start is the feed unless stated otherwise. A guest starts at the sign-in screen.
- D — wide screen with a mouse, M — phone (deck, bottom bar).

## Navigation map

```mermaid
flowchart TD
    Login["Sign-in screen"] -->|"Sign in: 1 click + name/password"| Feed
    Login -->|"Register: 2 clicks + 3 fields"| Check["Check your email"]
    Check -->|"letter link (outside the app)"| Verified["Email confirmed"]
    Verified -->|"Sign in: 1 click"| Login
    Feed["Feed / deck"] -->|"Catalog: 1 click"| Catalog["Catalog"]
    Feed -->|"Saved: 1 click"| Saved["Saved"]
    Feed -->|"Folder: 1 click"| Channels["Channels and collections (dialog)"]
    Feed -->|"Profile: 1 click"| Profile["Profile"]
    Feed -->|"channel name in a post: 1 click"| Feed
    Catalog -->|"channel card: 1 click"| Channel["Channel page"]
    Channels -->|"channel row: 1 click"| Channel
    Channels -->|"collection name: 1 click"| Feed
    Channel -->|"Back: 1 click"| Feed
    Profile -->|"Back: 1 click"| Feed
    Catalog -->|"Feed: 1 click"| Feed
    Saved -->|"Feed: 1 click"| Feed
```

From any main screen to any other takes at most two clicks: a neighbouring
section is one click away, and the folder and profile are always in place
(sidebar on D, bottom bar plus two header icons on M).

## Key journeys

### First run: guest to first subscription (A2, F1)

```mermaid
sequenceDiagram
    participant U as Reader
    participant A as App
    U->>A: Create a profile (1 click, segmented)
    U->>A: email, name, password, repeat (typing)
    U->>A: Create profile (1 click)
    A-->>U: Check your email, link valid 24 hours
    U->>A: letter link (1 click outside the app)
    A-->>U: Email confirmed
    U->>A: Sign in (1 click) + name/password (typing)
    A-->>U: Empty feed: "Open catalog"
    U->>A: Open catalog (1 click)
    U->>A: Add on a channel (1 click)
    A-->>U: "Channel added to your feed" + "Undo"
```

Total: 4 clicks in the app and 1 click on the letter link; 5 typed fields
(email, name, password and confirmation at registration, password at sign-in).

### Reading: mark read, save, share (F2, F13, F14)

```mermaid
flowchart LR
    subgraph Desktop["Wide screen: column"]
        D1["Button under the post<br/>Mark as read — 1 click"] --> D2["Post greyed,<br/>unread dot gone"]
        D3["Save button — 1 click"] --> D4["Label: Saved"]
        D5["Share button — 1 click"] --> D6["Toast: Link copied"]
    end
    subgraph Phone["Phone: deck"]
        P1["Swipe right — 1 gesture<br/>or Read button — 1 click"] --> P2["Next card<br/>Undo — 1 click"]
        P3["Swipe left — 1 gesture<br/>or left round button — 1 click"] --> P4["Saved / removed<br/>Undo — 1 click"]
        P5["Middle round button — 1 click"] --> D6
    end
```

### A collection from scratch (C1, C2)

```mermaid
sequenceDiagram
    participant U as Reader
    participant A as App
    U->>A: Folder "Channels and collections" (1 click)
    U->>A: name (typing) + Create (1 click)
    A-->>U: The new collection editor opens by itself
    loop Each channel
        U->>A: tick (1 click)
    end
    U->>A: Save (1 click)
    A-->>U: Feed of this collection, its name chip in the header
    U->>A: remove the filter — chip cross (1 click)
```

Fast path "channel into a collection": Folder (1) → "To a collection" on the
channel (1) → collection tick (1) = 3 clicks, no editor.

## Clicks per task

| Task (ID) | D clicks | M clicks | Typing / gestures | Total actions |
| --- | --- | --- | --- | --- |
| Sign in (A3) | 1 | 1 | name, password | 1 click |
| Registration to the feed (A2) | 4 in-app + 1 letter link | same | 5 fields | 5 clicks |
| First subscription from the catalog | 2 (Catalog + Add) | 2 | scrolling by eye | 2 clicks |
| Subscribe by link | 3 (Catalog, field, Add by link) | 3 | the link | 3 clicks |
| Subscribe from a channel page | 2 (open channel + Add to feed) | 2 | — | 2 clicks |
| Unsubscribe from the channels dialog (F12) | 2 (Folder + Unsubscribe) | 2 | — | 2 clicks, dialog closes, Undo available |
| Mark as read (F2) | 1 button under the post | 1 swipe or button | — | 1 action |
| Unmark | 1 the same button / `u` key | 1 Undo button in the deck | — | 1 action |
| Save / unsave (F13) | 1 button | 1 swipe or round button | — | 1 action |
| Share (F14) | 1 button | 1 middle deck button | — | 1 click + toast |
| Search posts (F7) | 1 click in the field (or `/` key) | 2 (magnifier + field) | query, 250 ms debounce | 1–2 clicks |
| Reset search | 1 (cross or Esc) | 1 (cross closes search) | — | 1 click |
| Show/hide read (F3) | 1 button in the header | 1 button above the feed | — | 1 click |
| Filter by channel, name click (F6) | 1 click on the name | 1 tap on the name | — | 1 click, chip cross removes it (1 more) |
| Filter by collection | 2 (Folder + collection name) | 2 | — | 2 clicks |
| Refresh the feed (F20) | 1 Refresh button | 1 button above the deck | pull gesture only on wide touch screens | 1 click |
| New posts (F9) | 1 "New posts: N" button | 1 button | — | 1 click |
| Open a frame (F15/F16) | 1 click on the frame | 1 tap | paging: arrows/swipe, 1 per frame | 2 clicks minimum (open + close) |
| Create a collection with channels (C1) | 3 + N ticks | 3 + N | name | 3+N clicks |
| Channel into an existing collection | 3 (Folder, "To a collection", tick) | 3 | — | 3 clicks |
| Edit collection contents (C4) | 3 + N ticks | 3 + N | — | 3+N clicks |
| Appearance settings | 3 (Profile, Appearance tab, control) | 3 | select: +1 click on the list | 3–4 clicks |
| Change email (A8) | 2 (Profile opens on Account, Save) | 2 | email + password | 2 clicks |
| Export backup | 3 (Profile, Data, Download) | 3 | — | 3 clicks |
| Import backup | 3 in-app + file picker in the OS | 3 + OS | file | 3 clicks |
| Connect Telegram | 3 (Profile, Telegram, Connect) | 3 | QR outside the app | 3 clicks |
| Sign out (A4) | 3 (Profile, Sign out, Sign out for sure?) | 3 | second press of the same button | 3 clicks |
| Reading 20 posts | 0 clicks (scrolling) | 20 actions (a swipe/button per post) | — | D: scroll, M: 20 gestures |

## What is clear, and what is hinted in place

Clear without training:

- Main actions are named with verbs ("Add to feed", "Mark as read", "Save") and
  change their label when done ("Saved", "Remove from feed").
- State is visible not by colour alone: the dot plus the word "Unread", the
  active-filter chip with a cross, the show/hide-read button naming the
  opposite action.
- Every action confirms its result: a toast for the copied link, an Undo line
  for 4 seconds after subscribing and deck gestures, a sync-status line on
  offline errors, errors naming the channel.
- An empty feed leads with a direct action (catalog/channels), not a dead end.
- On a phone the card actions are duplicated by labelled round buttons under
  the deck: the gesture is never mandatory.

Hinted in place, no training needed:

- Deck gestures are signed by the line "Swipe right: read, left: save" until
  the first swipe (once per device, dismissible); the stamp repeats the action
  during the drag itself.
- Pull-to-refresh shows its "Pull to refresh" hint permanently on touch-wide
  screens; on a plain monitor it is absent and the Refresh button is there.
- Deck buttons carry words ("Refresh", "Full screen"/"Collapse"), not icons alone.
- Shortcuts open from the "Shortcuts" button in the wide header and the `?` key;
  on a phone the help lives in the profile.
- Creating a collection opens its editor right away: ticks happen in the same
  visit instead of a second trip through the gear icon. The quick path through
  "To a collection" on a channel is still shorter (3 clicks against 3+N).

Verdict: the core tasks fit into 1–3 clicks and explain themselves with labels
on screen; gestures and shortcuts are now hinted where they are used.
