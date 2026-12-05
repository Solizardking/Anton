# Deploy Aristotle to AWS (account `468325016687`, profile `clawd`, region `us-east-1`)

> **Fly.io alternative:** see [DEPLOY-FLY.md](DEPLOY-FLY.md) (single app, backend + UI + Ergo; no AWS needed).


Do this on the operator Mac, not in CI. The box used to author this stack has no AWS credentials and must not be used to deploy.

Deployed config stays in **mock** mode by default. Live submit still needs the FastAPI prepare/confirm token, the credit cap, cancel-at-cap, and an explicit go from the owner.

There are two stacks:

1. **SAM** (`infra/sam/template.yaml`) — FastAPI on Lambda behind HTTP API, plus an on-demand DynamoDB table for run records.
2. **CDK** (`infra/cdk`) — private S3 + CloudFront (OAC) for the Vite UI, an Ergo Fargate task (256 CPU / 512 MB, desired count 1, no ALB), and Secrets Manager *placeholders* for `ARISTOTLE_API_KEY` and `ANTHROPIC_API_KEY` (names only; no values in source).

Ergo reaches FastAPI via `ARISTOTLE_BACKEND_URL` (the SAM `ApiUrl` output).

Auth is **Dynamic** (sandbox environment id `70790161-7909-43dc-9d2b-47c67956d943`, public). The UI sends the Dynamic access token as `Authorization: Bearer`. FastAPI verifies it with RS256 against the environment JWKS (`https://app.dynamicauth.com/api/v0/sdk/<env>/.well-known/jwks`), checking `iss` / `aud` / `exp` and `scope` including `user:basic`. `/api/health` is public; everything else under `/api` returns 401 without a valid token. Ergo authenticates with `ARISTOTLE_SERVICE_SECRET` (Secrets Manager placeholder `aristotle/ARISTOTLE_SERVICE_SECRET`, no value at first deploy). There is no Cognito user pool and no API Gateway JWT authorizer — Dynamic's issuer is not an OIDC discovery URL.

After CloudFront is up, add the CloudFront origin (e.g. `https://dxxxx.cloudfront.net`) to **Allowed Origins (Security)** in the Dynamic console, and confirm **Email OTP** and **Embedded Wallets** are enabled.

## Prerequisites on the Mac

- AWS CLI v2, logged in as profile `clawd` (account `468325016687`)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
- Node 20+ and the CDK CLI (`cd infra/cdk && npm ci` provides the local `aws-cdk`)
- Docker (only to build and push the Ergo image)
- `npm` (to build the frontend)

Confirm the account before anything else:

```bash
aws sts get-caller-identity --profile clawd --region us-east-1
# Account must be 468325016687
```

## 1. Bootstrap CDK (once per account/region)

```bash
cd infra/cdk
npm ci
npx cdk bootstrap aws://468325016687/us-east-1 --profile clawd
```

## 2. Build and deploy the FastAPI backend (SAM, guided)

From the repo root:

```bash
sam validate --lint -t infra/sam/template.yaml
sam build -t infra/sam/template.yaml

sam deploy --guided --profile clawd --region us-east-1 \
  --template-file .aws-sam/build/template.yaml
```

When the guided prompts appear, use:

| Prompt | Value |
| --- | --- |
| Stack Name | `aristotle-backend` |
| AWS Region | `us-east-1` |
| Parameter `AristotleMode` | `mock` |
| Parameter `DefaultCapCredits` | `300` |
| Parameter `MaxCapCredits` | `5000` |
| Parameter `CorsOrigins` | `http://localhost:5173,http://127.0.0.1:5173` (add the CloudFront URL after step 4 and redeploy) |
| Confirm changes / allow IAM / save samconfig | Yes, as you prefer |

Note the output **`ApiUrl`** (and `RunsTableName`).

## 3. Build and push the Ergo container, then deploy CDK

```bash
# Create the repo once
aws ecr create-repository --repository-name aristotle-ergo \
  --profile clawd --region us-east-1

ACCOUNT=468325016687
REGION=us-east-1
REPO=$ACCOUNT.dkr.ecr.$REGION.amazonaws.com/aristotle-ergo
aws ecr get-login-password --profile clawd --region $REGION \
  | docker login --username AWS --password-stdin $ACCOUNT.dkr.ecr.$REGION.amazonaws.com

docker build -t $REPO:latest ergo
docker push $REPO:latest

API_URL=$(aws cloudformation describe-stacks --profile clawd --region us-east-1 \
  --stack-name aristotle-backend \
  --query "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue" --output text)

cd infra/cdk
npx cdk synth \
  --context apiUrl=$API_URL \
  --context imageUri=$REPO:latest

npx cdk deploy AristotleFrontendErgo --profile clawd \
  --context apiUrl=$API_URL \
  --context imageUri=$REPO:latest
```

