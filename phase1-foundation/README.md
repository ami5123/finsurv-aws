# Phase 1: Foundation & Data Ingestion

## What This Phase Does
1. Creates S3 bucket with proper structure
2. Sets up IAM roles for Lambda and Glue
3. Deploys file validation Lambda
4. Configures EventBridge for automatic validation
5. Creates SNS topic for alerts

## Architecture
```
S3 Upload → EventBridge → Lambda (Validation) → SNS Alert (if issues)
```

## Deployment

### Prerequisites
- AWS CLI configured
- Appropriate AWS permissions

### Deploy
```bash
cd ~/Desktop/finsurv-aws/phase1-foundation
./deploy.sh
```

### Subscribe to Alerts
```bash
aws sns subscribe \
  --topic-arn <SNS_TOPIC_ARN_FROM_OUTPUT> \
  --protocol email \
  --notification-endpoint your.email@example.com
```

## Testing

### Upload Test File
```bash
# Get bucket name
BUCKET=$(aws cloudformation describe-stacks \
  --stack-name finsurv-phase1-s3 \
  --query 'Stacks[0].Outputs[?OutputKey==`DataBucketName`].OutputValue' \
  --output text)

# Upload transaction data
aws s3 cp ~/Desktop/finsurv/sda_copy.csv \
  s3://${BUCKET}/raw/transactions/2025-Q1/sda_copy.csv

# Upload exclusion lists
aws s3 cp ~/Desktop/finsurv/CED_Blocked_Masked.xlsx \
  s3://${BUCKET}/raw/exclusions/CED_Blocked.xlsx

aws s3 cp ~/Desktop/finsurv/ORM\ Masked\ data.xlsx \
  s3://${BUCKET}/raw/exclusions/ORM_Masked.xlsx
```

### Check Validation Results
```bash
# View validation reports
aws s3 ls s3://${BUCKET}/validation/ --recursive

# Download and view a report
aws s3 cp s3://${BUCKET}/validation/transactions/2025-Q1/sda_copy.csv.validation.json - | jq .
```

### Check Lambda Logs
```bash
aws logs tail /aws/lambda/FinSurv-ValidateUpload --follow
```

## Resources Created
- S3 Bucket: `finsurv-data-<account-id>`
- Lambda: `FinSurv-ValidateUpload`
- IAM Roles: `FinSurv-ValidationLambdaRole`, `FinSurv-GlueServiceRole`
- SNS Topic: `finsurv-alerts`
- EventBridge Rule: `finsurv-s3-upload`

## Cleanup
```bash
# Delete Lambda
aws lambda delete-function --function-name FinSurv-ValidateUpload

# Delete EventBridge rule
aws events remove-targets --rule finsurv-s3-upload --ids 1
aws events delete-rule --name finsurv-s3-upload

# Delete SNS topic
aws sns delete-topic --topic-arn <SNS_TOPIC_ARN>

# Delete CloudFormation stacks
aws cloudformation delete-stack --stack-name finsurv-phase1-iam
aws cloudformation delete-stack --stack-name finsurv-phase1-s3

# Empty and delete S3 bucket
aws s3 rm s3://${BUCKET} --recursive
aws s3 rb s3://${BUCKET}
```

## Next Phase
Once Phase 1 is deployed and tested, proceed to:
**Phase 2: Data Cleaning & Validation**
