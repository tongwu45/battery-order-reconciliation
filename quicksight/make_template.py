"""Generate a CloudFormation template for one S3 data source, SPICE dataset and dashboard."""
import json
from pathlib import Path

ref = lambda name: {"Ref":name}
arn = lambda name: {"Fn::GetAtt":[name,"Arn"]}
sub = lambda value: {"Fn::Sub":value}
columns = "po line sku ordered due edi_units received delivered edi_status on_time_in_full delivery_receipt_variance".split()
numbers = "ordered edi_units received delivered on_time_in_full delivery_receipt_variance".split()
def column(name):
    return {"DataSetIdentifier":"orders","ColumnName":name}
def measure(name,aggregation):
    return {"NumericalMeasureField":{"FieldId":name,"Column":column(name),"AggregationFunction":{"SimpleNumericalAggregation":aggregation}}}
def title(s):
    return {"Visibility":"VISIBLE","FormatText":{"PlainText":s}}
def kpi(id_,caption,field):
    return {"KPIVisual":{"VisualId":id_,"Title":title(caption),"ChartConfiguration":{"FieldWells":{"Values":[field]}}}}
def resource(kind,**props):
    return {"Type":"AWS::QuickSight::"+kind,"Properties":{"AwsAccountId":ref("AWS::AccountId"),**props}}
source = resource("DataSource",DataSourceId=sub("${AWS::StackName}-s3"),Name="Battery order feed",Type="S3",
    DataSourceParameters={"S3Parameters":{"ManifestFileLocation":{"Bucket":ref("Bucket"),"Key":ref("ManifestKey")}}})
dataset = resource("DataSet",DataSetId=sub("${AWS::StackName}-orders"),Name="Purchase order reconciliation",ImportMode="SPICE",
    PhysicalTableMap={"raw":{"S3Source":{"DataSourceArn":arn("Source"),"UploadSettings":{"Format":"CSV","StartFromRow":1,"ContainsHeader":True,"Delimiter":","},"InputColumns":[{"Name":c,"Type":"STRING"} for c in columns]}}},
    LogicalTableMap={"typed":{"Alias":"orders","Source":{"PhysicalTableId":"raw"},"DataTransforms":[{"CastColumnTypeOperation":{"ColumnName":n,"NewColumnType":"INTEGER"}} for n in numbers]}})
visuals = [kpi("otif","Share of due lines received on time and in full (0–1)",measure("on_time_in_full","AVERAGE")),
           kpi("variance","Net delivered units less warehouse receipts",measure("delivery_receipt_variance","SUM"))]
fields = [{"UnaggregatedField":{"FieldId":c,"Column":column(c)}} for c in columns]
visuals.append({"TableVisual":{"VisualId":"detail","Title":title("Order-line reconciliation"),"ChartConfiguration":{"FieldWells":{"TableUnaggregatedFieldWells":{"Values":fields}}}}})
elements = [{"ElementId":i,"ElementType":"VISUAL","ColumnIndex":x,"ColumnSpan":w,"RowIndex":y,"RowSpan":h} for i,x,w,y,h in [("otif",0,18,0,5),("variance",18,18,0,5),("detail",0,36,5,14)]]
dashboard = resource("Dashboard",DashboardId=sub("${AWS::StackName}-dashboard"),Name="Battery inbound operations",
    Definition={"DataSetIdentifierDeclarations":[{"Identifier":"orders","DataSetArn":arn("Dataset")}],
    "Sheets":[{"SheetId":"operations","Name":"Inbound operations","Visuals":visuals,"Layouts":[{"Configuration":{"GridLayout":{"Elements":elements}}}]}]},
    Permissions=[{"Principal":ref("ViewerArn"),"Actions":["quicksight:DescribeDashboard","quicksight:ListDashboardVersions","quicksight:QueryDashboard"]}])
template={"AWSTemplateFormatVersion":"2010-09-09","Parameters":{p:{"Type":"String"} for p in ["Bucket","ManifestKey","ViewerArn"]},"Resources":{"Source":source,"Dataset":dataset,"Dashboard":dashboard}}
if __name__ == "__main__":
    Path(__file__).with_name("stack.json").write_text(json.dumps(template,indent=2)+"\n")
