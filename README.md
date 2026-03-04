# FinSurv - Financial Surveillance System

AWS-based financial surveillance system for SARB (South African Reserve Bank) compliance monitoring. Detects SDA (Single Discretionary Allowance) and FCA (Foreign Capital Allowance) violations from transaction data.

## Architecture Overview

```
Upload Portal → S3 → Glue ETL → Athena → QuickSight
                ↓
            SNS Notifications
```

**Key Features:**
- Automated transaction data processing (13M+ records)
- Real-time exception detection (333 violations)
- Bank-level accountability tracking
- Interactive QuickSight dashboards
- Email notifications on completion

## Project Structure

```
finsurv-aws/
├── phase1-foundation/          # S3 buckets, IAM roles, Lambda validation
├── phase2-data-cleaning/       # Glue ETL for data cleaning
├── phase3-exception-detection/ # Exception detection with bank tracking
├── phase4-quicksuite/          # Athena tables & QuickSight setup
├── upload-portal/              # Simple HTML upload interface
└── upload-portal-react/        # React-based upload portal
```

## Prerequisites

- AWS CLI configured with appropriate credentials
- AWS Account with permissions for: S3, Glue, Lambda, IAM, Athena, QuickSight, SNS
- Region: `eu-west-1` (Ireland)

## Quick Start

### 1. Deploy Infrastructure (in order)

```bash
# Phase 1: Foundation
cd phase1-foundation
./deploy.sh

# Phase 2: Data Cleaning
cd ../phase2-data-cleaning
./deploy.sh

# Phase 3: Exception Detection
cd ../phase3-exception-detection
./deploy.sh

# Phase 4: QuickSight Setup
cd ../phase4-quicksuite
./deploy.sh
```

### 2. Deploy Upload Portal

**Option A: Simple HTML Portal**
```bash
cd upload-portal/deploy
./deploy.sh
```

**Option B: React Portal**
```bash
cd upload-portal-react
npm install
npm run build
./deploy.sh
```

### 3. Configure Email Notifications

```bash
aws sns subscribe \
  --topic-arn arn:aws:sns:eu-west-1:YOUR_ACCOUNT:finsurv-processing-complete \
  --protocol email \
  --notification-endpoint your-email@company.com \
  --region eu-west-1
```

## Data Flow

1. **Upload**: User uploads CSV file via portal
2. **Validation**: Lambda validates file format and structure
3. **Cleaning**: Glue job removes invalid entries, standardizes data
4. **Detection**: Glue job identifies SDA/FCA violations, tracks last transaction bank
5. **Storage**: Results stored in S3 (Parquet format)
6. **Notification**: SNS email sent on completion
7. **Analysis**: QuickSight dashboards auto-refresh with new data

## Key Components

### Phase 1: Foundation
- S3 buckets (raw, cleaned, processed, scripts)
- IAM roles (Glue, Lambda)
- Lambda validation function

### Phase 2: Data Cleaning
- Removes invalid transactions
- Standardizes date formats
- Validates numeric fields
- Cross-validation Lambda

### Phase 3: Exception Detection
- **SDA Limit**: R1,000,000/year
- **FCA Limit**: R10,000,000/year
- **Combined Limit**: R11,000,000/year
- Tracks `last_transaction_bank` for LH09 letters
- Age categorization
- Beneficiary analysis

### Phase 4: QuickSight
- Athena tables (cleaned_transactions, latest exceptions)
- QuickSight datasets
- Pre-built dashboards

## Output Schema

### Exceptions Table (`finsurv_db.latest`)

| Field | Type | Description |
|-------|------|-------------|
| resident_id_key | double | Unique resident identifier |
| sda_total | double | Total SDA transactions |
| fca_total | double | Total FCA transactions |
| combined_total | double | SDA + FCA total |
| last_transaction_date | date | Most recent transaction date |
| **last_transaction_bank** | double | Bank code of last transaction |
| transaction_count | bigint | Total transactions |
| unique_beneficiaries | bigint | Distinct beneficiaries |
| sda_violation | boolean | Exceeds SDA limit |
| fca_violation | boolean | Exceeds FCA limit |
| combined_violation | boolean | Exceeds combined limit |
| sda_excess | double | Amount over SDA limit |
| fca_excess | double | Amount over FCA limit |
| combined_excess | double | Amount over combined limit |

## LH09 Letter Generation

Query violations by bank for compliance letters:

```sql
-- Get all violations for Bank 16
SELECT 
    resident_id_key,
    combined_total,
    last_transaction_date,
    sda_excess,
    fca_excess
FROM finsurv_db.latest
WHERE last_transaction_bank = 16
ORDER BY combined_total DESC;

-- Bank distribution
SELECT 
    last_transaction_bank,
    COUNT(*) as violation_count,
    SUM(combined_excess) as total_excess
FROM finsurv_db.latest
GROUP BY last_transaction_bank
ORDER BY violation_count DESC;
```

## Monitoring

### Check Processing Status

```bash
# List recent Glue job runs
aws glue get-job-runs --job-name finsurv-exception-enhanced-ireland --region eu-west-1

# Check S3 for latest output
aws s3 ls s3://finsurv-data-ACCOUNT-eu-west-1/processed/exceptions/latest/ --region eu-west-1

# Query Athena
aws athena start-query-execution \
  --query-string "SELECT COUNT(*) FROM finsurv_db.latest" \
  --result-configuration "OutputLocation=s3://aws-athena-query-results-ACCOUNT-eu-west-1/" \
  --region eu-west-1
```

### CloudWatch Logs

- Lambda: `/aws/lambda/finsurv-validate-upload`
- Glue Cleaning: `/aws-glue/jobs/finsurv-data-cleaning-ireland`
- Glue Detection: `/aws-glue/jobs/finsurv-exception-enhanced-ireland`

## Cost Optimization

- Glue jobs use 2 DPUs (minimal cost)
- S3 lifecycle policies archive old data
- Athena queries only scan required partitions
- QuickSight uses DIRECT_QUERY (no SPICE)

## Troubleshooting

### No exceptions detected
- Check Glue job logs in CloudWatch
- Verify data format matches expected schema
- Ensure transaction dates are within current year

### QuickSight not showing data
- Refresh dataset in QuickSight
- Check Athena table has data: `SELECT COUNT(*) FROM finsurv_db.latest`
- Verify IAM permissions for QuickSight

### Email notifications not received
- Check SNS subscription is confirmed
- Verify email in spam folder
- Check Glue job has SNS publish permissions

## Documentation

- `ARCHITECTURE-TALKING-POINTS.md` - Technical architecture details
- `QUICK-TALKING-POINTS.md` - Executive summary
- `DEPLOYMENT_SUMMARY.md` - Deployment history
- `finsurv-architecture.drawio` - Architecture diagram

## Security

- All data encrypted at rest (S3 SSE)
- IAM roles follow least privilege
- No hardcoded credentials
- VPC endpoints for private connectivity (optional)

## License

Internal use only - SARB compliance monitoring

## Support

For issues or questions, contact the FinSurv team.
