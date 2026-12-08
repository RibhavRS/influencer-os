# Production release gates

**Public daily scheduling and publishing remain disabled until every live gate below passes.** Checked code gates are covered by mocked CI; they do not imply the real cloud resources or external accounts are deployed.

## Implemented in code / covered by mocked CI

- [x] Idempotent Asia/Kolkata daily job creation and configured monthly video-generation reserve.
- [x] Structured idea/script generation adapters, with an explicit indicator that no live trend feed was queried.
- [x] Reference-image Replicate Wan 2.2 I2V Fast adapter pinned to 480p and a single five-second generated scene.
- [x] Async prediction status polling, durable job receipts, duplicate-submit protection and bounded Cloud Tasks retries.
- [x] Generated clip, TTS WAV, timed SRT, music/provenance and final MP4 stored through private R2 storage adapters.
- [x] Zephyr voiceover generation and phrase-level timed captions.
- [x] FFmpeg master composition with captions burned into video pixels (not sidecar-only subtitles).
- [x] FFprobe checks video portrait dimensions, duration, audio and render receipt/hash confirming subtitle burn-in.
- [x] Original procedural instrumental generator with no third-party samples or recordings, plus stored provenance and usage grant.
- [x] Music licence validation for Instagram + YouTube distribution and commercial use when a catalogue track is supplied.
- [x] QC-gated Instagram Reels and YouTube Shorts publisher adapters.
- [x] Instagram AI-generated-content label and YouTube synthetic-media declaration in publisher calls.
- [x] Per-platform publish intents/receipts, YouTube processing polling, Instagram container/permalink polling, idempotent Cloud Tasks and no-blind-retry reconciliation.
- [x] Mocked tests cover successful two-platform publication, ambiguous upload outcomes, separate destination polling and duplicate prevention.
- [x] Latest verified GitHub Actions run #309: **81 tests passed**, with Terraform formatting, provider initialization and infrastructure validation also passing.

## Required live checks before enabling daily public publishing

- [ ] Provision Cloud Run, Cloud Tasks, Cloud Scheduler, managed PostgreSQL, private R2 bucket and Secret Manager resources.
- [ ] Configure least-privilege runtime, scheduler and task callback service accounts, IAM bindings and OIDC audiences.
- [ ] Upload Aanya's approved master portrait to private R2 and test identity consistency across several real generated scenes.
- [ ] Configure Replicate, Vertex AI, R2, Meta and YouTube credentials in cloud Secret Manager; do not commit credentials to GitHub or send them in chat.
- [ ] Configure provider-side hard spend limits and Google Cloud billing alerts; verify the INR monthly reservation stops generation when the ceiling is reached.
- [ ] Run a full cloud-only cycle from Cloud Scheduler through generation, private storage, Zephyr TTS, burned captions, original music, render/QC and both publishing destinations.
- [ ] Test the actual Instagram AI label and YouTube synthetic-media disclosure on real test uploads; verify URLs and final processing states.
- [ ] Exercise interrupted uploads and uncertain API responses against real test accounts; confirm no duplicate publishing and correct manual reconciliation behavior.
- [ ] Move CPU-intensive FFmpeg rendering to a separately scaled Cloud Run worker/job before increasing daily volume.
- [ ] Add live trend-source integration and analytics ingestion before describing content selection as trend-aware.

## Release switches

- Keep `PUBLISH_ENABLED=false` and `DRY_RUN=true` during provisioning and end-to-end testing.
- Enable the Cloud Scheduler job only after OIDC, spend caps, provider credentials and reference media are verified.
- Enable public auto-publishing only after every live check above passes and both platform destinations are confirmed.
