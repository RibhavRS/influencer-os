# Original procedural music policy

InfluencerOS includes a small instrumental synthesizer in `app/music.py`. It creates audio samples directly from oscillator calculations. It does not load, quote, remix or use third-party recordings, loops, soundfonts or audio files.

For generated music assets whose stored provenance record identifies `procedural-ambient-v1` and confirms:
- `third_party_recordings=false`
- `third_party_samples=false`
- `third_party_melody_or_soundfont=false`

the InfluencerOS project designates those generated audio files for use on Aanya's Instagram and YouTube content, including monetized content, without attribution. Each generated track is accompanied by a SHA-256 fingerprint and a provenance JSON document in private object storage.

This policy applies only to audio produced by this repository's procedural synthesizer. It does not grant rights to user uploads, third-party tracks, external music files, or audio created by other services. Such assets require their own documented licence evidence and explicit permission for both Instagram and YouTube, including commercial use where relevant.

Before activating public publishing, the account owner remains responsible for reviewing the generated soundtrack and confirming that the account's intended use matches this policy.
