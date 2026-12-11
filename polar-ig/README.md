# Polar Lounge Instagram

English account for people who live in Hong Kong and people who are visiting. Causeway Bay, 16/F The L Square, open daily 2pm–2am.

Meta does not let software create an Instagram account. A banned account also cannot be replaced by a bot. Create the new account in the Instagram app, on a phone, with a phone number the lounge controls. Do not buy an aged account, and do not use a signup bot. That is how a new account gets banned again.

Suggested username: `@polarlounge.cwb`
Profile name: Polar Lounge
Category: Bar
Link in bio: https://wa.me/85263880878

Bio (fits the 150-character limit):

```
Causeway Bay shisha lounge
16/F L Square, 459 Lockhart Rd
Daily 2pm-2am
Meditation 2-5 · Happy Hour 5-8
MTR Exit C · WhatsApp 6388 0878
```

## What is already automatic

The calendar writes the copy.

- Feed posts: Tuesday, Thursday, and Saturday at 7:00pm Hong Kong time.
- Stories: every day at 2:05pm and 8:05pm.
- DM first reply: hours, address, menu prices, and WhatsApp bookings.
- Complaints and anything that is not a simple fact are left for staff. They are not answered with a script.

Preview the next 14 days:

```bash
cd polar-ig
python3 -m polar_ig plan
```

Try a DM:

```bash
python3 -m polar_ig reply "where are you?"
```

## What to do in the first two weeks

Post the captions from `python3 -m polar_ig plan` by hand, from the phone. A brand-new account that starts auto-posting and auto-replying on day one looks like a bot, and Meta can remove it again.

After the account has real posts:

1. Switch it to a professional account and link a Facebook Page named Polar Lounge.
2. In Meta for Developers, create an app and request `instagram_content_publish` and `instagram_manage_messages`.
3. Put a public HTTPS image for each card at `POLAR_PUBLIC_BASE_URL/ig/<piece-id>.jpg`. The Graph API will not accept a file from this computer.
4. Set `IG_USER_ID`, `IG_ACCESS_TOKEN`, `POLAR_PUBLIC_BASE_URL`, and `POLAR_IG_DRY_RUN=0`.
5. `python3 -m polar_ig run-due` publishes only a piece scheduled in the last 45 minutes. A rerun the next day does not post yesterday again.

Story cards can be rendered with Pillow (`polar_ig.cards.render_card`) once you want files to upload.

## DM webhook

`reply_to()` is the decision. Connect it to the Instagram messaging webhook after Meta approves the app. Send the reply only when `action` is `reply`. When `action` is `escalate`, show it to staff and do not answer automatically.
