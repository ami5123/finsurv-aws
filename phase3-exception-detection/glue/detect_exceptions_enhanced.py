import sys
from awsglue.transforms import *
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.sql.functions import col, sum, when, coalesce, lit, upper, trim, min, max, count, first, countDistinct, row_number
from pyspark.sql.window import Window
import boto3
from datetime import datetime

args = getResolvedOptions(sys.argv, ['JOB_NAME', 'BUCKET', 'RUN_ID', 'FILE_NAME'])
sc = SparkContext()
glueContext = GlueContext(sc)
spark = glueContext.spark_session
job = Job(glueContext)
job.init(args['JOB_NAME'], args)

BUCKET = args['BUCKET']
RUN_ID = args['RUN_ID']
FILE_NAME = args['FILE_NAME']

print("=" * 80)
print("🔍 PHASE 3: ENHANCED EXCEPTION DETECTION")
print("=" * 80)
print(f"🆔 Run ID: {RUN_ID}")
print(f"📄 File: {FILE_NAME}")
print("Features:")
print("  ✓ SARB limit violation detection (SDA/FCA/Combined)")
print("  ✓ THIRDPARTY beneficiary pattern analysis")
print("  ✓ Age-based risk profiling")
print("  ✓ Structuring detection (>10 beneficiaries)")
print("  ✓ Exclusion list filtering (CED/ORM)")
print("")

# Load cleaned transactions
print("⏳ Loading cleaned transaction data...")
df = spark.read.parquet(f"s3://{BUCKET}/cleaned/transactions/{RUN_ID}_{FILE_NAME}/")
transaction_count = df.count()
print(f"✅ Loaded {transaction_count:,} cleaned transactions")
print("")

# Load exclusion lists
print("📋 Loading exclusion lists...")
import pandas as pd
import boto3
from io import BytesIO

s3_client = boto3.client('s3')

# Load exclusion lists (CSV format for Glue compatibility)
excluded = None
excluded_count = 0
try:
    print("   • Loading CED_Blocked.csv...")
    ced_df = spark.read.csv(f"s3://{BUCKET}/raw/exclusions/CED_Blocked.csv", header=True)
    ced_spark = ced_df.select(col("CLIENT_KEY").alias("excluded_id")).filter(col("excluded_id").isNotNull())
    ced_count = ced_spark.count()
    print(f"     ✓ {ced_count:,} CED blocked clients")
    
    print("   • Loading ORM_Masked.csv...")
    orm_df = spark.read.csv(f"s3://{BUCKET}/raw/exclusions/ORM_Masked.csv", header=True)
    orm_spark = orm_df.select(col("CLIENT_KEY").alias("excluded_id")).filter(col("excluded_id").isNotNull())
    orm_count = orm_spark.count()
    print(f"     ✓ {orm_count:,} ORM masked clients")
    
    excluded = ced_spark.union(orm_spark).distinct()
    excluded_count = excluded.count()
    print(f"✅ Total excluded clients: {excluded_count:,}")
except Exception as e:
    print(f"     ⚠️  Could not load exclusion lists: {str(e)}")
    print(f"     💡 Continuing without exclusion filtering")
    excluded = None
    excluded_count = 0

print("")

# CRITICAL: Aggregate THIRDPARTY transactions back to RESIDENT
# When RESIDENT_ID_KEY appears as THIRDPARTY_ID_KEY, it means they're transacting through another account
# We must add those amounts to their total
print("🔄 Step 1: Aggregating transactions by RESIDENT_ID_KEY...")
print("   • Calculating SDA/FCA/REPATRIATION totals")
print("   • Analyzing beneficiary patterns (THIRDPARTY_ID_KEY)")
print("   • Extracting age demographics")
print("   • Identifying last transaction bank")
print("")

# Get bank from most recent transaction per resident
window_spec = Window.partitionBy("RESIDENT_ID_KEY").orderBy(col("VALUEDATE").desc())
df_with_rank = df.withColumn("row_num", row_number().over(window_spec))
last_bank_df = df_with_rank.filter(col("row_num") == 1).select(
    "RESIDENT_ID_KEY",
    col("AD").alias("last_transaction_bank"),
    col("VALUEDATE").alias("last_transaction_date_check")
)

