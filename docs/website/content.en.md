# SPDsongtag website copy — English

## title

Your music.
Finally in order.

## intro

A self-hosted library tagger and organizer for the music you already own. Identify albums, tidy metadata and keep full control over every change.

## nav

- Features
- Gallery
- Install
- Release

## badge

PRIVATE DEVELOPMENT PREVIEW

## scope

Safe by default

## featuresTitle

From messy files to an ordered library.

## featuresIntro

A single, browser-based workspace for reviewing and improving your local music collection.

## features

### Identify albums

MusicBrainz matching with evidence and confidence scores. Review uncertain releases before any change.

### Artwork and tags

Read embedded and local artwork first. Compare proposed metadata and preserve existing tags by default.

### Controlled automation

Schedule scans and matching; opt in to writes only for your chosen scope and confidence policy.

### Folder and file organization

Choose folders and naming templates, preview paths and confirm renames, or schedule them for recognized albums; undo when safe.

### History and reports

Inspect provider requests, actions and errors. Export CSV or JSON with actual outcomes.

### Notifications

Local alerts and optional Discord, Telegram and ntfy, with per-channel controls.

## gallery

See the actual workspace.

## galleryIntro

Real screenshots from the development build using a disposable, fictitious library and fixture-only metadata. Dark and light views in both languages.

## images

### Dashboard

Library overview, scan and automation controls.

### Album preview

The selected release, artwork and proposed metadata.

### Automation

Scope, confidence thresholds and scheduling.

### History and reports

Provider and job events with filters.

### Library organizer

Manual preview of naming rules and eligible changes.

### Notifications

Local job and automation events, without external channels enabled.

### Mobile dashboard

Responsive browser access on a narrow screen.

## installTitle

Run it in your own homelab.

## installIntro

The project is still private and under development. The example below is for authorized testing; a public release will be announced separately. Start with a copied library and read-only access.

## steps

- Create an administrator using the first-launch browser wizard. Do not expose an uninitialized service to untrusted networks.
- Review metadata and artwork. For writes, explicitly enable both the RW mount and write policy, then test on copies.
- Keep /data and your backups private. Use a trusted HTTPS reverse proxy for remote access.

## releaseTitle

Development status

## releaseText

The development version is not a public release. Public repository and container publication are gated on privacy, dependency and image review, real installation and functional acceptance. No hosted music service or audio downloads.

## guide

Installation guide

## source

Source repository

## releaseLink

Releases (when available)

## language

Polski

## theme

Theme

## dark

Dark

## light

Light

## support

Buy me a coffee

## footer

Designed by

## docs

Documentation

## license

GPL-3.0-or-later · development

## private

Private preview · No public release yet

## consent

### title

Statistics

### text

May I use Google Analytics to see which parts of this page are useful? Nothing is loaded before you agree. This concerns the project website only; the SPDsongtag application has no telemetry.

### yes

Accept

### no

Only necessary

### again

Privacy settings

## public

### badge

PUBLIC BETA

### galleryIntro

Real screenshots from the beta build using a disposable, fictitious library and fixture-only metadata. Dark and light views in both languages.

### installIntro

Download the beta image from GHCR or build from source. Start with a copied library and read-only access.

### releaseTitle

Beta release

### releaseText

This is a test release for feedback, not a production-ready release. Back up your data and music. Test write and rename operations on copies before changing your library. No hosted music service or audio downloads.

### releaseLink

Releases

### license

GPL-3.0-or-later

### private

Public beta · Test with copies first

## composeGenerator

### title

Docker Compose generator

### intro

Configure your deployment and enter one or more host paths to music libraries. YAML is generated locally in your browser.

### dataPath

Host data directory

### bindIp

Listen on IP address

### port

Host port

### allowedHosts

Allowed hosts (comma-separated)

### uid

User ID (PUID)

### gid

Group ID (PGID)

### timezone

Time zone

### libraries

Audio libraries

### libraryPath

Host library path

### alias

Library folder name

### add

Add library

### remove

Remove

### write

Enable writing to audio libraries (tags and renaming)

### https

Use secure cookies (HTTPS only)

### copy

Copy YAML

### download

Download YAML

### copied

Copied to clipboard.

### selected

YAML selected; copy it manually.

### invalid

Correct the highlighted values to generate valid YAML.

### output

Generated Docker Compose YAML

### hint

Start with copies and read-only mounts. Paths and settings stay in this browser; they are not sent to a server.

### multipleHint

A single library is mounted at /music; multiple libraries are mounted at /music/<folder name>. Keep these names unchanged when updating an existing instance.

### writeWarning

Writing enabled: all selected audio libraries will be mounted read-write. Test on copies and back up your files first.

### required

Enter at least one audio library path.

### duplicate

Data directory and audio-library paths must be different and must not overlap.

### pathError

Use an absolute Linux host path or a relative path starting with ./ or ../, not the filesystem root.

### aliasError

Library folder names must be distinct and contain only letters, numbers, dots, underscores or hyphens (start with a letter or number).

### hostError

Enter explicit hostnames or IP addresses, without URLs, spaces, wildcards or invalid ports.

### portError

Enter a port between 1 and 65535.

### idError

Enter a numeric non-root ID between 1 and 65535.

### tzError

Enter a valid IANA time zone, e.g. Europe/Warsaw.

### bindError

Enter a valid IPv4 address (127.0.0.1 is the safe local default).

