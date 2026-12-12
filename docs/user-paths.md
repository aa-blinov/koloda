# Koloda user paths

This document describes what a person does in the application, what result they
expect, and where it is already verified. Each path gets an ID. We validate the
work by these IDs: a check is named after its path, and a gap is visible at once.

Platforms: **M** phone (up to 640 px wide), **D** desktop, **M/D** both.

Coverage:

- `unit: name` — a test in `test_app.py`, no browser;
- `node: name` — a test in `ui/src/lib/*.test.js`, no browser;
- `browser`: `ui_paths_check.py` checks the path in a browser on the stand, see
  the Validation section;
- `none` — not verified automatically.

## 0. Who walks the app

- **Guest.** Sees only the sign-in screen. No catalog, no feed.
- **New reader.** Just registered, no subscriptions.
- **Regular reader.** 20–60 channels, a feed with read and unread posts, several collections.
- **Reader with Telegram.** Connected Telegram and sees their private channels.
- **Two devices.** Phone and desktop on one profile.

## 1. Sign-in and account

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| A1 | Guest opens the site | M/D | Sign-in screen with the "Sign in" / "Register" switcher, no feed | An address with `/verify` or `/reset` leads to its own screen | `unit: tab_bar_lives_inside_app_shell` (partially) |
| A2 | Registration: name, password and email. Email is always required | M/D | Profile created, letter with a link (202), sign-in after confirmation | No email (400); no working sending (503); name taken; invalid name characters; password shorter than 8 or longer than 128; invalid email | `unit: test_registration_without_email_is_refused`, `unit: password_reset_sets_a_new_password_and_the_link_works_once`, `browser`: `ui_paths_check.py` |
| A3 | Sign in | M/D | The feed opens with the profile's subscriptions and read marks | Wrong password; a lockout by name does not apply to other accounts | `unit: login_checks_password_and_logout_expires_session`, `unit: login_lockout_does_not_follow_the_username_alone`, `browser`: `ui_paths_check.py` |
| A4 | Sign out | M/D | Sign-in screen, session closed, data in place after sign-in | Sign-out asks for a second press within six seconds; an old tab after sign-out gets 401 | `unit: login_checks_password_and_logout_expires_session`, `browser`: `ui_paths_check.py` |
| A5 | Forgot password: letter, `/reset` link, new password, sign-in | M/D | Password changed, the old one rejected | Link reused (400); email not tied or not confirmed | `unit: password_reset_sets_a_new_password_and_the_link_works_once`, `unit: forgot_password_answers_the_same_for_strangers_and_unverified_mail` |
| A6 | Email confirmation by the `/verify` link | M/D | Email confirmed, a session opens | Link reused (400); expired link | `unit: password_reset_sets_a_new_password_and_the_link_works_once` (repeat 400), screen `none` |
| A7 | Resend the letter (button on the sign-in screen) | M/D | The letter goes out, the button is blocked for a while | Frequent presses: at most one letter per minute | `unit: resend_verification_waits_a_minute_between_mails`, button `none` |
| A8 | Change email in the profile | M/D | The new email waits for confirmation, after the link the address changes | No sign-in 401; wrong password 401; invalid address 400; mail disabled 503; email taken 409 | `unit: email_change_needs_the_password_and_a_confirmed_link` |
| A9 | Session expired mid-work | M/D | Any 401 returns to the sign-in screen, after sign-in the screen is restored | Unticked boxes in the collection editor | `unit: login_checks_password_and_logout_expires_session` (server), UI `none` |
| A10 | Sign in on a second device | M/D | Subscriptions, collections and read marks are the same; unsubscribing removes posts from an already open feed | Marks and subscriptions change on both devices | `unit: state_operations_merge_and_sync` (server), `browser`: `ui_paths_check.py` |

