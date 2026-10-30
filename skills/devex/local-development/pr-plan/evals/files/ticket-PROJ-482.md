# PROJ-482: Rate-limit inbound webhooks per sender

**Type:** Story | **Priority:** High | **Repo:** hookrelay

## Problem
Last Tuesday one partner (sender `globex`) replayed 40k webhooks in 6 minutes after an outage on their
side. hookrelay forwarded every one, the downstream ingest API fell over, and every other sender's hooks
failed with 502 for 25 minutes.

## Ask
- Limit how many hooks each sender can push per minute. Over the limit, the sender gets an error and
  can retry later; other senders are unaffected.
- The limit must be configurable without a code change. Ops suggested 600/minute as a starting point.
- We run 3 replicas of hookrelay behind the load balancer today. There is a Redis cluster available
  in the same environment, but hookrelay does not use it yet.
- Partners read our webhook docs; whatever response they get when limited should be documented.

## Acceptance
- A sender over its limit gets rejected; a sender under it is forwarded as today.
- Tests cover the limit and the reset.
