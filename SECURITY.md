# Security Policy

## Supported versions

Only the latest ULTRON release receives security fixes.

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Instead,
contact the maintainer privately through GitHub (profile:
moulishwaranrohitk) with:

- a description of the issue and its impact,
- steps to reproduce,
- the ULTRON version and Windows version.

Please never include real API keys, `.env` contents, databases, or
other people's data in a report. Redact secrets from logs/screenshots.

## Security model summary

- Backend, brain engine, and HUD bind to `127.0.0.1` only.
- API keys live only in `backend/.env` on the user's PC, entered via
  masked helpers; they are never displayed in UI, logs, or chat.
- Operator actions are approval-gated (Ask mode by default); risky
  goals are blocked in Safe Lab.
- Third-party downloads (Opensky installer, llama.cpp engine, models)
  are checksum-verified where upstream provides checksums, and
  installs require explicit user confirmation.
- Wake listening is off by default and stores no audio.