## 2. Feed

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| F1 | First sign-in without subscriptions | M/D | The empty feed leads by the "Open catalog" button straight to picking a channel | Subscriptions exist but every channel is closed | `browser`: `ui_paths_check.py` |
| F2 | Reading: the "Mark as read" button marks a post read (on a phone "Read" and a swipe right) | M/D | The post greys out, the mark reaches the server; scrolling itself marks nothing | A feed refresh and loading the next page mark nothing (F4) | `browser`: `ui_paths_check.py` |
| F21 | Phone deck: one card at a time, no vertical page scroll | M | One post shown, the next card peeks behind it, the page does not scroll; right reads, left saves; the mark and the save reach the server, the action can be undone; a saved post is read and does not return to the deck | A vertical gesture scrolls the card, not the feed; a short gesture does nothing; no deck on a desktop, there is a list | `browser`: manual walk on 420×900 and 1280×860 |
| F3 | "Hide read" and back | M/D | Read posts appear and hide; the choice is remembered on the device; on a desktop the button stands in the header under the search, on a phone above the feed | The button is pressed by default and read posts are hidden; pressing shows them and releases the button; no button in Saved, it would not work there | `browser`: manual walk on 420×900 and 1280×860 |
| F4 | A refresh does not mark posts that landed above the screen as read | M/D | After a pull gesture a new post at the top stays unread, and unscrolled posts do too | Scrolling after the refresh marks posts that moved up again | `browser`: `ui_paths_check.py` |
| F5 | Old unread posts (older than 14 days) | M/D | Visible in the feed on par with new ones and marked by scrolling the same way | No date counter or filter | `none` |
| F6 | Filter by channel or collection | M/D | The choice is made through the folder with channels and collections: the feed of that channel only, its name visible in a chip by the filters; on a desktop the chip is in the header under the search, on a phone above the feed; the cross removes it | Channel without posts; channel unsubscribed in another tab | `browser`: manual walk on 420×900 and 1280×860 |
| F7 | Search posts (the "/" field, at least two characters) | M/D | Matches, resetting the search returns the feed | Too short a query; empty result | `unit: feed_search_keeps_only_matching_posts` (server), field `none` |
| F8 | Loading the next page by scrolling to the end of the feed (the "Load more" button stays as a fallback) | M/D | The page appends without duplicates or gaps | Cursor at equal post times; a page error is not retried by itself | `unit: feed_paginates_without_duplicates_in_stable_time_order`, `browser`: `ui_paths_check.py` |
| F9 | The "New" button after new posts appear | M/D | The list updates at the top, the position is not lost | New posts arrived while the feed was closed | `none` |
| F10 | One channel does not answer | M/D | A warning naming the channel, other posts load, the channel's cache stays | Every channel down | `unit: one_failed_channel_keeps_cached_posts_and_reports_partial_error` |
| F11 | Cold start of a channel (no cache) | M/D | The feed waits for the answer up to eight seconds, without cache it is empty until the answer | The channel answers slower than eight seconds | `unit: feed_answers_from_cache_while_a_stale_channel_is_still_loading`, `browser` (timing visible) |
| F12 | Remove a channel from the feed by opening it | M/D | The channel disappears from the open feed at once, "Undo" appears for a few seconds | Undo returns the channel to its place; the channel was the selected filter or in a collection | `browser`: `ui_paths_check.py` |
| F13 | Save a post, remove from saved | M/D | The post appears in the "Saved" tab | Post deleted at the channel; post saved twice | `unit: saved_post_shows_in_saved_list_and_feed_flag`, `unit: saving_an_unknown_post_is_refused` |
| F14 | Share a post | M/D | The system "Share" opens or the link is copied | Browser without share support | `none` |
| F15 | Gallery and viewer | M/D | A frame opens the viewer, arrows and the "N of M" counter | One frame; an album of ten frames; video inside an album | `browser`: `ui_paths_check.py` |
| F16 | Swipe across frames in the viewer | M | A horizontal gesture pages, vertical and short ones do nothing | A gesture on video (do not page); a swipe from the first frame goes to the last | `browser`: `ui_paths_check.py` |
| F17 | A dead frame | M/D | An empty grey square, then a fresh frame with its caption | No fresh link: "Media unavailable, open in Telegram" | `unit: dead_frame_gets_fresh_links_from_telegram`, `unit: broken_frame_is_emptied_before_fresh_links_are_asked`, `browser`: `ui_paths_check.py` |
| F18 | Video in the feed | M/D | A player with a poster, pause and scrub | Video without a poster; a link with an expired token | `unit: private_video_can_be_scrubbed_with_range_requests` (private only), public `none` |
| F19 | Keyboard in the feed | D | `j` and `k` between posts, `n` to the first unread, `u` returns to unread, `?` for the list, `Esc` closes | Keys do not work while the cursor is in a field | `none` |
| F20 | Refresh | M/D | One explicit button in the desktop header and above the phone deck; it asks Telegram for a fresh page and says if a channel is still loading | A request is already running; Telegram does not answer | `browser`: `ui_paths_check.py` |

