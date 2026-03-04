#!/bin/bash

# Phase 1 Deployment Script (No SNS)
# Deploys S3 buckets, IAM roles, and validation Lambda

set -e

REGION="us-east-1"
STACK_PREFIX="finsurv-phase1"

echo "🚀 Deploying Phase 1: Foundation & Data Ingestion"
echo "=================================================="
echo ""

# Step 1: Deploy S3 buckets
echo "📦 Step 1: Creating S3 buckets..."
aws cloudformation deploy \
  --template-file cloudformation/01-s3-buckets.yaml \
  --stack-name ${STACK_PREFIX}-s3 \
  --region ${REGION} \
  --no-fail-on-empty-changeset

BUCKET_NAME=$(aws cloudformation describe-stacks \
  --stack-name ${STACK_PREFIX}-s3 \
  --region ${REGION} \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)

echo "✅ S3 bucket created: ${BUCKET_NAME}"
echo ""

# Step 2: Create folder structure in S3
echo "📁 Step 2: Creating folder structure..."
aws s3api put-object --bucket ${BUCKET_NAME} --key raw/transactions/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key raw/exclusions/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key cleaned/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key processed/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key reports/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key validation/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key quarantine/ --region ${REGION}
aws s3api put-object --bucket ${BUCKET_NAME} --key knowledge-base/regulations/ --region ${REGION}

echo "✅ Folder structure created"
echo ""

# Step 3: Deploy IAM roles
echo "🔐 Step 3: Creating IAM roles..."
BUCKET_ARN="arn:aws:s3:::${BUCKET_NAME}"

aws cloudformation deploy \
  --template-file cloudformation/02-iam-roles.yaml \
  --stack-name ${STACK_PREFIX}-iam \
  --region ${REGION} \
  --parameter-overrides DataBucketArn=${BUCKET_ARN} \
  --capabilities CAPABILITY_NAMED_IAM \
  --no-fail-on-empty-changeset

LAMBDA_ROLE_ARN=$(aws cloudformation describe-stacks \
  --stack-name ${STACK_PREFIX}-iam \
  --region ${REGION} \
  --query 'Stacks[0].Outputs[?OutputKey==`ValidationLambdaRoleArn`].OutputValue' \
  --output text)

echo "✅ IAM roles created"
echo ""

# Step 4: Deploy validation Lambda
echo "⚡ Step 4: Deploying validation Lambda..."
cd lambda
zip -q validate_upload.zip validate_upload.py

aws lambda create-function \
  --function-name FinSurv-ValidateUpload \
  --runtime python3.11 \
  --role ${LAMBDA_ROLE_ARN} \
  --handler validate_upload.lambda_handler \
  --zip-file fileb://validate_upload.zip \
  --timeout 60 \
  --memory-size 256 \
  --region ${REGION} 2>/dev/null || \
aws lambda update-function-code \
  --function-name FinSurv-ValidateUpload \
  --zip-file fileb://validate_upload.zip \
  --region ${REGION} > /dev/null

rm validate_upload.zip
cd ..

echo "✅ Lambda function deployed"
echo ""

# Step 5: Create EventBridge rule
echo "🔔 Step 5: Creating EventBridge rule..."
LAMBDA_ARN=$(aws lambda get-function \
  --function-name FinSurv-ValidateUpload \
  --region ${REGION} \
  --query 'Configuration.FunctionArn' \
  --output text)

# Create rule
aws events put-rule \
  --name finsurv-s3-upload \
  --event-pattern "{\"source\":[\"aws.s3\"],\"detail-type\":[\"Object Created\"],\"detail\":{\"bucket\":{\"name\":[\"${BUCKET_NAME}\"]},\"object\":{\"key\":[{\"prefix\":\"raw/\"}]}}}" \
  --state ENABLED \
  --region ${REGION} > /dev/null

# Add Lambda permission
aws lambda add-permission \
  --function-name FinSurv-ValidateUpload \
  --statement-id AllowEventBridgeInvoke \
  --action lambda:InvokeFunction \
  --principal events.amazonaws.com \
  --source-arn arn:aws:events:${REGION}:$(aws sts get-caller-identity --query Account --output text):rule/finsurv-s3-upload \
  --region ${REGION} 2>/dev/null || echo "  (Permission already exists)"

# Add target
aws events put-targets \
  --rule finsurv-s3-upload \
  --targets "Id"="1","Arn"="${LAMBDA_ARN}" \
  --region ${REGION} > /dev/null

echo "✅ EventBridge rule created"
echo ""

# Summary
echo "=================================================="
echo "✅ Phase 1 Deployment Complete!"
echo "=================================================="
echo ""
echo "📊 Resources Created:"
echo "  • S3 Bucket: ${BUCKET_NAME}"
echo "  • Lambda: FinSurv-ValidateUpload"
echo "  • EventBridge Rule: finsurv-s3-upload"
echo ""
echo "📝 Next Steps:"
echo "  1. Upload your data files to test:"
echo "     aws s3 cp ~/Desktop/finsurv/sda_copy.csv s3://${BUCKET_NAME}/raw/transactions/2025-Q1/"
echo "  2. Check validation results:"
echo "     aws s3 ls s3://${BUCKET_NAME}/validation/"
echo "  3. View Lambda logs:"
echo "     aws logs tail /aws/lambda/FinSurv-ValidateUpload --follow"
echo ""
echo "🎯 Ready for Phase 2: Data Cleaning & Validation"
