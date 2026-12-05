import * as cdk from "aws-cdk-lib";
import * as cloudfront from "aws-cdk-lib/aws-cloudfront";
import * as origins from "aws-cdk-lib/aws-cloudfront-origins";
import * as ec2 from "aws-cdk-lib/aws-ec2";
import * as ecr from "aws-cdk-lib/aws-ecr";
import * as ecs from "aws-cdk-lib/aws-ecs";
import * as iam from "aws-cdk-lib/aws-iam";
import * as logs from "aws-cdk-lib/aws-logs";
import * as s3 from "aws-cdk-lib/aws-s3";
import * as secretsmanager from "aws-cdk-lib/aws-secretsmanager";
import { Construct } from "constructs";

export interface AristotleStackProps extends cdk.StackProps {
  /** FastAPI HTTP API base URL from the SAM stack output ApiUrl. */
  apiUrl: string;
  /** Optional pre-pushed image URI. When omitted, use the documented ECR repo tag pending. */
  imageUri?: string;
}

/**
 * Frontend + Ergo runtime. The FastAPI backend is deployed by SAM, not this stack.
 * Secrets Manager entries are created as named placeholders with no secret values.
 */
export class AristotleStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: AristotleStackProps) {
    super(scope, id, props);

    const frontendBucket = new s3.Bucket(this, "FrontendBucket", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
      autoDeleteObjects: false,
    });

    // The Vite UI calls relative `/api/...`. Proxy that path to the SAM HTTP API
    // so the CloudFront URL is same-origin and no API URL has to be baked into the bundle.
    const api = new URL(props.apiUrl);
    const apiOrigin = new origins.HttpOrigin(api.host, {
      protocolPolicy: cloudfront.OriginProtocolPolicy.HTTPS_ONLY,
      originPath: api.pathname.replace(/\/$/, "") || undefined,
    });

    // Viewer-request rewrite for SPA routes. Custom error responses would also
    // rewrite /api 404s to index.html, so we do not use them.
    const spaRewrite = new cloudfront.Function(this, "SpaRewrite", {
      code: cloudfront.FunctionCode.fromInline(
        "function handler(event) {\n" +
          "  var request = event.request;\n" +
          "  var uri = request.uri;\n" +
          "  if (uri.indexOf('/api/') === 0) { return request; }\n" +
          "  if (uri.indexOf('.') !== -1) { return request; }\n" +
          "  request.uri = '/index.html';\n" +
          "  return request;\n" +
          "}\n",
      ),
    });

    const distribution = new cloudfront.Distribution(this, "FrontendDistribution", {
      comment: "Aristotle Vite UI (private S3 origin via OAC)",
      defaultRootObject: "index.html",
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(frontendBucket),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        cachePolicy: cloudfront.CachePolicy.CACHING_OPTIMIZED,
        functionAssociations: [
          { function: spaRewrite, eventType: cloudfront.FunctionEventType.VIEWER_REQUEST },
        ],
      },
      additionalBehaviors: {
        "/api/*": {
          origin: apiOrigin,
          viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
          cachePolicy: cloudfront.CachePolicy.CACHING_DISABLED,
          originRequestPolicy: cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
          allowedMethods: cloudfront.AllowedMethods.ALLOW_ALL,
        },
      },
    });

    // Named placeholders only. CfnSecret with no SecretString and no
    // GenerateSecretString creates the secret without a version/value.
    const aristotleKey = new secretsmanager.CfnSecret(this, "AristotleApiKey", {
      name: "aristotle/ARISTOTLE_API_KEY",
      description: "Placeholder for ARISTOTLE_API_KEY. Put a value only for live mode; never commit it.",
    });
    const anthropicKey = new secretsmanager.CfnSecret(this, "AnthropicApiKey", {
      name: "aristotle/ANTHROPIC_API_KEY",
      description: "Placeholder for ANTHROPIC_API_KEY. Put a value only if using LLM codegen; never commit it.",
    });
    const serviceSecret = new secretsmanager.CfnSecret(this, "ServiceSecret", {
      name: "aristotle/ARISTOTLE_SERVICE_SECRET",
      description: "Placeholder for the Ergo-to-backend shared secret. Put a value after deploy; never commit it.",
    });

    // Public subnets only, no NAT gateway (avoids ~$32/month idle). The Ergo
    // task gets a public IP so it can reach the SAM HTTP API; it has no inbound
    // listener and no ALB.
    // Environment-agnostic (no AZ lookup) so `cdk synth` works without credentials.
    const vpc = new ec2.Vpc(this, "Vpc", {
      maxAzs: 2,
      natGateways: 0,
      subnetConfiguration: [{ name: "public", subnetType: ec2.SubnetType.PUBLIC }],
    });

    const cluster = new ecs.Cluster(this, "Cluster", { vpc });

    const imageUri =
      props.imageUri ??
      `${this.account}.dkr.ecr.${this.region}.amazonaws.com/aristotle-ergo:pending`;

    // Prefer fromEcrRepository so the execution role gets a pull policy without
    // a warning, and so synth does not need credentials (name-only import).
    const ecrMatch = imageUri.match(/\.amazonaws\.com\/([^:]+)(?::(.+))?$/);
    const ecrRepoName = ecrMatch?.[1] ?? "aristotle-ergo";
    const ecrTag = ecrMatch?.[2] ?? "pending";
    const ergoRepo = ecr.Repository.fromRepositoryName(this, "ErgoRepo", ecrRepoName);
    const ergoImage = ecrMatch
      ? ecs.ContainerImage.fromEcrRepository(ergoRepo, ecrTag)
      : ecs.ContainerImage.fromRegistry(imageUri);

    const taskDef = new ecs.FargateTaskDefinition(this, "ErgoTask", {
      cpu: 256,
      memoryLimitMiB: 512,
      runtimePlatform: {
        cpuArchitecture: ecs.CpuArchitecture.X86_64,
        operatingSystemFamily: ecs.OperatingSystemFamily.LINUX,
      },
    });

    const logGroup = new logs.LogGroup(this, "ErgoLogs", {
      retention: logs.RetentionDays.TWO_WEEKS,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    taskDef.addToExecutionRolePolicy(
      new iam.PolicyStatement({
        actions: [
          "ecr:GetAuthorizationToken",
          "ecr:BatchCheckLayerAvailability",
          "ecr:GetDownloadUrlForLayer",
          "ecr:BatchGetImage",
        ],
        resources: ["*"],
      }),
    );

    taskDef.addContainer("ergo", {
      image: ergoImage,
      logging: ecs.LogDrivers.awsLogs({ logGroup, streamPrefix: "ergo" }),
      environment: {
        ARISTOTLE_MODE: "mock",
        ARISTOTLE_DEFAULT_CAP_CREDITS: "300",
        ARISTOTLE_MAX_CAP_CREDITS: "5000",
        ARISTOTLE_BACKEND_URL: props.apiUrl,
        // Keys are not injected. For a later live run, map the Secrets Manager
        // ARNs below onto the task as secrets (see DEPLOY.md).
      },
    });

    // desiredCount 1, no autoscaling (scale-to-1).
    const service = new ecs.FargateService(this, "ErgoService", {
      cluster,
      taskDefinition: taskDef,
      desiredCount: 1,
      minHealthyPercent: 0,
      maxHealthyPercent: 100,
      assignPublicIp: true,
      vpcSubnets: { subnetType: ec2.SubnetType.PUBLIC },
      circuitBreaker: { rollback: true },
    });

    new cdk.CfnOutput(this, "FrontendUrl", {
      description: "CloudFront URL for the Vite UI",
      value: `https://${distribution.distributionDomainName}`,
    });
    new cdk.CfnOutput(this, "FrontendBucketName", {
      description: "Private S3 bucket to sync frontend/dist into",
      value: frontendBucket.bucketName,
    });
    new cdk.CfnOutput(this, "DistributionId", { value: distribution.distributionId });
    new cdk.CfnOutput(this, "BackendUrl", {
      description: "FastAPI URL passed to Ergo as ARISTOTLE_BACKEND_URL",
      value: props.apiUrl,
    });
    new cdk.CfnOutput(this, "ErgoClusterName", { value: cluster.clusterName });
    new cdk.CfnOutput(this, "ErgoServiceName", { value: service.serviceName });
    new cdk.CfnOutput(this, "ErgoImageUri", { value: imageUri });
    new cdk.CfnOutput(this, "AristotleApiKeySecretArn", { value: aristotleKey.ref });
    new cdk.CfnOutput(this, "AnthropicApiKeySecretArn", { value: anthropicKey.ref });
    new cdk.CfnOutput(this, "ServiceSecretArn", { value: serviceSecret.ref });
  }
}