## 3. Collections

A collection is a named group of subscriptions. A collection feed is the same
feed with a filter: read marks and paging work the same inside it.

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| C1 | Create a collection: channel list, "New collection", name, ticks, "Save" | M/D | The collection appears in the list and is open in the feed at once | Empty name; spaces only; longer than 32 characters; no channels at all | `unit: collection_is_saved_renamed_and_deleted`, `browser`: `ui_paths_check.py` |
| C2 | Open a collection | M/D | A row in the list, only its channels in the feed, its name in the header. Collections in the list go by name | A collection channel unsubscribed | `unit: collection_feed_takes_only_its_subscribed_channels`, `unit: collections_are_listed_by_name_not_by_creation`, `browser`: `ui_paths_check.py` |
| C3 | Return to all channels | M/D | Feed with all subscriptions, filter removed | Collection chosen, then deleted | `browser`: `ui_paths_check.py` |
| C4 | Edit contents from the channel list ("Edit" in the row) | M/D | Ticks reflect the contents, after saving the list is updated | Untick everything; add a channel that is not subscribed | `browser`: `ui_paths_check.py` |
| C5 | Edit contents from the feed ("Edit collection" in the panel) | M/D | The editor opens at once, after saving the feed updates with no extra presses | Editor opened from the feed, not the list: focus returns to the button | `browser`: `ui_paths_check.py` |
| C6 | Rename | M/D | New name in the list and in the feed header | Renaming to the same name in a different case is allowed | `unit: collection_is_saved_renamed_and_deleted`, `unit: collection_names_are_unique_per_profile` |
| C7 | Delete a collection | M/D | The collection disappears, channels stay subscribed, the open feed returns to "All channels" | Deletion from another device before saving here | `unit: collection_is_saved_renamed_and_deleted`, `browser`: `ui_paths_check.py` |
| C8 | Duplicate name | M/D | The message "a collection with this name already exists", the editor does not close | Case and edge spaces are ignored | `unit: collection_names_are_unique_per_profile` |
| C9 | Empty collection | M/D | The feed says there are no channels and hints "Edit"; the header shows the name | Collection emptied by unsubscribing | `browser`: `ui_paths_check.py` |
| C10 | Unsubscribing from a channel that is in a collection | M/D | The channel disappears from every collection | Unsubscribe from another device | `unit: unsubscribing_takes_the_channel_out_of_collections`, `browser`: `ui_paths_check.py` |
| C11 | Stale editor: the collection was already deleted | M/D | The message "no such collection", the list refreshes, the row goes away | Deletion from the open editor | `browser`: `ui_paths_check.py` |
| C12 | No subscriptions but collections exist | M/D | The hint "subscribe in the catalog first", no "New" button | Subscriptions gone by unsubscribing from everything | `browser`: `ui_paths_check.py` |
| C13 | Limits: 50 collections, 200 channels in a collection | M/D | A clear refusal by message | The 51st collection 400, the 201st channel in a collection 400 | `unit: collection_and_subscription_limits_hold` |
| C14 | Read and unread inside a collection | M/D | Marks are shared with the feed, read posts hide the same way in a collection | A post read in "All channels", then opened in a collection | `browser` (read check) |
| C15 | Paging inside a collection | M/D | Following pages only from its channels | Collection shorter than one page | `browser` (read check), cursor walk over the API |
| C16 | Another profile's collections are invisible and unchanged | M/D | 404 on a foreign id | Guest | `unit: collections_belong_to_one_profile` |
| C17 | Keyboard in the list and the editor | D | Arrows through the list, Tab does not leave the editor, Esc closes the editor then the list | Focus after closing | full walk, `browser`: `ui_paths_check.py` |
| C18 | The "Edit collection" button on a collection in the channel list | M/D | Opens the collection editor at once | Without collections there is no button | `browser`: `ui_paths_check.py` |
| C20 | From a channel page "To a collection": the tick saves at once, the "In collections: …" mark on the page | M/D | The channel appears in the collection on the server, the mark matches | No collections: the dialog says there are none yet | `browser`: `ui_paths_check.py` |
| C21 | From the channel list in the feed: "To a collection" with the collection count; untick | M/D | The count in the button matches the ticks, unticking removes the channel | Channel in several collections | `browser`: `ui_paths_check.py` |
| C22 | A channel's collections are ticked; a new collection with this channel is created in the channel list | M/D | The tick saves at once, no "Save" button | No collections: the dialog says there are none yet | `browser`: `ui_paths_check.py`, `unit: collection_names_are_unique_per_profile` |
| C23 | A channel without a subscription does not offer "To a collection" | M/D | No button on the channel page | Channel subscribed but unsubscribed in another tab | `browser`: `ui_paths_check.py` |

