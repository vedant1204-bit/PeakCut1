# Putting PeakCut on a server

PeakCut runs as three containers on one Linux server: the app, PostgreSQL, and Caddy (which handles HTTPS).

## What you need

- A Linux server with Docker. Clipping is CPU work: plan on **8+ CPU cores, 16 GB RAM and 200+ GB of disk** if
  several people will use it. Transcription runs at roughly 10x real time per video on 4 cores.
- A domain name pointing at the server (an `A` record).
- An AI key (see "Choose your AI" in the README). Optional: a Google "Web application" OAuth client, and an SMTP
  service for emails.

## Steps

1. Copy this folder to the server (or `git clone` it there).
2. `cp .env.example .env` and fill it in: the AI lines, `PEAKCUT_DOMAIN`, `POSTGRES_PASSWORD`, and
   `COMPOSE_PROFILES=own-https` if the server is PeakCut's alone. Put key files, if you use files, in `./secrets/`.
3. `docker compose up -d --build`
   The first start downloads the speech model (about 480 MB) and creates the database tables.
4. Open `https://your-domain` and sign up. With Docker, accounts are on (`PEAKCUT_ACCOUNTS=1`), so everyone signs in.
   Every new account is a normal user.
5. Make yourself an admin, on the server: `docker compose exec app python -m studio.admin grant you@example.com`
   The admin dashboard is then at `https://your-domain/admin`. It answers "not found" for everyone who is not an
   admin, and no page or web request can make someone an admin: only that command can.
6. Sign in as that admin, open **Settings, AI**, and add your AI key there (or put it in `.env`).

## Connecting YouTube, Instagram and TikTok

People connect their accounts with one click in **Settings, Connected apps**: they press Connect, sign in on the
platform's own page, and come back. For that, the server needs one app registered with each platform. An admin can
do it right there: press **Set up** on a platform, follow the steps shown, and paste the app's id and secret (or put
them in `.env`, see `.env.example`). The redirect address to register is shown in the panel, with a Copy button.

- **YouTube** (Google Cloud): an OAuth client of type Web application, with YouTube Data API v3 turned on. Until
  Google verifies the app, people see a warning screen and uploads stay private.
- **Instagram** (Meta for Developers): a Business app with Instagram (API setup with Instagram login). Works with
  Creator and Business accounts. Until Meta reviews the app, only accounts added as testers can connect. Instagram
  fetches each clip from a one-hour signed link on your site, so the site needs a public https address.
- **TikTok** (TikTok for Developers): an app with Login Kit and the Content Posting API (Direct Post), scopes
  `user.info.basic` and `video.publish`. Until TikTok audits the app, clips are posted as private (PeakCut does
  this by itself and says so on the account).

Instagram and TikTok only accept https redirect addresses.

## Google setup (sign-in and YouTube)

In Google Cloud, create an OAuth client of type **Web application** with these redirect URIs:

- `https://your-domain/auth/google/callback`
- `https://your-domain/oauth/youtube/callback`

Enable **YouTube Data API v3** in the same project. Posting publicly to YouTube needs Google's API audit;
until then uploads from the API stay private.

## Email

Set the `PEAKCUT_SMTP_*` lines and `PEAKCUT_MAIL_FROM` to send password-reset and confirmation emails through any
SMTP service. On a public site also set `PEAKCUT_VERIFY_EMAIL=1`, so people confirm their address before clipping.
Without SMTP on an HTTPS site, no reset emails can be sent.

## Oracle Cloud Always Free VM (not suitable if you require no card)

Oracle requires credit/debit-card details for Free Tier account identity verification, so this option does not meet
a strict no-card requirement. See Oracle's [Free Tier FAQ](https://www.oracle.com/cloud/free/faq/). The VM resources
may be Always Free eligible, but account signup is not cardless; availability and uptime are also not guaranteed.

PeakCut is a long-running Docker app, so deploy the existing Compose stack on a VM rather than as a serverless
function. On Oracle Cloud, select only resources explicitly marked Always Free eligible in the console. The
Always Free Ampere A1 allowance is ARM-based; the pinned Sherpa ONNX package used for local transcription publishes
an ARM64 Python 3.11 wheel, but the full image still needs to be built and tested on the chosen VM before relying on
it. Choose a home region with capacity. Free capacity can be unavailable and provider terms can change; Oracle may
reclaim qualifying idle compute, so this is not guaranteed uptime.

1. Create an OCI account yourself, then create an Always Free eligible Ampere VM, with enough boot-volume space
   for Docker, the speech model, and PeakCut's data. Do not select resources that are not marked Always Free.
2. Add inbound rules for TCP 80 and 443 to the VM's security list/network security group; restrict SSH (TCP 22) to
   your own IP where practical. Keep PostgreSQL's port private; Compose does not publish it publicly.
3. Install Docker Engine and the Compose plugin using Oracle's instructions for that VM's operating system. Clone
   PeakCut, create `.env`, and apply the environment settings below. Use a public HTTPS domain pointing at the VM;
   YouTube/Instagram OAuth and Instagram media retrieval need stable public HTTPS URLs.
4. Set `COMPOSE_PROFILES=own-https`, `PEAKCUT_DOMAIN`, `PEAKCUT_ACCOUNTS=1`, `PEAKCUT_MAX_USER_GB=10`,
   `PEAKCUT_SOURCE_RETENTION_DAYS=7`, and a strong `POSTGRES_PASSWORD`. Set your chosen AI provider/key in the
   private `.env` or PeakCut AI settings. Start with `docker compose up -d --build`.
