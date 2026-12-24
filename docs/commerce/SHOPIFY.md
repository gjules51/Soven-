# SOVEN Commerce: Shopify readiness

**Not connected, and no Shopify code exists yet.** Today there are only three
empty settings, checks on them, and a status line that says NOT CONNECTED.
This is the plan for Phase 3, from Shopify's developer site as read through
search on 2026-12-24. Re-check it when Phase 3 starts.

## Signing in

New static-token "custom apps" made in the store admin ended on 1 January 2026.
The current way for your own store:

1. Create an app in Shopify's **Dev Dashboard**, in the same Shopify
   organization as the store, choose its permissions and install it.
2. SOVEN sends the app's client id and secret to
   `https://<store>.myshopify.com/admin/oauth/access_token` with
   `grant_type=client_credentials`.
3. Shopify returns an access token that lasts 24 hours. SOVEN reads the actual
   lifetime from `expires_in`, keeps the token in memory only, and asks for
   another before it runs out.

No browser redirect or refresh token is needed. If the app and store are in
different organizations, this way in doesn't work.

## Credentials, when the time comes

| Setting | Secret? |
|---|---|
| `SHOPIFY_STORE_DOMAIN` (`something.myshopify.com`) | No |
| `SHOPIFY_CLIENT_ID` | Treat as private |
| `SHOPIFY_CLIENT_SECRET` | **Yes**: also signs webhooks, so there's no separate webhook secret |

Use one app for a development store and another for the real one. Put values in
`.env` on the machine that runs SOVEN, never in chat, code or GitHub issues.

## Permissions to ask for

Only what each phase uses: products, inventory and orders to begin with
(`write_products`, `write_inventory`, `read_orders`), and fulfillment
permissions in Phase 4. Nothing for customers, discounts, themes or payouts
until something needs it. Exact names need confirming in Phase 3.

## Customer names and addresses

Shopify treats these as protected. Apps created from 10 December 2026 must ask
for them in the Dev Dashboard (Settings > Access requests), which is granted at
once for custom apps. SOVEN will ask only for what shipping needs, fetch it when
needed and not store it.

**Open question:** whether a custom app can read names and addresses on the
Basic plan. Shopify limits this by plan for apps made in the store admin; no
official answer was found for Dev Dashboard apps. Confirm with Shopify support
before paying for a plan, because automated supplier orders need the address.

## Webhooks

- Check `X-Shopify-Hmac-SHA256` (HMAC-SHA256 of the raw body with the client
  secret, base64) with a constant-time comparison before reading anything.
- Answer within 5 seconds: save a job, then reply.
- Shopify retries a failed delivery up to 8 times over 4 hours with the same
  `X-Shopify-Webhook-Id`. That id will be the job's key, so repeats add nothing.
  Orders are also unique by Shopify's order id.
- Deliveries can still be missed, so a regular job will compare recent orders.

## API

Use the **GraphQL Admin API**; REST is legacy. The latest stable version was
2026-10. Each is supported for at least 12 months, so the version will be one
fixed setting, reviewed twice a year.

## Before Phase 3

- [ ] Hosting chosen ([HOSTING.md](HOSTING.md))
- [ ] Owner key and encrypted backups set up, and one restore done
- [ ] The Basic plan question answered
- [ ] A free development store and its own app, for `COMMERCE_MODE=sandbox`
- [ ] Two-factor login on the Shopify account
