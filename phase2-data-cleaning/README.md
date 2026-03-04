# Phase 2: Data Cleaning

## Overview
Cleans raw transaction data and prepares it for exception detection.

## Changes (2026-02-19)
- **REMOVED**: `.dropDuplicates()` - All duplicates now kept
- **ONLY REMOVES**: Transactions with RANDVALUE ≤ 0 (6 rows)

## Output
- **Location**: `s3://finsurv-data-863761415698/cleaned/transactions/`
- **Rows**: 13,239,758 (99.9999% of input)
- **Size**: 105.7 MB (Parquet with snappy compression)
- **Fields**: All 8 columns preserved including THIRDPARTY fields

## Deployment
```bash
./deploy.sh
```

## Glue Job
- **Name**: `finsurv-cleaning-job`
- **Script**: `glue/clean_data.py`
- **Runtime**: ~2 minutes