## 4. Catalog

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| K1 | Open the catalog, sorting and categories | M/D | Channel list, the sorts "By subscribers", "By name", "By posts", a category filter | Empty category | `unit: catalog_reports_whether_more_pages_follow`, `unit: last_post_times_reads_the_newest_post_per_channel`, `unit: categories_keep_source_slugs_...` |
| K2 | Subscribe and unsubscribe by card | M/D | The button changes state, the channel appears in or leaves the feed | Double press; channel already in the feed | `none` (server: `unit: state_operations_merge_and_sync`) |
| K3 | Add by link or name | M/D | `t.me/name`, `@name` and a bare name are accepted, the channel joins the subscriptions | Invalid name; link to a private channel | `unit: channel_name_is_checked_before_it_reaches_the_address`, `browser`: `ui_paths_check.py` |
| K4 | Channel does not exist or is closed | M/D | A clear message, subscriptions unchanged | The channel answered with a captcha | `none` |
| K5 | Channel preview | M/D | Latest posts of the channel without subscribing | Channel without posts; Telegram did not answer in eight seconds: the message is "answering slowly", not "Channel not found" | `unit: preview_of_a_channel_telegram_has_not_answered_yet_is_not_called_missing`, `unit: channel_preview_pages_through_every_cached_post`, `unit: channel_without_posts_gets_zero` |
| K6 | "Show more channels" | M/D | The next catalog page appends below the list | Last page | `unit: catalog_reports_whether_more_pages_follow`, `unit: next_catalog_page_asks_telegram_for_the_offset` |
| K7 | Letter avatars and channel photos | M/D | The channel photo if there is one, otherwise a letter | Channel without a photo; a foreign host | `unit: takes_the_channel_photo_from_og_image`, `unit: ignores_other_hosts_quotes_and_a_missing_photo` |
| K8 | Guest opens the catalog | M/D | A 401 answer and the sign-in screen | Direct link to the catalog | `unit: catalog_is_for_signed_in_profiles_only` |
| K9 | The 200-subscription limit | M/D | The message "at most 200", the subscription is not added | Exactly 200; merging a list over the limit | `unit: collection_and_subscription_limits_hold`, the UI message `none` |
| K10 | Catalog categories: "All" first, the rest by Russian names, no duplicates; an error does not hide the row and can be retried | M/D | All categories TGMania returns, alphabetically | A category under different service slugs; TGMania does not answer | `browser`: `ui_paths_check.py`, `unit: build_walks_every_page_of_the_catalog`, `unit: one_category_with_several_slugs_is_listed_once_with_the_common_slug` |
| K11 | Phone: "All categories" expands the row and shows every chip | M | All chips visible, the row does not leave the screen | Few categories that fit: no button needed | `browser`: `ui_paths_check.py` |

