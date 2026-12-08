# Production release gates

Public daily automation remains **disabled** until each gate is completed and recorded. Current repository defaults are `PUBLISH_ENABLED=false` and `DRY_RUN=true`.

## Cloud foundation
- [ ] Create/select the user's Google Cloud project and configure a budget alert before provisioning.
- [ ] Provision Cloud Run API and isolated ephemeral render worker/Cloud Run Job.
- [ ] Provision Cloud Tasks queue and Cloud Scheduler job in Asia/Kolkata.
- [ ] Configure Cloud Run service identity and least-privilege OIDC identities for Scheduler and Tasks.
- [ ] Provision managed PostgreSQL and private Cloudflare R2 bucket; configure lifecycle deletion for temporary assets.
- [ ] Put all credentials in Secret Manager; no production secret in GitHub or environment files.
- [ ] Verify the service scales to zero/low idle usage and remains independent of the user's PC.

## Content generation
- [ ] Connect the Vertex AI content and TTS providers using service identity.
- [ ] Connect Replicate with a provider-side spend cap and verify the Wan 2.2 I2V Fast 480p request schema.
- [ ] Run a paid generation smoke test with a strict limit; verify the source reference and evaluate Aanya's identity consistency across multiple outputs.
- [ ] Confirm each provider's data retention and use-of-input terms are acceptable for Aanya's public reference assets.
- [ ] Verify TTS duration, phrase alignment and saved SRT.

## Audio, edit and QC
- [ ] Confirm the original procedural music track and its provenance receipt are persisted in private R2, or configure an external catalogue with explicit rights for Instagram and YouTube, including commercial use.
- [ ] Validate generated soundtrack listening quality and loudness against narration.
- [ ] Confirm the SRT captions are visibly burned into the final MP4.
- [ ] Confirm final render dimensions, portrait aspect ratio, frame/audio streams and expected duration.
- [ ] Confirm QC blocks missing captions, missing audio, invalid media or missing music licence evidence.
- [ ] Move final FFmpeg render out of the API request into the dedicated ephemeral worker before regular daily production.

## Publishing and reconciliation
- [ ] Configure a dedicated Instagram test/business account with Reels publishing access and required permissions.
- [ ] Configure YouTube OAuth and first publish unlisted/private for verification.
- [ ] Confirm Instagram AI-generated disclosure and YouTube synthetic-media declaration on actual test uploads.
- [ ] Test Instagram container readiness, one-time media_publish, permalink retrieval and retry behavior.
- [ ] Test YouTube upload, processing-state polling and permalink retrieval.
- [ ] Simulate ambiguous network failures after each irreversible call; confirm the system enters reconciliation rather than uploading twice.
- [ ] Verify a partial success (one platform complete, one processing/failing) does not duplicate the successful destination.
- [ ] Verify a single immutable QC-passed MP4 is sent to both destinations and the published IDs/URLs are saved.

## Cost, monitoring and activation
- [ ] Configure hard monthly spending limits with Replicate and other billable providers, plus cloud billing alerts.
- [ ] Confirm the total expected monthly cost remains within the ₹1,000 target before enabling a daily cadence.
- [ ] Configure failure notifications, retry caps and reconciliation alerts.
- [ ] Connect real trend research and analytics ingestion before describing ideas as trend-informed.
- [ ] Only after every gate passes, set `PUBLISH_ENABLED=true` and `DRY_RUN=false` in the cloud secret/config manager.
