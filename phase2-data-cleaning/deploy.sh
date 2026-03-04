#!/bin/bash

# Phase 2 Deployment Script (Simplified with Glue ETL)
set -e

REGION="us-east-1"
STACK_PREFIX="finsurv-phase2"

echo "🚀 Deploying Phase 2: Data Cleaning & Validation"
echo "=================================================="
echo ""

# Get bucket name from Phase 1
BUCKET_NAME=$(aws cloudformation describe-stacks \
  --stack-name finsurv-phase1-s3 \
  --region ${REGION} \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)

echo "📦 Using bucket: ${BUCKET_NAME}"
echo ""

# Step 1: Upload Glue script to S3
echo "📤 Step 1: Uploading Glue script..."
aws s3 cp glue/clean_data.py s3://${BUCKET_NAME}/scripts/clean_data.py

echo "✅ Script uploaded"
echo ""

# Step 2: Deploy Glue stack
echo "🔧 Step 2: Deploying Glue stack..."
aws cloudformation deploy \
  --template-file cloudformation/glue-stack.yaml \
  --stack-name ${STACK_PREFIX}-glue \
  --region ${REGION} \
  --parameter-overrides DataBucketName=${BUCKET_NAME} \
  --capabilities CAPABILITY_NAMED_IAM \
  --no-fail-on-empty-changeset

LAMBDA_ROLE_ARN=$(aws cloudformation describe-stacks \
  --stack-name ${STACK_PREFIX}-glue \
  --region ${REGION} \
  --query 'Stacks[0].Outputs[?OutputKey==`ValidationLambdaRoleArn`].OutputValue' \
  --output text)

echo "✅ Glue stack deployed"
echo ""

# Step 3: Deploy validation Lambda
echo "⚡ Step 3: Deploying validation Lambda..."
cd lambda
zip -q cross_validate.zip cross_validate.py

# Create Lambda layer for pandas
mkdir -p python
pip install -q pandas openpyxl -t python/ 2>/dev/null
zip -qr pandas-layer.zip python/
rm -rf python

# Create layer
LAYER_ARN=$(aws lambda publish-layer-version \
  --layer-name finsurv-pandas \
  --zip-file fileb://pandas-layer.zip \
  --compatible-runtimes python3.11 \
  --region ${REGION} \
  --query 'LayerVersionArn' \
  --output text 2>/dev/null)

# Create/update Lambda
aws lambda create-function \
  --function-name FinSurv-CrossValidate \
  --runtime python3.11 \
  --role ${LAMBDA_ROLE_ARN} \
  --handler cross_validate.lambda_handler \
  --zip-file fileb://cross_validate.zip \
  --timeout 300 \
  --memory-size 512 \
  --environment Variables="{BUCKET=${BUCKET_NAME}}" \
  --layers ${LAYER_ARN} \
  --region ${REGION} 2>/dev/null || \
aws lambda update-function-code \
  --function-name FinSurv-CrossValidate \
  --zip-file fileb://cross_validate.zip \
  --region ${REGION} > /dev/null

sleep 2

aws lambda update-function-configuration \
  --function-name FinSurv-CrossValidate \
  --environment Variables="{BUCKET=${BUCKET_NAME}}" \
  --layers ${LAYER_ARN} \
  --region ${REGION} > /dev/null 2>&1 || true

rm cross_validate.zip pandas-layer.zip
cd ..

echo "✅ Lambda deployed"
echo ""

# Step 4: Start Glue job
echo "🧹 Step 4: Starting Glue cleaning job..."
JOB_RUN_ID=$(aws glue start-job-run \
  --job-name finsurv-cleaning-job \
  --region ${REGION} \
  --query 'JobRunId' \
  --output text)

echo "✅ Glue job started: ${JOB_RUN_ID}"
echo ""

# Summary
echo "=================================================="
echo "✅ Phase 2 Deployment Complete!"
echo "=================================================="
echo ""
echo "📊 Resources Created:"
echo "  • Glue Job: finsurv-cleaning-job (RUNNING)"
echo "  • Lambda: FinSurv-CrossValidate"
echo "  • Lambda Layer: finsurv-pandas"
echo ""
echo "📝 Monitor Progress:"
echo "  aws glue get-job-run --job-name finsurv-cleaning-job --run-id ${JOB_RUN_ID} --query 'JobRun.JobRunState'"
echo ""
echo "⏱️  Glue job will take ~5-10 minutes for 13.2M rows"
echo "🎯 Ready for Phase 3 once cleaning completes"
