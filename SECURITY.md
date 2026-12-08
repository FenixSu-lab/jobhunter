# Security

## Never commit secrets

This repository reads credentials from environment variables / `.env` only:

- `DEEPSEEK_API_KEY` — model API key.
- `DATABASE_PASSWORD` — MySQL password.
- `TENCENT_ASR_SECRET_ID` / `TENCENT_ASR_SECRET_KEY` — Tencent Cloud ASR credentials.
- `INTERVIEW_ASR_TOKEN` — legacy local ASR only; not used by the live path.

`.env`, browser profiles (`_userdata/`, `_profile_*/`), runtime data (`data/`),
generated output (`output/`), private resume profiles (`config/resumes/local/`),
resume files (`resume_files/`) and `legacy/` are ignored by `.gitignore`.

Before committing, verify:

```powershell
git status --short
git ls-files .env
git grep -n -E "sk-[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}"
```

`git ls-files .env` must print nothing. `git grep` must only match test
placeholders (for example `sk-test-secret`). Do not paste real GitHub tokens,
cloud keys or cookies into this file.

## If a key leaks

1. Revoke/rotate the key in the provider console immediately.
2. Remove it from the working tree and from Git history
   (`git filter-repo` or the GitHub secret-scanning flow).
3. Update `.env` locally; do not commit the new value.

## Reporting

Please open a GitHub issue for security problems in the code. Do not paste real
API keys, cookies, session tokens, resume PDFs or database credentials into an
issue.
