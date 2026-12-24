# Launch checklist

Everything below is already built. Each item switches on when you add its Railway variable
(Railway → tutor → Variables). The admin console (`/admin` → Setup) shows what's on.

## 1. Emails: password reset + email confirmation (Resend)
1. Sign up at https://resend.com (free: 3,000 emails/month) and verify your domain (or use their test sender).
2. Add `RESEND_API_KEY=re_...` and `EMAIL_FROM=EduAgent <hello@yourdomain.com>`.
3. From then on, new students must confirm their email before their free AI lessons unlock (this stops people
   farming free lessons with fake accounts).

Until then: "Forgot password?" still works, but the link is printed in the Railway log, and you can copy a
reset link for any student from the admin console (🔑 reset link).

## 2. Real payments (Lemon Squeezy, merchant of record: handles worldwide sales tax/VAT)
1. Create a store at https://lemonsqueezy.com. Make one product per plan (Plus, Pro, Premium), each with a
   monthly variant (and a yearly one, if you want yearly online).
2. Add `LEMONSQUEEZY_API_KEY`, `LEMONSQUEEZY_STORE_ID`, and the variant IDs:
   `LS_VARIANT_PLUS`, `LS_VARIANT_PRO`, `LS_VARIANT_PREMIUM` (+ `_YEARLY` versions).
3. Settings → Webhooks → add `https://<your-site>/api/payments/webhook`, choose a signing secret, tick the
   `subscription_*` events, and add `LEMONSQUEEZY_WEBHOOK_SECRET` with the same secret.
4. Test in Lemon Squeezy's test mode first.

Until then: Subscribe sends a request you activate in `/admin` (with `PAYMENT_INSTRUCTIONS` shown to students).

## 3. Your own domain
Buy a domain (e.g. Namecheap, Cloudflare), then Railway → tutor → Settings → Networking → Custom domain, add the
DNS record it shows. Then set `PUBLIC_URL=https://yourdomain.com` so email links use it.

## 4. Error alerts and analytics (optional)
- `SENTRY_DSN` from https://sentry.io (free tier) → server errors are emailed to you.
- `PLAUSIBLE_DOMAIN=yourdomain.com` after adding the site at https://plausible.io → privacy-friendly visit stats.
- Browser errors are always written to the Railway log as `[client-error]`.
- Uptime: `/api/health` returns `{"ok": true}` when the app and database are up.

## 5. Legal pages
`/#/terms`, `/#/privacy`, `/#/refunds` are written to match how EduAgent works. Set `COMPANY_NAME`,
`SUPPORT_EMAIL` and `REFUND_DAYS` (default 7). Read them once, and have them checked by a lawyer before you
grow, especially if you sell to schools or in the EU.

## 6. Opening sign-ups
Referral links (`/?ref=code`) already let invited friends join without the invite code. When emails are on,
set `OPEN_SIGNUPS=true` to let anyone join. The `DAILY_BUDGET_USD` cap protects you either way.

## 7. Security (on by default)
Everything below is already switched on; only the CAPTCHA needs keys.
- **Bot check on sign-up, log-in and forgot-password (Cloudflare Turnstile, free).** At https://dash.cloudflare.com →
  Turnstile → Add site (your Railway domain), then set `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`. Until both are set
  the forms work without it.
- **Row-level security** in Postgres: during a student's request the database itself only returns that student's rows.
  The deploy log line `EduAgent ready · … row security=on` confirms it. `DB_ROW_SECURITY=off` turns it off in an emergency.
- **HTTPS only** (plain http is redirected, HSTS), **same-site check** on every change (blocks CSRF), **rate limit**
  of `API_RATE_LIMIT` requests per minute per address (default 240), **upload checks** by file content, strict
  **security headers**, **admin activity log** in the admin console, signed payment webhooks.
- **GitHub → Settings → Code security → turn on "Dependabot alerts" and "Dependabot security updates"** (one click each)
  so you're told about vulnerable packages; weekly update pull requests come from `.github/dependabot.yml`.
- Tests: `python -m pytest tests` (add `DATABASE_URL=postgresql://…` to also test row-level security).

## Settings reference
| Variable | Default | What it does |
|---|---|---|
| `FREE_AI_TRIAL` | 3 | AI lessons with Mia every Free account gets once |
| `REFERRAL_BONUS` | 3 | Extra AI lessons for both people when a friend joins |
| `PRICE_*_YEARLY` | 10× monthly | Yearly prices shown (2 months free) |
| `PLAN_PLUS_USD` etc. | 1.25 / 3 / 7 | Monthly AI allowance per paid plan (USD of Claude cost) |
| `DAILY_BUDGET_USD` | 10 | Safety cap on everyone's AI spend per day |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY` | off | Cloudflare bot check on sign-up, log-in, forgot-password |
| `API_RATE_LIMIT` | 240 | Max API requests per minute from one address |
| `DB_ROW_SECURITY` | on | `off` disables Postgres row-level security (emergency only) |

## Not code (your call)
- Pick one niche to launch with (one exam or subject), and write the landing page for it.
- Record a 30–60 s screen video of a blackboard lesson with voice for LinkedIn and the landing page.
