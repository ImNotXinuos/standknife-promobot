# StandKnife Promo Bot

Telegram bot for fetching the currently published StandKnife promo codes and notifying users.

## Behavior
- A user is registered after pressing `/start`.
- The bot replies with the current promo codes.
- It checks the public StandKnife promo page every 5 minutes (configurable).
- When a code changes, it sends the new current codes to all registered users.
- It stores user IDs and last-seen codes in a persistent JSON file.

## CAPTCHA / access checks
The bot does not solve, click through, or bypass CAPTCHA or other access controls. It loads the public page normally and reads the site's promo API response. If the site requires a challenge or changes its API, the check is logged and retried on the next cycle.

## Deploy on Render
Deploy as a Background Worker using the included `render.yaml`. Add `BOT_TOKEN` as a secret environment variable in Render. The worker uses a 1 GB persistent disk for subscriber data.

The Render Starter worker and persistent disk are paid resources; confirm the current price in Render before creating the service.
