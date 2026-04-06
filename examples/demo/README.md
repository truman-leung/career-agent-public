# Demo-Safe Walkthrough

This folder contains a synthetic strategist input fixture for the public repo.
It is aligned to the shipped `Profiles/example/` bundle for Jordan Park.

It is meant for onboarding and testing only:

- no personal candidate data
- no live scraped JDs
- no generated runtime outputs checked into git

## 1. Prepare a curator context bundle

This exercises profile resolution and packet generation without touching live job
state:

```bash
./career-agent prepare-curator-run --date 2026-04-03 --mode scheduled --sources linkedin --timeframe week --profile example
```

## 2. Seed the strategist input fixture

Copy the synthetic filtered batch into the runtime contracts directory:

```bash
mkdir -p data/contracts/example
cp examples/demo/example_filtered_batch_v2.json data/contracts/example/2026-04-03_filtered_batch_v2.json
```

## 3. Export a manual strategist bundle

```bash
./career-agent strategize --date 2026-04-03 --mode export --profile example --model gpt-5.4
```

This generates a queue plus per-job prompt bundles under:

```text
data/staging/example/2026-04-03_strategist/
```

## 4. Validate the structured-output path

Review the queue and prompt artifacts, then use your local or hosted model to
produce one `strategist_record_evaluation_v2` JSON payload per job. The
exported repo includes tests that exercise this path without requiring live job
data.

## Notes

- Keep `data/` and `logs/` out of git.
- Treat this fixture as synthetic sample input only.
- Replace the shipped profiles before running a real job-search workflow.
