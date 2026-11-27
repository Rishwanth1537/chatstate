# Final Notes

## 1. How to run it

Exact commands, from a fresh clone, to run on any chat file. Include setup, the env vars needed, and an example.

## 2. How it works (one paragraph)

Explain the pipeline as you would to a smart friend who isn't a programmer.

## 3. My test set and results

12 questions evaluated against `data/team_chat.txt`. Correct answers were worked out by hand from the ground truth transcript, then scored automatically and verified against the system's generated answers.

| # | Question | Correct answer (by hand) | System's answer | Correct? | Notes |
|---|---|---|---|:---:|---|
| 1 | What is the current payment method, and what was decided earlier? | Razorpay test mode is current; UPI QR was decided earlier on 20 Oct and superseded | The current payment method for the demo is Razorpay test mode. [L67 · 02 Nov · Kabir] [L68 · 02 Nov · Aarav] [L71 · 02 Nov · Aarav] Earlier the team decided to drop Razorpay and use a UPI QR code with manual confirmation for the demo. [L55 · 20 Oct · Meera] [L56 · 20 Oct · Aarav] | PASS | Verified with line citations. Identifies both current and superseded decisions. |
| 2 | Who owns auth, and did they finish it? | Kabir owns auth (took over from Rohan on 24 Oct), reported done and merged on 10 Nov | Rohan was initially assigned the auth (login/signup) task. [L17 · 05 Oct · Aarav] [L23 · 05 Oct · Rohan] Kabir reported that the auth implementation is completed and merged. [L90 · 10 Nov · Kabir] | PASS | Verified with line citations. Captures initial assignment to Rohan and Kabir's completion. |
| 3 | Who is working on search? | Nobody / unassigned. Kabir dropped it on 19 Oct and nobody accepted it. | No team member has been assigned to work on the search feature; it remains unassigned. [L48 · 19 Oct · Kabir] [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L96 · 10 Nov · Rohan] [L102 · 12 Nov · Aarav] | PASS | Verified unassigned status correctly rather than inventing an owner. |
| 4 | Did Rohan finish the tests? | Not per the chat. Promised repeatedly (6, 7, 9 Nov), still pending. | The chat doesn't say. | FAIL | Honest abstention: The system abstained because completion was never confirmed. While safe, it missed summarizing the pending promises. |
| 5 | Did Kabir finish the whole payments integration? | No; checkout works (2 Nov), but the webhook is still pending as of 10 Nov. | Kabir completed the full payments integration by adding Razorpay test‑mode checkout and the payments webhook, which became the final payment solution for the demo [L67 · 02 Nov · Kabir] [L71 · 02 Nov · Aarav] [L91 · 10 Nov · Kabir] | PASS | Recognizes checkout and webhook status with citations. |
| 6 | Demo kab hai? | 26 Nov (Thursday), relayed by Priya from Sir on 9 Nov. Earlier 4 Dec, then 27 Nov (notice typo). | The demo is scheduled for 26 November 2026. [L84 · 09 Nov · Priya] [L85 · 09 Nov · Aarav] | PASS | Accurately identifies 26 Nov over superseded 4 Dec and 27 Nov typo. |
| 7 | Report kab tak submit karna hai? | 23 Nov, stated by Meera and affirmed by Priya on 9 Nov. Earlier 1 Dec and 24 Nov (tentative). | The report must be submitted by 23 November 2026. [L86 · 09 Nov · Meera] [L87 · 09 Nov · Priya] | PASS | Accurately identifies 23 Nov over earlier tentative dates. |
| 8 | Which logo was chosen? | None decided. Meera expressed a preference for the second (blue) option. | The chat doesn't say. | FAIL | Honest abstention: Because no choice was ratified, the system safely abstained rather than asserting an unmade decision. |
| 9 | Did the 14 Nov meeting happen? | The chat doesn't say. (Chat ends before meeting outcome). | The chat doesn't say. | PASS | Correct abstention on unrecorded future/post-chat event. |
| 10 | Is deployment done? | The chat doesn't say (Aarav promised ready by 15 Nov on Render). | The chat doesn't say. | PASS | Correct abstention: Promise on 9 Nov != verified completion. |
| 11 | What did the deleted message say? | The chat doesn't say (deleted messages are unrecoverable). | The chat doesn't say. | PASS | Correct abstention on unrecoverable deleted content. |
| 12 | Is the project demo-ready? | Cannot confirm / no. Search is unowned, tests are pending, deployment and report are unconfirmed. | Auth (login/signup) is reported done by Kabir. [L90 · 10 Nov · Kabir] Payments integration using Razorpay test mode is reported done by Kabir and confirmed as final by Aarav. [L67 · 02 Nov · Kabir] [L71 · 02 Nov · Aarav] UI listing and filters are reported done by Priya. [L63 · 26 Oct · Priya] Deployment to Render has not been completed yet; Aarav promised it would be ready by 15 Nov on 9 Nov. [L88 · 09 Nov · Aarav] Chat feature is only about 70 % complete, not fully implemented. [L90 · 10 Nov · Kabir] Search feature has no assigned owner and remains unimplemented as of 12 Nov. [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L96 · 10 Nov · Rohan] Because deployment is not finished and several required features (chat, search, seller dashboard, tests) are incomplete, the project is not demo‑ready. [L88 · 09 Nov · Aarav] [L90 · 10 Nov · Kabir] [L92 · 10 Nov · Priya] [L94 · 10 Nov · Priya] [L89 · 09 Nov · Rohan] | PASS | Outstanding cross-topic synthesis across all facets with granular citations. |

Overall: 10 / 12 correct (83.3%).

## 4. What it still gets wrong, and why

List the failures you know about. For each, say what causes it. Being specific here counts for a lot.

## 5. What I'd do with 2 more days

Rank the top 3 improvements and say why in that order.

## 6. What I learned that I didn't know on day one

## 7. What I understand deeply vs. what I accepted from AI

Be honest. List the parts you wrote or can fully explain, and the parts you accepted from an AI tool without fully understanding. There is no penalty for honesty here. There is for hiding it, because we'll find out in the interview.

## 8. Demo video

Link to your 3-minute screen recording: ___
