# SOVEN Commerce: hosting for Phase 3

Nothing here has been bought or deployed. Phases 1 and 2 run on any computer.

## What Phase 3 needs

| Need | Why |
|---|---|
| Always on | Shopify gives a webhook 5 seconds to answer, and stops retrying after about 4 hours |
| A disk that survives restarts | The SQLite database |
| **One** copy of the service | SQLite is a file on one disk; two servers can't share it |
| HTTPS on a public address | Webhooks. A subdomain of greyeverstead.com works |
| About 512 MB memory | One small web process and one worker; 1 GB is more comfortable |
| Python 3.12, clock kept in sync | Expiry and signatures depend on time |
| Secrets outside the code | Shopify's client id and secret |
| Restart on failure, and an outside uptime check | So a silent stop is noticed |

The service, still to be built, has two parts: a web process that checks the
signature, saves a job and answers at once; and a worker that runs the jobs.
A regular check of recent Shopify orders catches any webhook that was missed.

Security: only HTTPS open to the world; SSH by key only, no root login;
automatic updates; its own user account; provider account with two-factor login.
Keep the owner key off the server if possible. Today, approving on the server
means typing the passphrase there, so Phase 3 should add approving from your own
computer: only the signature needs to travel.

## Options

Prices were read from the vendors' own pages through search on 2026-12-24, not
at checkout. Check them before buying; tax is extra.

| Option | Monthly cost | For | Against |
|---|---|---|---|
| **DigitalOcean Droplet, 1 GB** | $6 (512 MB: $4); weekly backups +20% | Fixed price, US regions, real disk, simple | You keep the server updated |
| Fly.io, 512 MB + 1 GB volume | about $3.85 | Cheapest, HTTPS included, no server to maintain | Billed by use; one volume on one machine; more to learn |
| Hetzner, smallest (CX23) | from EUR 5.99 before VAT | Most power for the money | That plan's US availability wasn't confirmed; you keep it updated |
| Render Starter + 1 GB disk | about $7.25 | Least maintenance, HTTPS included | Dearest for its size |
| A computer at home with a tunnel | electricity | No bill | Stops with your power or internet; exposes home hardware |
| GitHub Actions | - | - | **Not suitable**: disk wiped, can't receive webhooks |

**Recommendation:** the $6 Droplet when Phase 3 starts, and nothing before.
Fixed price, and enough memory. Fly.io is the pick if you'd rather not look
after a server. With a $100 budget, remember the Shopify plan is a separate
monthly cost and likely the larger one.
