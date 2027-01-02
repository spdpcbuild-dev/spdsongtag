**English** | [Polski](README.pl.md)

# SPDsongtag

![SPDsongtag icon](frontend/public/favicon.svg)

Self-hosted Music Library Tagger & Organizer.

**0.7.8-beta.1 — public beta, not a stable release.** Real metadata-only scanning, MusicBrainz album matching, artwork, preview, write and undo, manual library organization and controlled automation. Always review changes and test on copies before changing your library.

[Project page](https://spdpcbuild-dev.github.io/spdsongtag/) · [Releases](https://github.com/spdpcbuild-dev/spdsongtag/releases) · [Container package](https://github.com/users/spdpcbuild-dev/packages/container/package/spdsongtag-beta) · [Plan](docs/PLAN.md) · [Status](docs/STATUS.md) · [Release readiness](docs/PUBLICATION_CHECKLIST.md) · [Security](SECURITY.md)

![SPDsongtag dashboard (English, synthetic library; actual 0.7.8-beta.1 capture)](docs/website/assets/dashboard-en-dark.webp)

[GPL-3.0-or-later license](LICENSE) · [Third-party notices](NOTICE.md) · [☕ Buy me a coffee](https://buymeacoffee.com/spdpc) · [Designed by SPD PC](https://spdpc.pl/) · [SPD web](https://www.spdweb.pl/)

## Installation / Docker Compose

Only use a separate test directory containing **copies** or synthetic audio. Do not mount the production library for write testing. The public beta package supports anonymous pulls on AMD64 and ARM64. [Audited prerelease and SBOM](https://github.com/spdpcbuild-dev/spdsongtag/releases/tag/v0.7.8-beta.1). The Compose image is `ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.8-beta.1` and defaults to loopback, read-only music and disabled writes.

```bash
git clone -b beta https://github.com/spdpcbuild-dev/spdsongtag.git
cd spdsongtag
mkdir -p data test-music
docker compose pull
docker compose up -d --wait
```

Open http://localhost:18787 after the container is running. On a new installation, create the administrator in the web wizard with a username and password (12–256 characters); no setup token or password file. The wizard closes permanently once the account is created. Existing password-only installations migrate to username `admin` and retain their password and library data. The password is stored as an Argon2id hash. Do not expose an uninitialized instance to untrusted networks: the first visitor with access can create the administrator. The default Compose port binds to loopback; explicitly set `SPDTAG_PORT` and `SPDTAG_ALLOWED_HOSTS` in a local `.env` for trusted LAN/reverse proxy access. For HTTPS use `SPDTAG_SECURE_COOKIE=true`. This beta requires no registry login. Use a trusted LAN or VPN; do not directly expose it to the Internet. No telemetry or audio streaming. Host paths and credentials belong only in the local deployment configuration, never the source or image.

The default music mount is read-only. Scan and preview first. To test approved tag writes **on copies only**, set:

```dotenv
SPDTAG_MOUNT_MODE=rw
SPDTAG_WRITE_ENABLED=true
```

Recreate with `docker compose up -d`; explicit confirmation is still required. Originals are stored in `/data/undo`; allow space for copies and temporary files. Back up /data and keep snapshots. Stop other file editors before applying changes. Organization and scheduled processing are opt-in. The organizer applies only within explicitly selected folders, based on a fresh preview and separate confirmation. Keep automation paused until you have tested its scope, thresholds, permissions and Undo on copies. No automatic deletion.

MusicBrainz lookup uses the public service (non-commercial use, request limiter, local cache). AcoustID requires an application client key and fpcalc; Cover Art Archive provides optional artwork. No recording is downloaded. Respect service/data licenses; see [PLAN](docs/PLAN.md).

## Manual review (development)

**Review queue:** the highest-scoring candidate is preselected for a read-only tag preview. Select albums (Select all selects only the current page), choose **Accept best matches**, inspect the proposed releases and confirm. Only selected albums with recommendations are queued, tags only; artwork remains separate. Click anywhere on an album card or table row to open it; selection checkboxes do not navigate. Mobile album cards have a larger artwork/title block, compact file/format information and one row of tag, artwork and status metrics.

**Save and next** adds the exact selected proposal set to the durable server job queue, then opens the next album without waiting for tag or artwork writes. A rejected submission keeps the current album open. The single write worker continues in the background; the review session confirms queue acceptance and shows the pending count. Completed and failed writes are recorded in Jobs with the album name and a direct link to the exact job in History; no stack of background error notifications interrupts review. Jobs and History remain available after reloading or signing in again. Ordinary single-album Save still waits for verification; bulk confirmation, write permissions, readback and Undo are unchanged.

## Automation, history and notifications

- In Automation, optionally set **Start time** in the container's `TZ` (UTC if unset). The first scheduled run waits until the chosen local time; whole-day intervals retain that clock time across daylight saving changes. Other intervals repeat in elapsed hours. Leave blank for the original interval behavior. Run now keeps a future scheduled slot; overdue cycles run once when the worker is available, not in a burst.
- Scheduled matching honors the chosen scope and confidence policy. A bad individual file does not prevent other complete albums from being matched. Incomplete albums, unconfirmed editions, a missing mount or a changed source inventory cannot authorize automatic writes. Request limits postpone work until the provider permits retry, including across restart. Use **Run now** to start a cycle manually; an already running cycle is not duplicated. After the safety migration, automation remains paused until you explicitly resume it.
- The organizer works **manually**; since 0.7.8-beta.1 Automation can also organize already recognized albums on a schedule, in its own explicit scope, off by default, with report-only cycles until automatic writes are confirmed. Configure allowed folders and exclusions, choose a naming template, prepare a preview, select eligible rows and confirm. Files in other folders, compilations and ambiguous editions remain protected. The UI distinguishes the configured write flag from the actual mounted filesystem's write capability; it never remounts or writes a test file to determine this.
- **History and reports** includes provider/cover requests, job and automation events, verified tag writes/undo and rename plans/results. Filter by category, status, date, run or job; export CSV/JSON; click each summary tile for that cycle's details. Existing old cache entries are not retroactively reconstructed as events. Technical history retention is separate from rollback snapshots.
- **Notifications → Notification settings**: notifications are local by default. Configure optional Discord, Telegram or ntfy per channel, with language EN/PL, categories, severity and grouped error threshold. Enable a channel only after providing its credentials and choosing to send there. No historical notification replay when enabling a new channel; aggregated notifications prevent per-file message spam. Each channel has an explicit test button.
  - **Discord:** in the intended server/channel's Integrations, create a webhook, copy its HTTPS URL and paste it into the channel settings. [Discord webhook documentation](https://support.discord.com/hc/en-us/articles/228383668-Intro-to-Webhooks).
  - **Telegram:** create a bot with @BotFather, start it or add it to the intended chat, and configure its bot token and the destination chat ID or supported channel username. [Telegram bot documentation](https://core.telegram.org/bots/features).
  - **ntfy:** enter the full topic URL on your server or provider, optionally an access token; use HTTPS for token-authenticated delivery. [ntfy publish documentation](https://docs.ntfy.sh/publish/).
  - Credentials are stored in the private data directory, not returned in plaintext by the API or notifications. Keep the instance's data and backup private. Test delivery yourself to confirm actual external connectivity; CI uses mocked transport, not real recipient channels.

## Reverse proxy and updating an existing installation

Configure the **external Host** in the local environment, without a scheme, path or wildcard. For example, on a host with TLS terminated by a trusted Caddy/Nginx proxy:

```dotenv
SPDTAG_PORT=127.0.0.1:18787
SPDTAG_ALLOWED_HOSTS=localhost,127.0.0.1,music.example.test
SPDTAG_SECURE_COOKIE=true
```

The proxy must preserve the public Host authority (including a non-standard port); Caddy does so by default, while Nginx can use `proxy_set_header Host $http_host;`. It should forward HTTPS traffic to the configured local HTTP listener. The app does not trust a forwarded Host or wildcard, verifies browser Origin against the actual Host, rejects HTTP Origin when secure cookies are configured, and requires CSRF on authenticated mutations. Do not expose the uninitialized setup wizard outside a trusted LAN/VPN. The container's loopback health probe uses an explicitly allowed Host, so a DNS-only allowlist does not break health checks.

Before updating, pause automation and let active writes reach a safe checkpoint. Back up the entire /data directory and keep the previous image digest. Edit the image tag to a verified beta release, run `docker compose pull`, then `docker compose up -d --wait` using the same Compose project, named container, environment and mounts. Never run two instances using the same database or allow concurrent writes to the same library. Keep beta automation paused until you are satisfied with a copied-library test. No image is remotely installed by CI.

## Development

```bash
pip install -r requirements.txt -c requirements.lock.txt
npm ci --prefix frontend
npm run build --prefix frontend
PYTHONPATH=backend python -m unittest discover -s tests -v
PYTHONPATH=backend python tests/live_musicbrainz.py
```

The deterministic tests generate silent synthetic files via ffmpeg. Live metadata verification requires outbound access. CI verifies both architectures; release publication is a separate audited, owner-approved step. A separate live MusicBrainz test reports provider availability accurately.

- [Plan / status](docs/PLAN.md)
- [Product website](docs/website/README.md)
- [Agent workflow](AGENTS.md)

## Artwork settings

In Settings → Artwork sources, enable and order embedded artwork, local `cover.jpg` / `folder.jpg` / `front.png`, exact Cover Art Archive releases and optional release-group fallback (no API key), Fanart.tv (optional project/personal keys; see the provider's [API access](https://fanart.tv/get-an-api-key/)) and Wikimedia Commons (only linked Wikidata entities with permissive image licensing). Release-group and alternative sources require manual verification. Keys remain in local data and are masked in the UI. Images are size/format-validated, cached under /data and never bundled with the app. Respect individual image rights and attribution. The missing-artwork report uses indexed tags; search per album, choose a candidate, then confirm embedding. Existing embedded artwork is protected. No automatic changes during scanning, and no new provider calls during Apply. Use background artwork processing only within a deliberately configured automation scope; test on copies before accepting changes.
