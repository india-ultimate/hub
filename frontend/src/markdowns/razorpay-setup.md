This guide is for the person who looks after your association's Razorpay account. You will paste two keys into Hub, add a webhook in Razorpay, and pay ₹1 that Hub refunds by itself. You don't need to send anything to anyone.

## Before you start

You need:

- A Razorpay account that is activated (KYC done), in Live mode.
- Admin access to its Razorpay Dashboard.
- The invite email from India Ultimate. Its setup link works for 7 days. If it expires, ask the IU Tech Team for a new one.

Razorpay gives Live mode API keys only after it has verified a website for your account. You set this in Account & Settings → Website and app settings. It can take up to 3 working days. Enter either https://hub.indiaultimate.org (where your tournament payments happen) or your association's own website.

## Step 1: Paste your API keys

1. Open your Razorpay Dashboard and switch to Live mode.
2. Go to Account & Settings → API Keys (under Website and app settings) and click Generate Key.
3. If Razorpay asks for an OTP, enter it.
4. Download the keys. You get a Key ID (it starts with `rzp_live_`) and a Key Secret.
5. Paste both into Hub.

Razorpay shows the Key Secret only once, so download it before you close the page. Hub checks your keys with Razorpay straight away and tells you exactly what to fix. Never share your keys anywhere else.

Razorpay's own guide has a video of these steps: [API keys](https://razorpay.com/docs/payments/dashboard/account-settings/api-keys/).

## Step 2: Add the webhook

Hub shows you a webhook address and a secret it made for you. Razorpay uses them to tell Hub when a payment arrives.

1. In Razorpay (Live mode), go to Account & Settings → Webhooks, under Website and app settings.
2. Click + Add New Webhook.
3. Paste the Webhook URL from Hub.
4. Paste the Secret from Hub.
5. Put an email address that should hear if the webhook stops working in Alert Email.
6. In Active Events, tick only `payment.captured` and `order.paid`.
7. Click Create Webhook.

Hub shows the secret only once. If you lose it, click "Make a new secret" on Hub and paste the new one into the webhook.

Then go back to Hub and click I've added it.

Razorpay's own guide has a video and screenshots of these steps: [Set up webhooks](https://razorpay.com/docs/webhooks/setup-edit-payments/).

## Step 3: Make the ₹1 test payment

Pay ₹1 on Hub with your own UPI or card. Hub then:

1. Waits for Razorpay to tell it about the payment.
2. Refunds the ₹1 straight away. The ₹1 goes back to the card or UPI you paid with, usually within a few working days.
3. Switches your account on.

If something is wrong, Hub tells you what. If Hub says payments aren't captured automatically, turn on automatic capture in Razorpay's payment capture settings. If you can't find them, search "capture" in the Dashboard.

## Changing keys later

Go to your payment account page on Hub and click "Update keys" or "New webhook secret". Then repeat the ₹1 test. Your account keeps working on the old ones until the test passes.

## Questions

**Who can see our payments?**
The people you add on your payment account page.

**Which tournaments use this account?**
The IU Tech Team links tournaments to it. Ask them if a tournament is missing.

**Can I use test keys?**
No. Test keys don't work on Hub. Use Live mode keys.

**Can a tournament move to another account?**
Not after it has taken payments.
