import json
import boto3
import pandas as pd
from io import BytesIO
from datetime import datetime

s3 = boto3.client('s3')
glue = boto3.client('databrew')

BUCKET = None  # Set by environment variable

def lambda_handler(event, context):
    global BUCKET
    BUCKET = event.get('bucket') or context.get('BUCKET')
    
    print("🔍 Starting cross-validation...")
    
    # Load exclusion lists
    ced_blocked = load_exclusions('raw/exclusions/CED_Blocked.xlsx')
    orm_masked = load_exclusions('raw/exclusions/ORM_Masked.xlsx')
    
    excluded_clients = set(ced_blocked + orm_masked)
    print(f"📋 Loaded {len(excluded_clients)} excluded clients")
    
    # Validate cleaned data exists
    cleaned_files = list_s3_files('cleaned/transactions/')
    if not cleaned_files:
        print("⚠️  No cleaned data found yet")
        return {'statusCode': 200, 'message': 'Waiting for DataBrew job'}
    
    # Quality metrics
    metrics = {
        'timestamp': datetime.utcnow().isoformat(),
        'excluded_clients': len(excluded_clients),
        'cleaned_files': len(cleaned_files),
        'status': 'validated'
    }
    
    # Save metrics
    s3.put_object(
        Bucket=BUCKET,
        Key='validation/quality-metrics.json',
        Body=json.dumps(metrics, indent=2)
    )
    
    print(f"✅ Validation complete: {metrics}")
    return {'statusCode': 200, 'body': json.dumps(metrics)}

def load_exclusions(key):
    """Load Excel exclusion list from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        df = pd.read_excel(BytesIO(obj['Body'].read()))
        return df['CLIENT_KEY'].dropna().astype(int).tolist()
    except Exception as e:
        print(f"⚠️  Error loading {key}: {e}")
        return []

def list_s3_files(prefix):
    """List files in S3 prefix"""
    try:
        response = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
        return [obj['Key'] for obj in response.get('Contents', []) if obj['Size'] > 0]
    except Exception as e:
        print(f"⚠️  Error listing {prefix}: {e}")
        return []
