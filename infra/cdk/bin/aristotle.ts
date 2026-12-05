#!/usr/bin/env node
import * as cdk from "aws-cdk-lib";
import { AristotleStack } from "../lib/aristotle-stack";

const app = new cdk.App();

// Do not pin env unless the caller already has an AWS identity (cdk deploy
// --profile ...). Pinning account/region makes Vpc look up AZs and `cdk synth`
// would then require credentials, which we do not use in this repo's checks.
const account = process.env.CDK_DEFAULT_ACCOUNT;
const region = process.env.CDK_DEFAULT_REGION ?? "us-east-1";
const apiUrl = app.node.tryGetContext("apiUrl") ?? process.env.ARISTOTLE_BACKEND_URL ?? "https://pending-sam-api.example";
const imageUri = app.node.tryGetContext("imageUri") as string | undefined;

new AristotleStack(app, "AristotleFrontendErgo", {
  env: account ? { account, region } : undefined,
  description: "Aristotle frontend (S3+CloudFront) and Ergo Fargate service; secrets placeholders only.",
  apiUrl,
  imageUri,
});