Note the outputs **`FrontendUrl`**, **`FrontendBucketName`**, and **`DistributionId`**.

## 4. Upload the frontend and (optional) allow its origin on the API

```bash
cd ../..   # repo root
cd frontend && npm ci && npm run build && cd ..

BUCKET=   # FrontendBucketName from CDK
DIST=     # DistributionId from CDK
ORIGIN=   # FrontendUrl from CDK, e.g. https://dxxxxx.cloudfront.net

aws s3 sync frontend/dist s3://$BUCKET --delete --profile clawd --region us-east-1
aws cloudfront create-invalidation --distribution-id $DIST --paths "/*" \
  --profile clawd --region us-east-1

# Optional: still allow the CloudFront origin on the API for direct calls
# (the UI itself uses same-origin `/api` via the CloudFront behavior).
sam deploy --profile clawd --region us-east-1 --template-file .aws-sam/build/template.yaml \
  --stack-name aristotle-backend --no-confirm-changeset \
  --parameter-overrides AristotleMode=mock CorsOrigins="$ORIGIN,http://localhost:5173,http://127.0.0.1:5173"
```

Open `$ORIGIN`. The UI loads from CloudFront and calls `/api` on the same host (proxied to the SAM HTTP API). SSE streams may hit CloudFront's origin timeout; the UI already falls back to polling.

## Rollback / teardown

Empty the frontend bucket first (versioning is off; RETAIN would otherwise leave the bucket):

```bash
BUCKET=   # FrontendBucketName
aws s3 rm s3://$BUCKET --recursive --profile clawd --region us-east-1

cd infra/cdk
npx cdk destroy AristotleFrontendErgo --profile clawd

sam delete --stack-name aristotle-backend --profile clawd --region us-east-1

# Optional: delete the ECR repo and leftover log groups
aws ecr delete-repository --repository-name aristotle-ergo --force \
  --profile clawd --region us-east-1
```

Secrets Manager placeholders are deleted with the CDK stack. If you stored a live key, delete or rotate it in the console too.

To stop paying for the Fargate task without tearing everything down:

```bash
aws ecs update-service --cluster <ErgoClusterName> --service <ErgoService name> \
  --desired-count 0 --profile clawd --region us-east-1
```

## Rough monthly cost at idle (us-east-1, list prices, late 2026)

Assumes mock mode, almost no traffic, one Fargate task left running, empty DynamoDB, frontend under 10 MB.

| Resource | Idle estimate |
| --- | --- |
| ECS Fargate 0.25 vCPU / 0.5 GB, 1 task, 730 h | **~$9.00** (CPU ~$7.40 + memory ~$1.60) |
| Secrets Manager, 3 secrets | **~$1.20** ($0.40 each) |
| CloudWatch Logs (quiet, 14-day retention) | **~$0–1** |
| S3 (frontend) + CloudFront (no traffic) | **~$0–0.10** |
| Lambda + HTTP API + DynamoDB on-demand | **~$0** at zero requests |
| VPC (public subnets only, no NAT, no ALB) | **~$0** |
| ECR image storage | **~$0.10** |
| **Total, task left on** | **about $10–13 / month** |
| **Total, Fargate desired count 0** | **about $1–2 / month** |

A NAT gateway or an Application Load Balancer would add ~$16–32 each and are intentionally not used.

## First live run (not part of this deploy)

Still needs an explicit OK from the owner, per project:

1. Keep the deployed `AristotleMode` at `mock` until that OK.
2. Put the real `ARISTOTLE_API_KEY` into the Secrets Manager placeholder (`aristotle/ARISTOTLE_API_KEY`) from the Mac — never commit it. Put a long random value in `aristotle/ARISTOTLE_SERVICE_SECRET` and map it to `ARISTOTLE_SERVICE_SECRET` on both Lambda and the Ergo task (empty placeholders have no version, so do not attach them until they have a value).
3. Attach that secret to the Lambda function (and only then set `AristotleMode=live` on a SAM redeploy). Map it as the env var `ARISTOTLE_API_KEY`; do not print it.
4. Redeploy SAM with `CorsOrigins` still including the CloudFront URL, and `AristotleMode=live`.
5. Confirm the credit cap (default 300, max 5000) and cancel-at-cap stay on.
6. Approve disclosure and spend for that specific project in the UI (prepare → confirm) or via the Ergo ProjectGate token, then submit once.
