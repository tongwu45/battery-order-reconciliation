# Battery purchase-order reconciliation
A reproducible portfolio prototype for an inbound battery operations team. Four synthetic feeds answer two questions: which PO lines need investigation, and what share arrived on time and in full?

## Run locally
Requires Python 3.9+ and its standard library. From this directory:
```sh
python pipeline.py --as-of 2026-11-10
python -m unittest discover -s tests -v
```
Open build/reconciliation.csv for order-line detail, build/unmatched.csv for unmatched keys, or query the reconciliation view in build/warehouse.sqlite. The examples directory contains the default snapshot.

## From source to decision
| Feed | Grain | Use |
| --- | --- | --- |
| ERP purchase-order CSV | PO + line | Authoritative SKU, expected units and contractual due date |
| EDI X12 850 sample | PO1 line inside one ST/SE transaction | Check that transmitted SKU and quantity match the ERP order |
| WMS receipts CSV | Receipt event | Sum split receipts and flag receipts without an ERP match |
| 3PL proof-of-delivery JSONL | Delivery event allocated to a PO line | Compare carrier-delivered units with warehouse receipts |

All four feeds use normalized PO/line/SKU keys. The EDI adapter accepts the documented fixture subset (850 transaction sets, EA units, BP item identifiers); full partner envelopes, 856 ASNs, authentication and live APIs would require additional adapters. ERP and EDI are static baseline extracts. The cutoff filters dated receipt and carrier events. Duplicate event IDs with identical contents collapse; conflicting events abort the warehouse refresh. Each source aggregates before joining, preventing split deliveries and receipts from multiplying each other.

## Acceptance criteria and sample results
* Operations sees PO100 line 2 short by two units against the carrier record. Investigate the receiving discrepancy before escalating to the supplier.
* Procurement sees PO102 line 1 transmitted for 10 units against an ERP order for 8. PO104 has no EDI line. An unknown WMS order (PO999) is preserved for investigation.
* The executive metric uses due order lines as its denominator. At the November 10 cutoff, two of five due lines received their full quantity by the promised day (40%). A sixth line is not due and is excluded. This is a receiving-based line metric; it does not measure supplier dispatch performance.
* The dashboard's net variance can offset positive and negative gaps. Review line detail for individual exceptions.

## Architecture and operating decisions
One transactional full refresh favors deterministic replay and simple correction of late events for small daily extracts. Indexed joins and source-level aggregation bound intermediate row counts. A failed warehouse transaction preserves the previous snapshot. CSV files are written after commit; rerun export after any interruption. For a production rollout, benchmark batch size and freshness with receiving and finance teams before choosing incremental loads, partitioned object storage, event watermarks or orchestration. No production throughput or cost savings are claimed.

## Amazon QuickSight
quicksight/stack.json defines an S3 manifest data source, typed SPICE dataset, two executive KPIs and a line-level table. The local pipeline and tests require no AWS account. Cloud deployment is optional and has not been verified in a live account.

In an existing AWS account with QuickSight enabled, authorize the QuickSight service role to read your S3 bucket and grant the deploying identity permission to manage QuickSight resources. Use a QuickSight user/group ARN from the deployment region for VIEWER_ARN. Set BUCKET, VIEWER_ARN and AWS_REGION for your account before running:
```sh
aws s3 cp build/reconciliation.csv "s3://${BUCKET}/battery/orders.csv"
python -c 'import json,os; print(json.dumps({"fileLocations":[{"URIs":["s3://"+os.environ["BUCKET"]+"/battery/orders.csv"]}],"globalUploadSettings":{"format":"CSV","containsHeader":"true"}}))' > build/manifest.json
aws s3 cp build/manifest.json "s3://${BUCKET}/battery/manifest.json"
aws cloudformation deploy --stack-name battery-orders-demo --template-file quicksight/stack.json --parameter-overrides Bucket="$BUCKET" ManifestKey=battery/manifest.json ViewerArn="$VIEWER_ARN" --region "$AWS_REGION"
```
Export the environment variables for the Python manifest command. Check SPICE ingestion status and compare the dashboard to the example CSV after deployment. After subsequent S3 uploads, trigger a new SPICE ingestion. The template does not provision a refresh schedule. Delete the demo stack and its two S3 objects after use if no longer needed.