5. Sign up through the HTTPS site, then grant your account admin on the VM using the command in the main setup
   steps. Configure the YouTube and Instagram OAuth apps and connect both accounts in PeakCut.

The Compose `data` and `pgdata` named volumes are stored on the VM's remote persistent disk, not on your personal
computer. Keep the VM and both volumes; deleting the VM or its storage can delete your data. A 10 GB per-user quota
is an application limit, not a hard VM-volume limit. Test upload, clipping, and scheduled posting before relying on
automation. This option can target $0 compute only while the selected resources remain within Always Free allowances;
a domain, any out-of-tier resources, and AI-provider usage may still cost money.

## Personal deployment: S3-compatible media storage and retention

PeakCut can offload completed-job media to an S3-compatible bucket. Set `PEAKCUT_S3_BUCKET`,
`PEAKCUT_S3_ENDPOINT`, `PEAKCUT_S3_ACCESS_KEY`, and `PEAKCUT_S3_SECRET_KEY` in `.env`; set the region and
addressing style if your provider requires them. Set `PEAKCUT_S3_MAX_GB=10` for a nominal 10 GB budget.
PeakCut uploads media only when the bucket has enough room; if it cannot verify capacity or an upload fails, it
keeps that file on the server disk and writes a warning to the app log. The bucket should be dedicated to PeakCut,
with list, read, write, and delete access. Keep your bucket private; PeakCut uses short-lived signed links where
needed.

Set `PEAKCUT_MAX_USER_GB=10` and `PEAKCUT_SOURCE_RETENTION_DAYS=7` for the requested personal-use budget and
retention policy. PeakCut then removes source videos and clip source fragments seven days after successful processing.
With S3 storage enabled, completed media is offloaded to the bucket and expired sources are deleted there too;
without S3, all files stay on the remote server's persistent `/data` volume (not on your personal computer).
Finished clips and covers are kept until you delete the corresponding video or clip. This does not remove posts
from Instagram or YouTube. Processing still needs temporary local disk on the online server. PostgreSQL stays in
the separate `pgdata` volume. For an 8–10 GB media budget, use the app limit and monitor server volume usage; the
server volume also contains metadata, the model and working files.

A bucket quota is an application-side estimate based on listing bucket objects, not a hard provider-enforced quota.
Use a dedicated bucket and, if available, configure a provider-side cap too. The free status and permanence of any
provider tier are not guaranteed; confirm current storage, egress, and request limits with that provider before
relying on it for unattended posting.

## Good to know

- **Data**: by default, accounts and AI usage are in the `pgdata` Docker volume; small job metadata, the model,
  and working files use `data`. Back up both, and the object-storage bucket. `docker compose exec db pg_dump -U peakcut peakcut > backup.sql` dumps the database.
- **Capacity**: `PEAKCUT_JOB_WORKERS` is how many videos are processed at once; `PEAKCUT_MAX_LIVE` is how many live
  streams are recorded at once. Raise them only as far as the CPU allows.
- **One server only**: jobs and live recordings run inside the app process. Do not start a second copy of the app
  against the same data.
- **YouTube downloads from data centres** are sometimes refused by YouTube ("confirm you're not a bot"). If links
  fail on the server but work at home, the server's address is the cause. PeakCut then pauses YouTube links for a
  few minutes and says so; uploads and Twitch or Kick links keep working.
- **Updates**: `git pull && docker compose up -d --build`. A restart pauses videos in progress (they pick up
  where they stopped) and live recordings (clips already found are finished from the saved stream).
- **Open sign-up**: anyone who can reach the site can make an account and use your AI key. On a public address,
  keep the limits in `.env` sensible, or put the site behind your own access control.

## A server that already runs other sites

Leave `COMPOSE_PROFILES=own-https` out of `.env`. PeakCut then listens only on `127.0.0.1:8765` and the web
server that is already there forwards the domain to it: see `deploy/nginx-peakcut.conf`, or
`deploy/docker-compose.traefik.yml` for Traefik.

## Cloudflare CDN in front

With the record proxied (orange cloud):

- Set `PEAKCUT_CLIENT_IP_HEADER=CF-Connecting-IP` in `.env`, so rate limits see each visitor, not Cloudflare. The
  header is only believed for connections that really come from Cloudflare's address ranges.
- Images, videos and scripts under `/brand/` and `/assets/` are cached by Cloudflare automatically. Signed-in
  pages, clips and the API send `private` or `no-store` and are never cached by Cloudflare.
- Use SSL/TLS mode Full (strict) with a Cloudflare origin certificate in `secrets/` and
  `PEAKCUT_CADDYFILE=Caddyfile.origin`.
- Cloudflare's standard plans refuse requests over 100 MB. PeakCut sends big uploads in pieces
  (`PEAKCUT_UPLOAD_PART_MB`, 40 by default), so large files still work.

## Speech to text on a graphics card

Optional. A second machine with an NVIDIA card can do most of the transcription much faster:
`deploy/gpu/docker-compose.yml` runs it, and `PEAKCUT_ASR_URL` plus `PEAKCUT_ASR_TOKEN` on the main server point
at it. Keep its port closed to the internet. If it is unreachable, the main server carries on with its own
processor.
