# Phase 3: Enhanced Exception Detection

## Overview
Detects SARB FX compliance violations with enhanced THIRDPARTY and age analysis.

## Features (2026-02-19)
- Aggregate transactions by client
- Calculate SDA/FCA/combined totals
- Flag violations (SDA >R1M, FCA >R10M, combined >R11M)
- **NEW**: THIRDPARTY beneficiary analysis
- **NEW**: Age-based categorization
- **NEW**: Structuring detection (>10 beneficiaries)

## Output Fields
### Core Fields
- `RESIDENT_ID_KEY` - Client ID
- `sda_total`, `fca_total`, `repatriation_total`, `combined_total`
- `sda_violation`, `fca_violation`, `combined_violation`
- `sda_excess`, `fca_excess`, `combined_excess`
- `transaction_count`, `first_transaction_date`, `last_transaction_date`
- `primary_bank_code`, `bank_code`

### Enhanced Fields (NEW)
- `unique_beneficiaries` - Count of different recipients
- `transactions_with_beneficiary` - Transactions with THIRDPARTY data
- `beneficiary_ratio` - % of transactions with beneficiary info
- `high_beneficiary_count` - Flag for >10 beneficiaries (structuring)
- `client_age` - Calculated from RESIDENT_DATEOFBIRTH
- `age_category` - "Under 18" or "Adult"
- `resident_dob` - Original date of birth

## Results
- **Input**: 13,239,758 transactions
- **Unique clients**: 1,708,971
- **Violations**: 377 clients
- **After exclusions**: 322 exceptions
- **Output**: `s3://finsurv-data-863761415698/processed/exceptions-enhanced-v2/`

## Deployment
```bash
# Upload script
aws s3 cp glue/detect_exceptions_enhanced.py \
  s3://finsurv-data-863761415698/scripts/detect_exceptions_enhanced.py \
  --region us-east-1

# Run job
aws glue start-job-run \
  --job-name finsurv-exception-enhanced \
  --region us-east-1
```

## Glue Job
- **Name**: `finsurv-exception-enhanced`
- **Script**: `glue/detect_exceptions_enhanced.py`
- **Runtime**: ~2 minutes
- **Workers**: 3 × G.1X

## Analysis Capabilities
1. **Structuring Detection**: Identify clients sending to many recipients
2. **Age-Based Risk**: Profile violations by age category
3. **Beneficiary Patterns**: Analyze transaction distribution
4. **Network Analysis**: Find common beneficiaries across clients
