# Security

Anton is a preview. It has not been audited.

## Report a problem

Report it privately: on GitHub, open the **Security** tab and choose **Report a vulnerability**. Please don't open a public issue, and don't include real keys or other people's files. Say which commit you used, what you did and what happened.

Only the newest release gets fixes.

## What counts

- Seeing or changing another person's projects or runs, or signing in as someone else.
- A rule shown as **PROVED** that the Lean kernel did not accept, or whose statement is not the one that was approved.
- A key, a sign-in token or an uploaded file that ends up in a log, a report or another service.
- A way past the secret scan, the approval or the limits.

A rule that is wrong, or a Lean model that does not match the program, is not a security problem in Anton. A person has to judge both.

## What leaves the server

- Starting a run sends the project's Lean files to the prover. You approve them first.
- Asking for a draft sends the source and the rules to the model provider that the server is set up with.
- Projects and runs stay until their owner deletes them. Uploaded programs are never run.