client_enriched = df.groupBy("RESIDENT_ID_KEY").agg(
    # Original category totals
    sum(when(col("CAT_DESC") == "SDA", col("RANDVALUE")).otherwise(0)).alias("sda_total"),
    sum(when(col("CAT_DESC") == "FCA", col("RANDVALUE")).otherwise(0)).alias("fca_total"),
    sum(when(col("CAT_DESC") == "REPATRIATION", col("RANDVALUE")).otherwise(0)).alias("repatriation_total"),
    
    # Date range
    min("VALUEDATE").alias("first_transaction_date"),
    max("VALUEDATE").alias("last_transaction_date"),
    
    # Transaction counts
    count("*").alias("transaction_count"),
    
    # NEW: THIRDPARTY analysis
    countDistinct(when(col("THIRDPARTY_ID_KEY").isNotNull(), col("THIRDPARTY_ID_KEY"))).alias("unique_beneficiaries"),
    count(when(col("THIRDPARTY_ID_KEY").isNotNull(), 1)).alias("transactions_with_beneficiary"),
    
    # NEW: Age information (extract from RESIDENT_DATEOFBIRTH)
    first("RESIDENT_DATEOFBIRTH").alias("resident_dob")
)

# Join last transaction bank
client_enriched = client_enriched.join(last_bank_df, "RESIDENT_ID_KEY", "left")

# Calculate combined total
client_enriched = client_enriched.withColumn(
    "combined_total",
    col("sda_total") + col("fca_total") - coalesce(col("repatriation_total"), lit(0))
)

# Calculate age (assuming YYMMDD format, 19XX for years 00-99)
from pyspark.sql.functions import substring, lit as spark_lit
client_enriched = client_enriched.withColumn(
    "client_age",
    spark_lit(2025) - (spark_lit(1900) + substring(col("resident_dob"), 2, 2).cast("int"))
).withColumn(
    "age_category",
    when(spark_lit(2025) - (spark_lit(1900) + substring(col("resident_dob"), 2, 2).cast("int")) < 18, "Under 18")
    .otherwise("Adult")
)

unique_clients = client_enriched.count()
print(f"✅ Aggregated {unique_clients:,} unique clients")
print("")

# CRITICAL: Aggregate THIRDPARTY transactions back to RESIDENT
# When a RESIDENT appears as THIRDPARTY, add those amounts to their total
print("🔄 Step 2: Aggregating THIRDPARTY transactions back to RESIDENT...")
print("   • Finding residents who appear as beneficiaries")
print("   • Adding those transaction amounts to their totals")
print("")

# Aggregate transactions where RESIDENT_ID_KEY appears as THIRDPARTY_ID_KEY
thirdparty_as_resident = df.filter(col("THIRDPARTY_ID_KEY").isNotNull()).groupBy("THIRDPARTY_ID_KEY").agg(
    sum(when(col("CAT_DESC") == "SDA", col("RANDVALUE")).otherwise(0)).alias("thirdparty_sda"),
    sum(when(col("CAT_DESC") == "FCA", col("RANDVALUE")).otherwise(0)).alias("thirdparty_fca"),
    sum(when(col("CAT_DESC") == "REPATRIATION", col("RANDVALUE")).otherwise(0)).alias("thirdparty_repatriation"),
    count("*").alias("thirdparty_transaction_count")
).withColumnRenamed("THIRDPARTY_ID_KEY", "resident_as_thirdparty")

thirdparty_count = thirdparty_as_resident.count()
print(f"   • Found {thirdparty_count:,} unique IDs appearing as THIRDPARTY")

# Count how many will be updated
residents_to_update = client_enriched.join(
    thirdparty_as_resident.select("resident_as_thirdparty"),
    client_enriched.RESIDENT_ID_KEY == col("resident_as_thirdparty"),
    "inner"
).count()
print(f"   • Will update {residents_to_update:,} residents with THIRDPARTY amounts")

# Join and add THIRDPARTY amounts to RESIDENT totals
client_enriched = client_enriched.join(
    thirdparty_as_resident,
    client_enriched.RESIDENT_ID_KEY == thirdparty_as_resident.resident_as_thirdparty,
    "left"
)

# Add THIRDPARTY amounts to totals
client_enriched = client_enriched.withColumn(
    "sda_total",
    col("sda_total") + coalesce(col("thirdparty_sda"), lit(0))
).withColumn(
    "fca_total",
    col("fca_total") + coalesce(col("thirdparty_fca"), lit(0))
).withColumn(
    "repatriation_total",
    col("repatriation_total") + coalesce(col("thirdparty_repatriation"), lit(0))
).withColumn(
    "transaction_count",
    col("transaction_count") + coalesce(col("thirdparty_transaction_count"), lit(0))
)

# Recalculate combined total after adding THIRDPARTY amounts
client_enriched = client_enriched.withColumn(
    "combined_total",
    col("sda_total") + col("fca_total") - col("repatriation_total")
)

# Drop temporary THIRDPARTY columns
client_enriched = client_enriched.drop("resident_as_thirdparty", "thirdparty_sda", "thirdparty_fca", "thirdparty_repatriation", "thirdparty_transaction_count")

print("✅ THIRDPARTY aggregation complete")
print("")

