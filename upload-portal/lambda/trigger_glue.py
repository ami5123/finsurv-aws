import json
import boto3
from datetime import datetime

glue = boto3.client('glue', region_name='eu-west-1')

def lambda_handler(event, context):
    """
    Triggered by S3 upload - starts Glue jobs with unique run ID
    """
    # Get uploaded file info
    bucket = event['Records'][0]['s3']['bucket']['name']
    key = event['Records'][0]['s3']['object']['key']
    
    # Generate unique run ID from timestamp
    run_id = datetime.now().strftime('%Y%m%d_%H%M%S')
    file_name = key.split('/')[-1].replace('.csv', '').replace('.xlsx', '').replace('.xlsb', '')
    
    print(f"File uploaded: s3://{bucket}/{key}")
    print(f"Run ID: {run_id}")
    
    # Start Phase 2 (Data Cleaning) with unique output path
    response = glue.start_job_run(
        JobName='finsurv-cleaning-job-ireland',
        Arguments={
            '--BUCKET': bucket,
            '--INPUT_FILE': key,
            '--RUN_ID': run_id,
            '--FILE_NAME': file_name
        }
    )
    
    job_run_id = response['JobRunId']
    
    print(f"Started Glue job: {job_run_id}")
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Processing started',
            'jobRunId': job_run_id,
            'runId': run_id
        })
    }
