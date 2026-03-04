#!/bin/bash

# Deploy Upload Portal for SARB FX Compliance
# Minimal setup: S3 + Lambda + API Gateway

BUCKET="finsurv-data-863761415698"
REGION="us-east-1"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)

echo "🚀 Deploying Upload Portal..."
echo ""

# 1. Create S3 bucket for web hosting
echo "📦 Step 1: Setting up web hosting..."
PORTAL_BUCKET="finsurv-upload-portal-${ACCOUNT_ID}"

aws s3 mb s3://${PORTAL_BUCKET} --region ${REGION} 2>/dev/null || echo "Bucket exists"

# Enable static website hosting
aws s3 website s3://${PORTAL_BUCKET} \
  --index-document index.html \
  --region ${REGION}

# Upload HTML
aws s3 cp ../index.html s3://${PORTAL_BUCKET}/index.html \
  --content-type "text/html" \
  --region ${REGION}

# Make public
aws s3api put-bucket-policy \
  --bucket ${PORTAL_BUCKET} \
  --policy "{
    \"Version\": \"2012-10-17\",
    \"Statement\": [{
      \"Sid\": \"PublicReadGetObject\",
      \"Effect\": \"Allow\",
      \"Principal\": \"*\",
      \"Action\": \"s3:GetObject\",
      \"Resource\": \"arn:aws:s3:::${PORTAL_BUCKET}/*\"
    }]
  }" \
  --region ${REGION}

echo "✅ Portal URL: http://${PORTAL_BUCKET}.s3-website-${REGION}.amazonaws.com"
echo ""

# 2. Create Lambda for pre-signed URLs
echo "⚡ Step 2: Creating Lambda functions..."

# Package Lambda
cd lambda
zip -q get_upload_url.zip get_upload_url.py
zip -q trigger_glue.zip trigger_glue.py

# Create IAM role for Lambda
ROLE_NAME="FinSurv-UploadLambdaRole"
aws iam create-role \
  --role-name ${ROLE_NAME} \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Principal": {"Service": "lambda.amazonaws.com"},
      "Action": "sts:AssumeRole"
    }]
  }' 2>/dev/null || echo "Role exists"

# Attach policies
aws iam attach-role-policy \
  --role-name ${ROLE_NAME} \
  --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole

aws iam attach-role-policy \
  --role-name ${ROLE_NAME} \
  --policy-arn arn:aws:iam::aws:policy/AmazonS3FullAccess

aws iam attach-role-policy \
  --role-name ${ROLE_NAME} \
  --policy-arn arn:aws:iam::aws:policy/AWSGlueConsoleFullAccess

sleep 10  # Wait for role propagation

# Create Lambda functions
aws lambda create-function \
  --function-name finsurv-get-upload-url \
  --runtime python3.11 \
  --role arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME} \
  --handler get_upload_url.lambda_handler \
  --zip-file fileb://get_upload_url.zip \
  --timeout 30 \
  --region ${REGION} 2>/dev/null || \
aws lambda update-function-code \
  --function-name finsurv-get-upload-url \
  --zip-file fileb://get_upload_url.zip \
  --region ${REGION}

aws lambda create-function \
  --function-name finsurv-trigger-glue \
  --runtime python3.11 \
  --role arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME} \
  --handler trigger_glue.lambda_handler \
  --zip-file fileb://trigger_glue.zip \
  --timeout 60 \
  --region ${REGION} 2>/dev/null || \
aws lambda update-function-code \
  --function-name finsurv-trigger-glue \
  --zip-file fileb://trigger_glue.zip \
  --region ${REGION}

rm *.zip
cd ..

echo "✅ Lambda functions created"
echo ""

# 3. Create API Gateway
echo "🌐 Step 3: Creating API Gateway..."

API_ID=$(aws apigatewayv2 create-api \
  --name finsurv-upload-api \
  --protocol-type HTTP \
  --cors-configuration AllowOrigins="*",AllowMethods="POST,OPTIONS",AllowHeaders="Content-Type" \
  --region ${REGION} \
  --query 'ApiId' \
  --output text 2>/dev/null)

if [ -z "$API_ID" ]; then
  API_ID=$(aws apigatewayv2 get-apis --region ${REGION} --query "Items[?Name=='finsurv-upload-api'].ApiId" --output text)
fi

# Create integration
INTEGRATION_ID=$(aws apigatewayv2 create-integration \
  --api-id ${API_ID} \
  --integration-type AWS_PROXY \
  --integration-uri arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:finsurv-get-upload-url \
  --payload-format-version 2.0 \
  --region ${REGION} \
  --query 'IntegrationId' \
  --output text)

# Create route
aws apigatewayv2 create-route \
  --api-id ${API_ID} \
  --route-key "POST /upload" \
  --target integrations/${INTEGRATION_ID} \
  --region ${REGION}

# Create stage
aws apigatewayv2 create-stage \
  --api-id ${API_ID} \
  --stage-name prod \
  --auto-deploy \
  --region ${REGION} 2>/dev/null || echo "Stage exists"

# Grant API Gateway permission to invoke Lambda
aws lambda add-permission \
  --function-name finsurv-get-upload-url \
  --statement-id apigateway-invoke \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:${REGION}:${ACCOUNT_ID}:${API_ID}/*/*" \
  --region ${REGION} 2>/dev/null || echo "Permission exists"

API_URL="https://${API_ID}.execute-api.${REGION}.amazonaws.com/prod"
echo "✅ API Gateway URL: ${API_URL}"
echo ""

# 4. Setup S3 trigger for Glue
echo "🔔 Step 4: Setting up S3 trigger..."

aws lambda add-permission \
  --function-name finsurv-trigger-glue \
  --statement-id s3-trigger \
  --action lambda:InvokeFunction \
  --principal s3.amazonaws.com \
  --source-arn arn:aws:s3:::${BUCKET} \
  --region ${REGION} 2>/dev/null || echo "Permission exists"

aws s3api put-bucket-notification-configuration \
  --bucket ${BUCKET} \
  --notification-configuration '{
    "LambdaFunctionConfigurations": [{
      "LambdaFunctionArn": "arn:aws:lambda:'${REGION}':'${ACCOUNT_ID}':function:finsurv-trigger-glue",
      "Events": ["s3:ObjectCreated:*"],
      "Filter": {
        "Key": {
          "FilterRules": [{
            "Name": "prefix",
            "Value": "raw/transactions/uploads/"
          }]
        }
      }
    }]
  }' \
  --region ${REGION}

echo "✅ S3 trigger configured"
echo ""

# 5. Update HTML with API URL
echo "🔧 Step 5: Updating portal with API URL..."

sed -i.bak "s|YOUR_API_GATEWAY_URL|${API_URL}|g" ../index.html
aws s3 cp ../index.html s3://${PORTAL_BUCKET}/index.html \
  --content-type "text/html" \
  --region ${REGION}

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║              ✅ UPLOAD PORTAL DEPLOYED!                      ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
echo "📍 Portal URL:"
echo "   http://${PORTAL_BUCKET}.s3-website-${REGION}.amazonaws.com"
echo ""
echo "🔗 API Endpoint:"
echo "   ${API_URL}/upload"
echo ""
echo "📋 How it works:"
echo "   1. User uploads CSV via portal"
echo "   2. File goes to S3: raw/transactions/uploads/"
echo "   3. Lambda triggers Glue jobs automatically"
echo "   4. Phase 2 → Phase 3 → Results in Quick Suite"
echo ""
echo "🧪 Test it:"
echo "   1. Open the portal URL"
echo "   2. Upload a CSV file"
echo "   3. Check Glue console for job runs"
echo ""
