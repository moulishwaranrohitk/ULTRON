# Contributing to ULTRON

Thanks for helping make ULTRON better.

## Ground rules

- **Never commit secrets or personal data**: no API keys, `.env` files,
  databases (`*.db`), `brain_data/`, logs, screenshots with private
  content, or personal paths. Keys belong only in `backend/.env` on
  your own PC.
- **Safety first**: changes that touch the Operator, Safe Lab verdicts,
  approvals, downloads/installs, or phone calls must keep the
  ask-first model. No silent installs, no silent calls, no bypassing
  approvals.
- **Honesty in UI**: status shown to users must come from real state.
  No fake statistics, fake buttons, or demo behaviour presented as
  working.
- **Attribution**: Opensky, agentring, NVIDIA NOCA, OpenUltron,
  llama.cpp, and Qwen are separate projects. Do not vendor or rebrand
  their code; integrate through their public interfaces and credit
  them in the README.

## Development setup

Backend (Python 3.11+):

```bash
cd backend
python -m venv .venv
pip install -r requirements.txt
python -m pytest tests -q
```

Frontend (Node.js 20+):

```bash
cd frontend
npm ci
npm run build
```

Pet and setup-helper tests:

```bash
python -m pytest pet scripts -q
```

## Pull requests

1. Fork, branch from `main`, keep the change focused.
2. Add or update tests for behaviour changes (mock GUI/vision/network;
   tests must not move a real mouse or call real provider APIs).
3. Run backend tests and the frontend build before opening the PR.
4. Describe what changed, how you tested it, and anything that still
   needs verification on a real Windows PC.
5. Update `CHANGELOG.md` for user-visible changes.

## Reporting bugs

Use the bug report template. Include your Windows version, ULTRON
version, exact steps, and the error text or a screenshot — with keys
and personal data removed.
