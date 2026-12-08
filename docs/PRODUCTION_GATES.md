# Production release gates

Publishing remains disabled until all gates pass.

- [ ] Video API submits and polls async jobs or accepts callbacks.
- [ ] Approved Aanya reference input is used and consistency is tested across multiple scenes.
- [ ] Output files are stored privately; signed URLs expire.
- [ ] TTS narration completes and fits the edit.
- [ ] Captions are burned into video pixels, not uploaded as sidecar-only subtitles.
- [ ] QC validates portrait ratio, duration, video/audio streams and successful subtitle-render metadata.
- [ ] Music licence explicitly allows use on both Instagram and YouTube.
- [ ] Unique idempotency key and separate platform publication IDs are recorded.
- [ ] AI/synthetic-content disclosure flags are set where applicable.
- [ ] Platform status is polled to final state and URLs are persisted.
- [ ] Retries reconcile prior uploads and cannot publish duplicates.
- [ ] Provider-side hard spending limits are configured.
- [ ] Production publishing enabled only after all tests pass.
