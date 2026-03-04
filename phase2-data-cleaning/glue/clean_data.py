import sys
import boto3
from awsglue.transforms import *
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.sql.functions import col, upper, trim, to_date

args = getResolvedOptions(sys.argv, ['JOB_NAME', 'BUCKET', 'INPUT_FILE', 'RUN_ID', 'FILE_NAME'])
sc = SparkContext()
glueContext = GlueContext(sc)
spark = glueContext.spark_session
job = Job(glueContext)
job.init(args['JOB_NAME'], args)

BUCKET = args['BUCKET']
INPUT_FILE = args['INPUT_FILE']
RUN_ID = args['RUN_ID']
FILE_NAME = args['FILE_NAME']

print("=" * 80)
print("🧹 PHASE 2: DATA CLEANING PIPELINE")
print("=" * 80)
print(f"📂 Source: s3://{BUCKET}/{INPUT_FILE}")
print(f"🆔 Run ID: {RUN_ID}")
print(f"📄 File: {FILE_NAME}")
print("")

# Read transactions
print("⏳ Loading transaction data...")
df = spark.read.csv(
    f"s3://{BUCKET}/{INPUT_FILE}",
    header=True,
    inferSchema=True
)

print(f"✅ Data loaded successfully")
print(f"📊 Columns: {len(df.columns)}")
print("")

# Fix CAT_DESC byte string issue (b'SDA' -> 'SDA')
print("🔧 Fixing data formatting issues...")
from pyspark.sql.functions import regexp_replace

df = df.withColumn('CAT_DESC', 
    regexp_replace(col('CAT_DESC'), "^b'|'$", "")
)

# Clean data - KEEP DUPLICATES, only remove invalid amounts
print("🧼 Applying data quality rules...")
print("   ✓ Removing transactions with RANDVALUE ≤ 0")
print("   ✓ Removing transactions with null RESIDENT_ID_KEY")
print("   ✓ Keeping all duplicate transactions (as required)")
print("")

df_clean = df \
    .filter(col('RANDVALUE') > 0) \
    .filter(col('RESIDENT_ID_KEY').isNotNull()) \
    .withColumn('CAT_DESC', upper(trim(col('CAT_DESC')))) \
    .withColumn('VALUEDATE', to_date(col('VALUEDATE')))

# Show categories
categories = [row.CAT_DESC for row in df_clean.select('CAT_DESC').distinct().collect()]
print(f"📋 Transaction categories found: {', '.join(categories)}")
print("")

# Write to S3 as Parquet
print("💾 Writing cleaned data to S3...")
print(f"📂 Destination: s3://{BUCKET}/cleaned/transactions/")
print("📦 Format: Parquet (Snappy compression)")
print("")

df_clean.write.mode('overwrite').parquet(
    f"s3://{BUCKET}/cleaned/transactions/{RUN_ID}_{FILE_NAME}/",
    compression='snappy'
)

print("=" * 80)
print("✅ PHASE 2 COMPLETE - Data cleaning successful!")
print(f"📂 Output: s3://{BUCKET}/cleaned/transactions/{RUN_ID}_{FILE_NAME}/")
print("=" * 80)

# Trigger Phase 3 (Exception Detection)
print("🚀 Starting Phase 3: Exception Detection...")
glue_client = boto3.client('glue', region_name='eu-west-1')
response = glue_client.start_job_run(
    JobName='finsurv-exception-enhanced-ireland',
    Arguments={
        '--BUCKET': BUCKET,
        '--RUN_ID': RUN_ID,
        '--FILE_NAME': FILE_NAME
    }
)
print(f"✅ Phase 3 started: {response['JobRunId']}")

job.commit()