## 5. Channel page

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| P1 | Open a channel from the catalog or the feed | M/D | Heading, meta, posts | Channel without an avatar | `browser`: `ui_paths_check.py` |
| P2 | Subscribe and unsubscribe by button | M/D | Button state changes, the feed updates | Button text appears slightly after the channel screen; unsubscribe from under a collection | `browser`: `ui_paths_check.py` |
| P3 | "Open in Telegram" | M/D | Link to the channel in Telegram in a new tab | Private channel: a `t.me/c/...` link | `browser`: `ui_paths_check.py` |
| P4 | Older posts: "Load more", end of history | M/D | Pages append, at the end "Older posts are in Telegram" | History already loaded | `unit: backfill_pages_older_posts_without_touching_the_cache`, `unit: backfill_marks_the_channel_done_on_an_empty_older_page` |
| P5 | "Back to catalog" | M/D | Return to the catalog, a sane scroll position | Direct link transition | `none` |

## 6. Profile

### 6.1. "Account" tab

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| PR1 | Give an email for recovery | M/D | A letter with a link, a clear message | Email taken; empty field | `none` (see A8) |

### 6.2. "Data" tab

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| D1 | Backup: download the file and upload it on another device | M/D | Subscriptions, collections and read marks carry over; the file goes into an empty profile, marks merge into any | Damaged file; file of another profile | `unit: export_gives_the_whole_feed_as_lines_one_record_each`, `unit: export_and_merge_carry_collections`, `node: backup.test.js`, `browser`: `ui_paths_check.py` |
| D2 | Channel list: download and upload (links per line) | M/D | Channels are added to the subscriptions, blank lines and duplicates are skipped | Invalid line; link to a private channel; over 200 | `unit: state_operations_merge_and_sync`, `node: backup.test.js`, `browser`: `ui_paths_check.py` |
| D3 | Channel history: the loading state per channel | M/D | Waiting, loading, paused after an error, done | t.me error; channel without history | `unit: history_status_names_the_state_of_every_channel`, `unit: channel_line_says_loading_only_once` |
| D4 | Connect Telegram: QR or link, "I confirmed the sign-in" | M/D | The account is connected, Telegram channels are visible in the list | Link expired; sign-in cancelled; Telegram not installed | `unit: start_answers_with_a_qr_of_the_link`, `unit: poll_refreshes_the_qr_while_waiting`, `unit: watch_recreates_expired_link_and_keeps_the_account`, `browser`: `ui_paths_check.py` (QR visible, white paper, black code) |
| D5 | Refresh the Telegram channel list and posts | M/D | List and posts are fresh | Telegram rate limit; no connection | `none` (server: `unit: channels_list_only_for_own_profile`) |
| D6 | Disconnect Telegram | M/D | Private posts leave the feed, data deleted | Disconnect from another device | `unit: unlink_wipes_profile_private_data` |

### 6.3. "Appearance" tab

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| V1 | Theme: dark, light, as in the system | M/D | The theme changes at once, is saved in the profile and moves to another device | The system theme changes during work | `unit: settings_survive_reload_and_reject_values_from_browser`, `unit: text_pairs_reach_4_5_in_both_themes`, `browser`: `ui_paths_check.py` |
| V2 | Font: system, classic, monospace | M/D | The font changes at once, is saved | Font did not load: fallback font | `unit: font_comes_from_our_own_address_as_woff2`, `unit: only_listed_font_names_are_served`, `browser`: `ui_paths_check.py` |

