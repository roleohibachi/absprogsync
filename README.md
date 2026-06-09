# absprogsync

Compares audiobook reading progress between two [Audiobookshelf](https://www.audiobookshelf.org/) users and serves the result as a self-refreshing web page.

DISCLAIMER: Totally vibecoded. I read through it, and it seems good enough to me. This example uses cloudflare tunnels, which can provide an authentication layer. I would recommend you use this, especially since it wasn't coded by a professional.

```
  The Name of the Wind  —  Patrick Rothfuss
  ──────────────────────────────────────────────────────────────────────────────
  ▶ alice   [████████████░░░░░░░░░░░░░░░░░░]   40.0%  (8:22:14)  ·  Chapter 12, 0:04:37 in chapter
  ⏸ bob     [██████████████████░░░░░░░░░░░░]   60.3%  (12:37:01)  ·  Epilogue, 0:00:12 in chapter
  Total duration  20:53:44
  bob is ahead by 4 hours 14 minutes 47 seconds
```

## How it works

- Calls `GET /api/me` for each user to retrieve their in-progress items and progress timestamps.
- Calls `GET /api/items/<id>` to fetch chapter metadata.
- Intersects both users' in-progress libraries and prints shared books only.
- Every 5 minutes, writes `index.html` to the `www/` subdirectory, served by Python's built-in HTTP server.
- Indicates play/pause status by looking for server-side progress updates in the last 5 minutes. This works whether playback is direct or local (downloaded), but obviously not while a user is offline. 

## Requirements

- Docker and Docker Compose
- An existing Audiobookshelf instance
- API tokens for two users (see below)

## Getting API tokens

1. Log in to Audiobookshelf as an admin.
2. Go to **Settings > Users**.
3. Click a user, then scroll to the **API Token** section and copy the token.
4. Repeat for the second user. An admin user can generate both users' tokens, or they can do it independently.

## Setup

### 1. Place the files

Copy `.env.example` to `.env` and fill in your values.

### 2. Configure Cloudflare Tunnel

This is optional, but it's what I'm using, so I'm sharing it.

In the [Cloudflare Zero Trust dashboard](https://one.dash.cloudflare.com/), add a new tunnel and copy the token.

Paste the token into docker-compose.yml.

Then...
1. Go to **Networks > Connectors**.
2. Select your tunnel and click **Edit**.
3. Open the **Public Application Routes** tab and click **Add a public hostname**.
4. I used two public hostnames, one for ABS (http://audiobookshelf) and one for the sync displayer (http://absprogsync:8080). 

> The `absprogsync` service must be on the same Docker network as the `cloudflared` container. By default, all services in the same `docker-compose.yml` share a network automatically. That's why cloudflare can resolve the container names.

5. Configure https and authentication as you like, using Cloudflare. 
6. Save. Wait for DNS to propagate. Visit the domains you configured.

## Updating

Because the service uses a pre-built image rather than a local build, updates require no rebuild:

```bash
docker compose down
docker compose pull
docker compose up -d
```

Changes to `compare_progress.py` take effect immediately without rebuilding.


## Running locally for testing

```bash
cp .env.example .env
# edit .env with real values

pip install -r requirements.txt
env $(grep -v '^#' .env | xargs) python compare_progress.py
```


## Configuration reference

| Variable | Default | Description |
|---|---|---|
| `ABS_URL` | `http://audiobookshelf:13378` | Base URL of your Audiobookshelf instance |
| `API_KEY_1` | _(required)_ | API token for user 1 |
| `API_KEY_2` | _(required)_ | API token for user 2 |
| `INTERVAL` | `300` | Seconds between progress checks |
| `HTML_OUT` | `www/index.html` | Path to write the HTML output |