# Flag exceptions
print("🚨 Detecting SARB limit violations...")
print("   • SDA limit: R1,000,000")
print("   • FCA limit: R10,000,000")
print("   • Combined limit: R11,000,000")
print("")

exceptions = client_enriched.filter(
    (col("sda_total") > 1000000) |
    (col("fca_total") > 10000000) |
    (col("combined_total") > 11000000)
)

initial_exceptions = exceptions.count()
print(f"⚠️  Found {initial_exceptions:,} clients exceeding limits ({(initial_exceptions/unique_clients*100):.2f}%)")
print("")

# Remove excluded clients (if exclusion list is available)
if excluded_count > 0 and excluded is not None:
    print("🔒 Applying exclusion filters...")
    final_exceptions = exceptions.join(
        excluded,
        exceptions.RESIDENT_ID_KEY == excluded.excluded_id,
        "left_anti"
    )
    exception_count = final_exceptions.count()
    filtered_out = initial_exceptions - exception_count
    print(f"   • Filtered out: {filtered_out:,} excluded clients")
else:
    print("🔒 Exclusion filtering: DISABLED")
    final_exceptions = exceptions
    exception_count = initial_exceptions
    filtered_out = 0

print(f"✅ Final exceptions: {exception_count:,}")
print("")

# Add violation flags
print("🏷️  Adding violation flags and calculating excess amounts...")
final_exceptions = final_exceptions.withColumn(
    "sda_violation", col("sda_total") > 1000000
).withColumn(
    "fca_violation", col("fca_total") > 10000000
).withColumn(
    "combined_violation", col("combined_total") > 11000000
)

# Calculate excess amounts
final_exceptions = final_exceptions.withColumn(
    "sda_excess", when(col("sda_violation"), col("sda_total") - 1000000).otherwise(0)
).withColumn(
    "fca_excess", when(col("fca_violation"), col("fca_total") - 10000000).otherwise(0)
).withColumn(
    "combined_excess", when(col("combined_violation"), col("combined_total") - 11000000).otherwise(0)
)

# Add risk flags based on THIRDPARTY patterns
print("🎯 Analyzing beneficiary patterns for structuring detection...")
final_exceptions = final_exceptions.withColumn(
    "high_beneficiary_count", col("unique_beneficiaries") > 10
).withColumn(
    "beneficiary_ratio", 
    when(col("transaction_count") > 0, 
         col("transactions_with_beneficiary") / col("transaction_count")
    ).otherwise(0)
)

structuring_suspects = final_exceptions.filter(col("high_beneficiary_count")).count()
print(f"   • Potential structuring cases (>10 beneficiaries): {structuring_suspects}")
print("")

# Show sample with new fields
print("📋 Sample enriched exceptions:")
final_exceptions.select(
    "RESIDENT_ID_KEY",
    "last_transaction_bank",
    "last_transaction_date",
    "client_age",
    "age_category",
    "sda_total", 
    "transaction_count",
    "unique_beneficiaries",
    "beneficiary_ratio"
).show(5, truncate=False)
print("")

# Write enriched exceptions
# Write enriched exceptions
from datetime import datetime
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output_path = f"s3://{BUCKET}/processed/exceptions/{RUN_ID}_{FILE_NAME}/"
print("💾 Writing enhanced exceptions to S3...")
print(f"📂 Destination: {output_path}")
print(f"📦 Format: Parquet (Snappy compression)")
print(f"📊 Records: {exception_count:,}")
print("")

# Write results with unique path per upload
final_exceptions.coalesce(1).write.parquet(
    output_path,
    compression='snappy'
)

print(f"✅ Saved successfully!")
print("")
job.commit()

# Show statistics
print("=" * 80)
print("📊 EXCEPTION ANALYSIS SUMMARY")
print("=" * 80)

avg_age = final_exceptions.agg({'client_age': 'avg'}).collect()[0][0]
avg_beneficiaries = final_exceptions.agg({'unique_beneficiaries': 'avg'}).collect()[0][0]
high_beneficiary_count = final_exceptions.filter(col('high_beneficiary_count')).count()

print(f"Total Exceptions: {exception_count:,}")
print(f"Unique Clients Analyzed: {unique_clients:,}")
print(f"Exception Rate: {(exception_count/unique_clients*100):.3f}%")
print("")

if avg_age is not None:
    print(f"Age Demographics:")
    print(f"  • Average age: {avg_age:.1f} years")
    age_dist = final_exceptions.groupBy("age_category").count().collect()
    for row in age_dist:
        print(f"  • {row['age_category']}: {row['count']:,}")
print("")