### 6.4. "Help" tab

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| H1 | List of keys | D | Keys described, they work outside input fields | Cursor in the search field | `browser`: `ui_paths_check.py` |

## 7. Private channels in the feed

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| PT1 | Pick private channels for the feed | M/D | Their posts in the common feed in common order | A channel the account no longer has | `unit: public_and_private_posts_share_one_order`, `unit: private_post_visible_only_to_the_profile_that_brought_it` |
| PT2 | A foreign profile does not see private posts | M/D | Empty, no error | The same channel at two profiles | `unit: profile_with_only_private_channels_does_not_see_public_cache` |
| PT3 | Background refresh of private channels | M/D | Posts arrive with no human action | A Telegram error is not retried more often than every 10 minutes | `unit: private_channels_in_the_feed_refresh_in_the_background`, `unit: private_channel_backs_off_after_a_telegram_error` |

## 8. Saved

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| S1 | The "Saved" tab: open, search, page through, remove | M/D | All saved posts, search by text with no gaps | Post deleted at the channel | `unit: saved_list_searches_text_and_pages_without_gaps`, `unit: saved_posts_need_a_profile` |

## 9. Errors and resilience

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| E1 | No network | M/D | A clear status, retry without a reload | Network returned during a request | `none` |
| E2 | t.me asks to wait | M/D | A message, retry later, no request storm | Captcha on one channel | `unit: failing_channel_is_not_retried_on_every_request`, `unit: fresh_links_report_telegram_errors_as_bad_gateway` |
| E3 | Page reload | M/D | Subscriptions, collections, read marks in place; the feed filter resets to "All channels"; "Hide read" is remembered | A collection was open before the reload | `browser`: `ui_paths_check.py` |
| E4 | Two devices change the same thing | M/D | The last save wins | One collection renamed on two devices | `none` |

## 10. Accessibility

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| X1 | Screen reader in overlays | M/D | Buttons with names, focus returns to where it was opened from | Editor opened from the feed | `browser` (focus check), full walk `none` |
| X2 | Text contrast 4.5:1 in both themes | M/D | Every pair passes | A new palette | `unit: text_pairs_reach_4_5_in_both_themes` |
| X3 | Tap targets at least 44 px on a phone | M | Rows and buttons at least 44 px | Icon button in the catalog | `browser`: `ui_paths_check.py` |
| X5 | Narrow phone: screens without overflow, labels intact | M | From 320 px no screen spills sideways, profile tabs are not cut by an ellipsis | Landscape orientation; the smallest screen | `browser`: `ui_paths_check.py` |

## 11. Navigation

| ID | Path | Pl. | Expectation | Edge cases | Coverage |
| --- | --- | --- | --- | --- | --- |
| N1 | Moving between sections: feed, catalog, saved | M/D | On a desktop the sections are in the sidebar on the left, on a phone in the bottom bar; the section signs are their own and the same in both places; the current section is named | Section chosen again: the screen returns to the top | `browser`: manual walk on 420×900 and 1280×860 |
| N2 | The channel page and the profile open over a section | M/D | A "Back" arrow in the header, no bottom bar on a phone, no search; on a desktop the section panel stays | The arrow leads to where you came from, not always to the catalog | `browser`: manual walk on 420×900 and 1280×860 |
| N3 | The browser back button and the address | M/D | The address changes (`#/feed`, `#/saved`, `#/cat`, `#/channel/<name>`, `#/me`), the browser button returns the previous screen | Address opened by link: the arrow leads to the feed, not off the site | `browser`: manual walk on 420×900 and 1280×860 |
| N4 | The scroll place of every screen | M/D | Returning from the catalog lands on the feed line where you stopped | Post images load later and shift the text | `browser`: manual walk on 420×900 and 1280×860 |
| N5 | Search belongs to the section | M/D | In the feed and in Saved posts are searched, in the catalog channels; each section keeps its own query; no search on a channel page or in the profile | Section switched and back: the query is in place | `browser`: manual walk on 420×900 and 1280×860 |
| N6 | The feed does not ask for posts twice and does not show foreign channels | M/D | One request per screen, the request carries the subscriptions | Subscriptions arrived after the feed | `browser`: request log |

