# Publication checklist

Anton stays private until every box is ticked and the owner says yes. Publish the archive from `scripts/release.py` in a new repository, not this one: the history, old branches and pull requests here were never meant to be public.

## Decide

- [ ] The owner has read the file list in `anton-<version>.manifest.json` and agrees to publish each file.
- [ ] The owner agrees to publish the Son of Anton preset. It lists open questions about a program that may be deployed.
- [ ] The owner has the rights to `frontend/public/son-of-anton.jpg`.

## Check, at the exact commit

- [ ] GitHub CI ran and every job passed. A job that never started is not a pass.
- [ ] `make check` passes on a clean checkout, with `ANTON_TEST_LEAN` set so the example proofs are really checked.
- [ ] `python3 scripts/release.py` finishes. It refuses changed files, keys, private paths, personal email addresses and ids.

## Try, on a separate test server

Use its own Dynamic sandbox, its own prover key and made-up projects. None of these may be used in production.

- [ ] Sign in by email and by wallet. A second person cannot see the first person's project.
- [ ] `scripts/smoke.py` ends with `SMOKE OK` and all 11 rules proved by the hosted prover.
- [ ] The Dynamic id in production is a live one that nobody uses for tests, and the site's address is one of its allowed origins. Production's prover, model and service keys are different from the test ones.

## Publish

- [ ] New private repository, first commit made from the archive. Check it again, then change the visibility.
- [ ] Turn on private vulnerability reporting, secret scanning and push protection.
- [ ] Tag the commit and attach the archive and manifest. Say that it is an unaudited preview.

This covers source code only. The built web app and the Docker image contain other people's packages, some under LGPL or their own terms. Review those before you hand out either one.
