import json
import boto3
import os
from datetime import datetime

s3 = boto3.client('s3')

def lambda_handler(event, context):
    """
    Validates uploaded files to S3
    Triggered by S3 upload event
    """
    
    print(f"Event: {json.dumps(event)}")
    
    # Get bucket and key from event
    bucket = event['detail']['bucket']['name']
    key = event['detail']['object']['key']
    size = event['detail']['object']['size']
    
    print(f"Validating file: s3://{bucket}/{key} ({size} bytes)")
    
    validation_results = {
        'file': key,
        'bucket': bucket,
        'size': size,
        'timestamp': datetime.utcnow().isoformat(),
        'checks': []
    }
    
    # Check 1: File size
    max_size = 2 * 1024 * 1024 * 1024  # 2GB
    if size > max_size:
        validation_results['checks'].append({
            'check': 'file_size',
            'status': 'FAIL',
            'message': f'File too large: {size} bytes (max {max_size})'
        })
        return {'statusCode': 400, 'body': 'File too large'}
    else:
        validation_results['checks'].append({
            'check': 'file_size',
            'status': 'PASS',
            'message': f'File size OK: {size} bytes'
        })
    
    # Check 2: File extension
    valid_extensions = ['.sas7bdat', '.xlsx', '.csv', '.parquet']
    file_ext = os.path.splitext(key)[1].lower()
    
    if file_ext not in valid_extensions:
        validation_results['checks'].append({
            'check': 'file_extension',
            'status': 'FAIL',
            'message': f'Invalid extension: {file_ext}'
        })
        return {'statusCode': 400, 'body': 'Invalid file type'}
    else:
        validation_results['checks'].append({
            'check': 'file_extension',
            'status': 'PASS',
            'message': f'Valid extension: {file_ext}'
        })
    
    # Check 3: File path structure
    expected_paths = ['raw/transactions/', 'raw/exclusions/']
    valid_path = any(key.startswith(path) for path in expected_paths)
    
    if not valid_path:
        validation_results['checks'].append({
            'check': 'file_path',
            'status': 'WARN',
            'message': f'Unexpected path: {key}'
        })
    else:
        validation_results['checks'].append({
            'check': 'file_path',
            'status': 'PASS',
            'message': 'File in correct location'
        })
    
    # Check 4: File accessibility
    try:
        response = s3.head_object(Bucket=bucket, Key=key)
        validation_results['checks'].append({
            'check': 'file_accessible',
            'status': 'PASS',
            'message': 'File accessible'
        })
    except Exception as e:
        validation_results['checks'].append({
            'check': 'file_accessible',
            'status': 'FAIL',
            'message': f'Cannot access file: {str(e)}'
        })
        return {'statusCode': 500, 'body': 'File not accessible'}
    
    # Save validation report
    report_key = key.replace('raw/', 'validation/') + '.validation.json'
    s3.put_object(
        Bucket=bucket,
        Key=report_key,
        Body=json.dumps(validation_results, indent=2),
        ContentType='application/json'
    )
    
    # Determine overall status
    failed_checks = [c for c in validation_results['checks'] if c['status'] == 'FAIL']
    
    if failed_checks:
        print(f"Validation FAILED: {len(failed_checks)} checks failed")
        return {'statusCode': 400, 'body': 'Validation failed'}
    else:
        print(f"Validation PASSED: All checks passed")
        return {'statusCode': 200, 'body': 'Validation passed'}
