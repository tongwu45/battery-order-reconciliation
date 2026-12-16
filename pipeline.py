"""Replay four synthetic operational feeds into a point-in-time SQLite mart."""
import argparse
import csv
import json
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def rows(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))

def parse_850(path):
    """Read the included EA / buyer-part-number transaction-set subset."""
    result = []
    control = po = None
    count = 0
    for segment in path.read_text().split("~"):
        if not segment.strip():
            continue
        fields = segment.strip().split("*")
        tag = fields[0]
        count += 1
        if tag == "ST" and control is None and fields[1] == "850":
            control, count = fields[2], 1
        elif tag == "BEG" and control and not po:
            po = fields[3]
        elif tag == "PO1" and po and fields[3] == "EA" and fields[6] == "BP":
            result.append((po, fields[1], fields[7], int(fields[2])))
        elif tag == "SE" and po and fields[2] == control and int(fields[1]) == count:
            control = po = None
        else:
            raise ValueError(f"Unsupported or inconsistent segment: {segment}")
    if control:
        raise ValueError("Unclosed 850 transaction")
    return result

def events(records, id_field):
    seen = {}
    for row in records:
        key = row[id_field]
        value = (key,row["po"],row["line"],row["sku"],int(row["units"]),date.fromisoformat(row["day"]).isoformat())
        if key in seen and seen[key] != value:
            raise ValueError(f"Conflicting event ID {key}")
        seen[key] = value
    return list(seen.values())

def build(fixtures, output, cutoff):
    cutoff = date.fromisoformat(cutoff).isoformat()
    db = sqlite3.connect(output)
    try:
        db.executescript("""BEGIN IMMEDIATE;
        DROP VIEW IF EXISTS reconciliation;
        DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS edi;
        DROP TABLE IF EXISTS carrier; DROP TABLE IF EXISTS wms;
        CREATE TABLE orders(po TEXT,line TEXT,sku TEXT,ordered INTEGER CHECK(ordered>0),due TEXT,PRIMARY KEY(po,line));
        CREATE TABLE edi(po TEXT,line TEXT,sku TEXT,units INTEGER CHECK(units>0),PRIMARY KEY(po,line));""")
        for table in ("carrier","wms"):
            db.execute(f"CREATE TABLE {table}(id TEXT PRIMARY KEY, po TEXT,line TEXT, sku TEXT, units INTEGER CHECK(units>0),day TEXT)")
            db.execute(f"CREATE INDEX {table}_order ON {table}(po,line,sku,day)")
        for row in rows(fixtures/"erp.csv"):
            db.execute("INSERT INTO orders VALUES(?,?,?,?,?)",(row["po"],row["line"],row["sku"],int(row["ordered"]),date.fromisoformat(row["due"]).isoformat()))
        db.executemany("INSERT INTO edi VALUES(?,?,?,?)",parse_850(fixtures/"orders.edi"))
        db.executemany("INSERT INTO wms VALUES(?,?,?,?,?,?)",events(rows(fixtures/"wms.csv"),"receipt"))
        carrier = [json.loads(s) for s in (fixtures/"carrier.jsonl").read_text().splitlines() if s.strip()]
        db.executemany("INSERT INTO carrier VALUES(?,?,?,?,?,?)",events(carrier,"event"))
        # SQLite views require literals. cutoff is a validated ISO date.
        db.execute((ROOT/"mart.sql").read_text().replace(":cutoff",f"'{cutoff}'"))
        db.commit()
    finally:
        db.close()

def export(db, file, sql, params=()):
    cursor = db.execute(sql,params)
    with file.open("w",newline="") as out:
        writer = csv.writer(out)
        writer.writerow([d[0] for d in cursor.description])
        writer.writerows(cursor)

def run(fixtures, out, cutoff):
    out.mkdir(parents=True,exist_ok=True)
    path = out/"warehouse.sqlite"
    build(fixtures,path,cutoff)
    with sqlite3.connect(path) as db:
        export(db,out/"reconciliation.csv","SELECT * FROM reconciliation ORDER BY po,line")
        queries = []
        for table in ("edi","wms","carrier"):
            condition = "" if table == "edi" else " AND s.day <= ?"
            queries.append(f"SELECT '{table}' AS source,s.po,s.line,s.sku FROM {table} s LEFT JOIN orders o USING(po,line,sku) WHERE o.po IS NULL"+condition)
        export(db,out/"unmatched.csv"," UNION ALL ".join(queries)+" ORDER BY 1,2,3,4",(cutoff,cutoff))
        print(db.execute("SELECT count(*),count(on_time_in_full),sum(on_time_in_full) FROM reconciliation").fetchone(),"(order lines, due lines, on-time/in-full lines)")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixtures",type=Path,default=ROOT/"fixtures")
    parser.add_argument("--out",type=Path,default=ROOT/"build")
    parser.add_argument("--as-of",default="2026-11-10")
    args = parser.parse_args()
    run(args.fixtures,args.out,args.as_of)
