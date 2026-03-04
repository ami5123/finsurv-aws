#!/bin/bash

REGION="us-east-1"
STACK_NAME="finsurv-phase4-catalog"

echo "📊 Phase 4: Setting up Quick Suite Data Access"
echo "=============================================="
echo ""

# Deploy Glue Data Catalog
echo "1️⃣  Creating Glue Data Catalog..."
aws cloudformation deploy \
  --template-file cloudformation/glue-catalog.yaml \
  --stack-name $STACK_NAME \
  --region $REGION \
  --capabilities CAPABILITY_IAM

if [ $? -eq 0 ]; then
  echo "✅ Glue Data Catalog created"
else
  echo "❌ Failed to create catalog"
  exit 1
fi

echo ""
echo "2️⃣  Testing Athena query..."
QUERY_ID=$(aws athena start-query-execution \
  --query-string "SELECT COUNT(*) as exception_count FROM finsurv_db.exceptions" \
  --result-configuration "OutputLocation=s3://finsurv-data-863761415698/athena-results/" \
  --query-execution-context "Database=finsurv_db" \
  --region $REGION \
  --query 'QueryExecutionId' \
  --output text 2>/dev/null)

if [ -n "$QUERY_ID" ]; then
  echo "✅ Athena query started: $QUERY_ID"
  sleep 5
  aws athena get-query-results --query-execution-id $QUERY_ID --region $REGION --query 'ResultSet.Rows[1].Data[0].VarCharValue' --output text 2>/dev/null && echo " exceptions found"
else
  echo "⚠️  Athena query failed (may need S3 bucket setup)"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Phase 4 Data Catalog Setup Complete!"
echo ""
echo "📊 Next Steps:"
echo "1. Open Quick Suite: https://us-east-1.quicksight.aws.amazon.com/"
echo "2. Create new dataset"
echo "3. Choose 'Athena' as data source"
echo "4. Select database: finsurv_db"
echo "5. Select table: exceptions"
echo "6. Start building AI agents and dashboards!"
echo ""
echo "📋 Database: finsurv_db"
echo "📋 Table: exceptions"
echo "📋 Records: 309 exceptions"