if avg_beneficiaries is not None:
    print(f"Beneficiary Analysis:")
    print(f"  • Average unique beneficiaries: {avg_beneficiaries:.1f}")
    print(f"  • Clients with >10 beneficiaries: {high_beneficiary_count}")
    print(f"  • Potential structuring cases: {(high_beneficiary_count/exception_count*100):.1f}%")
print("")

# Show bank distribution
print("Bank Distribution (by last transaction):")
final_exceptions.groupBy("last_transaction_bank").count().orderBy(col("count").desc()).show(10, truncate=False)

print("=" * 80)
print("✅ PHASE 3 COMPLETE - Enhanced exception detection successful!")
print("=" * 80)
print(f"📊 Output Summary:")
print(f"   • Input:  {transaction_count:,} transactions")
print(f"   • Clients: {unique_clients:,}")
print(f"   • Exceptions: {exception_count:,}")
print(f"   • Fields: 23 (including THIRDPARTY & age analysis)")
print(f"   • Location: {output_path}")
print("=" * 80)

# Auto-create Athena tables
print("")
print("🔧 Creating Athena tables...")
import boto3

athena = boto3.client('athena', region_name='eu-west-1')

# Table schema
table_schema = """(
  resident_id_key string,
  sda_total double,
  fca_total double,
  repatriation_total double,
  combined_total double,
  transaction_count bigint,
  beneficiary_count bigint,
  first_transaction_date string,
  last_transaction_date string,
  primary_bank_code string,
  primary_category string,
  thirdparty_sda double,
  thirdparty_fca double,
  thirdparty_repatriation double,
  thirdparty_transaction_count bigint,
  age_group string,
  risk_category string,
  exclusion_flag string,
  structuring_flag string,
  sda_violation_flag string,
  fca_violation_flag string,
  combined_violation_flag string,
  violation_reason string
)
STORED AS PARQUET"""

# 1. Create timestamped table (for history)
table_name = f"exceptions_{RUN_ID}_{FILE_NAME}".replace('-', '_').replace('.', '_').lower()
create_table_query = f"CREATE EXTERNAL TABLE IF NOT EXISTS finsurv_db.{table_name} {table_schema} LOCATION '{output_path}'"

try:
    athena.start_query_execution(
        QueryString=create_table_query,
        QueryExecutionContext={'Database': 'finsurv_db'},
        ResultConfiguration={'OutputLocation': f's3://{BUCKET}/athena-results/'}
    )
    print(f"✅ Timestamped table: finsurv_db.{table_name}")
except Exception as e:
    print(f"⚠️  Timestamped table failed: {str(e)}")

# 2. Create/update "latest" table (for QuickSight)
latest_path = f"s3://{BUCKET}/processed/exceptions/latest/"
drop_latest = "DROP TABLE IF EXISTS finsurv_db.exceptions_latest"
create_latest = f"CREATE EXTERNAL TABLE finsurv_db.exceptions_latest {table_schema} LOCATION '{latest_path}'"

try:
    # Drop old table
    athena.start_query_execution(
        QueryString=drop_latest,
        QueryExecutionContext={'Database': 'finsurv_db'},
        ResultConfiguration={'OutputLocation': f's3://{BUCKET}/athena-results/'}
    )
    import time
    time.sleep(2)
    
    # Create new table
    athena.start_query_execution(
        QueryString=create_latest,
        QueryExecutionContext={'Database': 'finsurv_db'},
        ResultConfiguration={'OutputLocation': f's3://{BUCKET}/athena-results/'}
    )
    
    # Copy data to latest location
    final_exceptions.coalesce(1).write.mode('overwrite').parquet(latest_path, compression='snappy')
    
    print(f"✅ Latest table: finsurv_db.exceptions_latest (always current)")
    print(f"📊 QuickSight users query: SELECT * FROM finsurv_db.exceptions_latest")
    
    # Send SNS notification
    try:
        sns = boto3.client('sns', region_name='eu-west-1')
        message = f"""
FinSurv Processing Complete ✅

File: {file_name}
Run ID: {run_id}
Exceptions Detected: {final_exception_count}
Filtered Out: {filtered_count if excluded_count > 0 else 0}

QuickSight Dataset: finsurv_db.latest
Status: Ready for analysis

Next Steps:
1. Open QuickSight: https://eu-west-1.quicksight.aws.amazon.com/
2. Refresh your dashboard
3. View updated exception data

Processed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}
"""
        sns.publish(
            TopicArn='arn:aws:sns:eu-west-1:863761415698:finsurv-processing-complete',
            Subject=f'FinSurv: {final_exception_count} exceptions detected - Ready for QuickSight',
            Message=message
        )
        print(f"📧 Email notification sent")
    except Exception as e:
        print(f"⚠️  Notification failed: {str(e)}")
        
except Exception as e:
    print(f"⚠️  Latest table failed: {str(e)}")

print("=" * 80)

job.commit()
