# Default Candidate

Neutral starter profile. This is a scaffold, not a validated candidate profile.

Use this folder when creating a new real profile.

- `profile.json` controls the slug, display name, and whether the profile is a template.
- `career_logic.md` holds search rules, target roles, compensation rules, and machine-readable L0 filters.
- `master_career_database.md` is the narrative evidence library the strategist draws from.
- `strategist_config.json` extends selector behavior with known gaps, aliases, and evidence priorities.

Recommended order:

1. Replace `profile.json` identity fields.
2. Rewrite `career_logic.md` with real role targets, locations, and compensation rules.
3. Rewrite `master_career_database.md` with only provable evidence.
4. Update `strategist_config.json` after the narrative and evidence are stable.

Never commit:

- private resumes or master databases for a real candidate unless the repo is intentionally private
- salary expectations you do not want public
- machine-local paths, tokens, browser sessions, or runtime outputs under `data/` and `logs/`
