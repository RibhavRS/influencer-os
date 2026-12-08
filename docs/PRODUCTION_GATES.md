# Production release gates

Production scheduler and publishing remain disabled until all critical gates pass.

## Cloud foundation
- [ ] Cloud Run API is deployed with `APP_ENV=production`, managed PostgreSQL and a unique 32+ character API bearer token.
- [ ] Runtime service account has least-privilege Vertex AI / Cloud Tasks permissions; no service-account JSON key is mounted.
- [ ] Cloud Tasks callback identity uses OIDC and is authorized only for the Cloud Run service.
- [ ] Cloud Scheduler job uses OIDC, runs in `Asia/Kolkata`, and reaches the daily endpoint.
- [ ] Private R2 bucket is configured; Aanya's approved reference portrait is stored privately and accessible to the video provider via a time-limited signed URL.
- [ ] Provider-side Replicate and GCP spending alerts / caps are configured.

## Generation and rendering
- [ ] Replicate image-to-video request uses the approved Aanya reference image, Wan 2.2 I2V Fast at 480p and the five-second scene cap.
- [ ] Identity consistency is inspected on multiple generated scenes before daily automation is enabled.
- [ ] Prediction polling is asynchronous and bounded; ambiguous timeouts reconcile the existing prediction rather than creating a second paid generation.
- [ ] Generated scene is copied to private R2 before its provider URL expires.
- [ ] Vertex Gemini TTS produces the configured Zephyr voiceover from exact script phrases.
- [ ] Phrase-level SRT cue timing is derived from each actual audio segment's WAV duration.
- [ ] Voiceover WAV and SRT are stored privately with deterministic object keys and safe storage retry.
- [ ] Original music or external catalogue track has a saved provenance/licence record, and it covers both Instagram and YouTube.
- [ ] FFmpeg produces a 9:16 master with captions burned into pixels and music/voiceover mixed to the intended timeline.
- [ ] Render receipt proves subtitle-filter application and at least one caption cue; its SHA-256 matches the exact final MP4.
- [ ] FFprobe QC verifies portrait dimensions, allowed duration, video stream, audio stream and valid matching render receipt.

## Publishing
- [ ] Instagram professional account and Meta Page/app permissions are configured; a controlled test Reel succeeds.
- [ ] YouTube OAuth upload scope and refresh token are configured; a controlled test Short succeeds.
- [ ] Instagram publishing uses the AI-generated content label; YouTube upload declares realistic synthetic media when applicable.
- [ ] Both platform captions/metadata are generated from the same approved structured script.
- [ ] Cloud Tasks publishing dispatch occurs only from a QC-passed final master.
- [ ] YouTube processing status and Instagram container/permalink state are polled to a terminal result.
- [ ] Each platform receives its own durable upload intent, post/video ID, status and URL.
- [ ] Duplicate task delivery cannot repeat an already completed or ambiguous irreversible upload.
- [ ] Partial destination failure retains the successful receipt and reconciles the other destination safely.
- [ ] One controlled publish is inspected manually before enabling unattended public publishing.

## Product completeness and operations
- [ ] Live trend research is integrated, tested and truthfully reflected in idea-source metadata (not currently implemented).
- [ ] Analytics ingestion and performance feedback loop are implemented (not currently implemented).
- [ ] A separate ephemeral render worker is deployed if load or API request timing requires it; current FFmpeg render runs in the Cloud Run service task handler.
- [ ] Failure alerts, queue age monitoring, job reconciliation and retention/lifecycle cleanup are configured.
- [ ] Provider and platform terms, AI disclosures and media/music rights are reviewed for the intended account use.

## Release switch

Only after all critical cloud, generation, render, publishing and spending controls pass:

- Set `PUBLISH_ENABLED=true`.
- Set `DRY_RUN=false`.
- Keep the Cloud Scheduler schedule disabled until the first controlled end-to-end run has been reviewed.
