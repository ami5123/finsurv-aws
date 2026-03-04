import json
import boto3
from datetime import datetime

s3 = boto3.client('s3')
BUCKET = 'finsurv-data-863761415698-eu-west-1'

def lambda_handler(event, context):
    """
    Generate pre-signed URL for S3 upload
    """
    body = json.loads(event['body'])
    file_name = body['fileName']
    
    # Generate unique file path with timestamp
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    s3_key = f'raw/transactions/uploads/{timestamp}_{file_name}'
    
    # Generate pre-signed URL (valid for 5 minutes)
    upload_url = s3.generate_presigned_url(
        'put_object',
        Params={
            'Bucket': BUCKET,
            'Key': s3_key,
            'ContentType': 'application/octet-stream'
        },
        ExpiresIn=300
    )
    
    return {
        'statusCode': 200,
        'headers': {
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Headers': 'Content-Type',
            'Access-Control-Allow-Methods': 'POST'
        },
        'body': json.dumps({
            'uploadUrl': upload_url,
            's3Key': s3_key
        })
    }
