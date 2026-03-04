#!/bin/bash

# Phase 3 Enhanced Deployment Script
set -e

REGION="us-east-1"
BUCKET_NAME="finsurv-data-863761415698"

echo "🚀 Deploying Phase 3: Enhanced Exception Detection"
echo "===================================================="
echo ""

# Step 1: Upload Glue script
echo "📤 Step 1: Uploading enhanced Glue script..."
aws s3 cp glue/detect_exceptions_enhanced.py \
  s3://${BUCKET_NAME}/scripts/detect_exceptions_enhanced.py \
  --region ${REGION}

echo "✅ Script uploaded"
echo ""

# Step 2: Check if job exists
echo "🔧 Step 2: Checking Glue job..."
if aws glue get-job --job-name finsurv-exception-enhanced --region ${REGION} 2>/dev/null; then
  echo "✅ Job exists"
else
  echo "📝 Creating new job..."
  
  # Get role from Phase 2
  ROLE_ARN=$(aws cloudformation describe-stacks \
    --stack-name finsurv-phase2-glue \
    --region ${REGION} \
    --query 'Stacks[0].Outputs[?OutputKey==`GlueRoleArn`].OutputValue' \
    --output text)
  
  aws glue create-job \
    --name finsurv-exception-enhanced \
    --role ${ROLE_ARN} \
    --command "Name=glueetl,ScriptLocation=s3://${BUCKET_NAME}/scripts/detect_exceptions_enhanced.py,PythonVersion=3" \
    --default-arguments '{"--job-language":"python","--BUCKET":"'${BUCKET_NAME}'","--additional-python-modules":"openpyxl"}' \
    --glue-version "4.0" \
    --number-of-workers 3 \
    --worker-type G.1X \
    --region ${REGION}
  
  echo "✅ Job created"
fi

echo ""

# Step 3: Run job
echo "▶️  Step 3: Starting Glue job..."
JOB_RUN_ID=$(aws glue start-job-run \
  --job-name finsurv-exception-enhanced \
  --region ${REGION} \
  --query 'JobRunId' \
  --output text)

echo "Job Run ID: ${JOB_RUN_ID}"
echo ""
echo "Monitor progress:"
echo "  aws glue get-job-run --job-name finsurv-exception-enhanced --run-id ${JOB_RUN_ID} --region ${REGION}"
echo ""
echo "✅ Deployment complete!"
