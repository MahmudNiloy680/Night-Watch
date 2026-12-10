# Development workflow

## 1. GitHub repository

Recommended repository:

- Owner: `MahmudNiloy680`
- Name: `night-watch`
- Visibility: Private
- Default branch: `main`

Create it without auto-generating a README, license, or `.gitignore` if you are importing this starter pack.

## 2. Preserve the official problem set

Keep these files in the repository root under `problem_set/`:

- `Night_Watch_Night_0.json`
- `Night_Watch_Problem_Statement.pdf`
- `Night_Watch_Rule_Language.pdf`

Do not rename or edit the originals. Add derived notes under `docs/`.

## 3. Initial local setup

After extracting the starter pack into the existing challenge directory, inspect before moving files:

```bash
pwd
find . -maxdepth 2 -type f -printf '%p\\n' | sort
```

Copy the starter-pack contents into the challenge root. If prompted about an existing `problem_set/`, keep the existing directory and its original files.

Then:

```bash
git init
git branch -M main
git status --short
```

Review the status. Confirm the official PDFs and JSON are present and unchanged before the first commit.

## 4. Create the private GitHub repository

With GitHub CLI already authenticated:

```bash
gh repo create MahmudNiloy680/night-watch --private --source=. --remote=origin
```

If the repository already exists, do not run the create command again. Instead inspect:

```bash
gh repo view MahmudNiloy680/night-watch
git remote -v
```

Initial commit and push:

```bash
git add AGENTS.md README.md .gitignore pyproject.toml docs src tests
git commit -m "chore: bootstrap Night Watch project"
git push -u origin main
```

Add `problem_set/` to the first commit only after checking that the team is permitted to store/share the official files in the private repository.

## 5. Branch and pull-request policy

```bash
git switch -c feature/api-bootstrap
# make a focused change
pytest
git add <specific-files>
git commit -m "feat: add health endpoint"
git push -u origin feature/api-bootstrap
```

Open a PR, request review, and merge only after tests pass.

Suggested branch names:

- `feature/api-bootstrap`
- `feature/event-models`
- `feature/session-state`
- `feature/sequence-gate`
- `feature/rule-evaluator`
- `feature/feature-engine`
- `feature/rule-compiler`
- `feature/bank-mechanics`
- `test/night0-regression`
- `fix/<short-description>`

## 6. AI-assisted collaboration

- Keep `AGENTS.md` as the shared project instruction source.
- Give one agent ownership of a file/module at a time.
- Ask agents to inspect relevant docs and tests before editing.
- Require tests and a concise change summary with every implementation task.
- Do not let two agents independently modify the same core engine files.
- Review generated code; AI output is not authoritative over the official documents.

## 7. Secrets and access

- Never commit API keys, `.env`, GitHub tokens, or deployment credentials.
- Give active contributors the minimum GitHub permission they need.
- Keep the repository private unless the organizers explicitly permit public release.