## Open questions

1. ~~The "Unread" counter and filter counted only 14 days (F4, F5).~~ Resolved: the
   filter, the counter and the 14-day counting are removed from the interface and
   from `/api/feed`. One toggle remains: "Hide read".
2. ~~Quick "To a collection" from a channel row (C18).~~ Done: a button on the channel
   page and in the feed list, the "In collections" mark.
3. ~~Export and import do not include collections (D1).~~ Resolved: the export writes
   collections as `collection` records, the merge brings them into an empty profile
   together with the channels, under the same limits as the collection editor.
4. ~~Channel-list import: parsing the file in the browser is not covered (D2).~~ Resolved:
   parsing is back in the interface (`ui/src/lib/backup.js`), covered by node tests and
   the D2 browser check.
5. ~~Email is required when sending is enabled (A2).~~ Resolved: email is always
   required, registration does not pass without it.

## Validation

Checks by ID live in `ui_paths_check.py`, described in the README. Each check creates
its own profile through the API, so order does not matter. Result: PASS, FAIL or SKIP
with a reason. SKIP means the path cannot be checked on this stand (no posts, no album,
another device), not that it passed.

Last full run on an empty stand without mail (October 28): desktop 43 PASS, phone
14 PASS, 0 FAIL. SKIPs remain at checks of a foreign device and at three paths that
have nothing to feed on the stand: F8 (no second page of posts), F16 (no album of
three or more frames), F17 (no dead frames). They were not passed. The runner warms
the stand before the checks (`warm_up`): without it the first check on an empty
database is red because of channels still being read from t.me. F22 does not fetch a
fresh Telegram page, it checks the post's place after an undo: the request goes
without `refresh=1`.

On November 19, D1 and D2 were run on a clean stand (Windows, Chrome): 2 PASS. Before
that, both file parsers were deliberately broken: the checks went red ("subscriptions
did not carry over"), after restoring they are green again.

On November 19 phones were probed on five screens each: 320×568, 360×800, 390×844,
420×900 and landscape 740×360. Before the fixes the sign-in screen overflowed at 320
(44 px) and 360 (4 px), and the profile tabs were cut by an ellipsis ("Telegram" lost
its tail at 320 and 360). After the fixes there is no overflow or cut label on any
screen. The new X5 check holds this: with deliberately restored tab sizes it is red
("tab labels cut: Telegram"), after restoring it is green.

Not yet checked in a browser (and why):

- A5 to A8 mail: needs SMTP or letter interception;
- A9, A10: session expiry and two devices;
- F1, F5, F6, F7 (search field), F9, F10, F11, F13, F14, F18, F19: need separate scenarios;
- C13 limits in the browser (checked by the server);
- C14, C15, C16: partially inside C19; another profile through the browser;
- K1, K2, K4 to K9 catalog: sorts, cards, the limit;
- P4, P5: channel history and the return from a channel;
- D3, D4, D5, D6: channel history, Telegram by QR;
- E1, E2, E4, X1: network, t.me captcha, a two-device conflict, a screen reader;
- N1 to N6 navigation: walked manually in a browser on 420×900 and 1280×860, not yet
  ported to `ui_paths_check.py`.

Before trusting a green result, a check is broken on purpose. Unit: a reused password
reset token falls without removing the token. Browser: a copy where the feed ignores
collections falls at C2 and C5; a copy with the old mark that marked posts inserted by
an update falls at F4 (three unseen posts marked), the new one passes; a copy where
the file parser loses channels falls at D1 and D2.
