from pathlib import Path
import csv 
import json
import re
from collections import defaultdict
def clean_name(raw_name:str)->str|None:
    if raw_name:
          return " ".join(raw_name.split()).title()
    return None

def clean_code(raw_code:str)-> str:
    if raw_code:
        return raw_code.strip().upper() 
    return None

def parse_positive_cost(raw_cost:str)-> float:
    try:
       cost=float(raw_cost)
    except (ValueError,TypeError):
        return None
    if cost <=0:
        return None
    return cost

def load_policies(json_path:Path):
    try:
        with json_path.open(encoding='utf-8') as f:
                data=json.load(f)
    except FileNotFoundError as e:
        raise FileNotFoundError(f'File Not Found {json_path}') from e
    except json.JSONDecodeError as e:
        raise ValueError(f'Invaild Json at {json_path}') from e
    active_tiers={}
    for p in data['policies']:
        if p['active']:
            active_tiers[p['patient_id']]=p['tier']

    coverage_rates=data['coverage_rates']
    max_limit=data['max_claim_limit']
    return active_tiers,coverage_rates,max_limit

def extract_claims(raw_path:Path):
    data=[]
    try:
        for file in raw_path.glob("*.csv"):
            with file.open(newline="",encoding="utf-8") as f:
                clinic = re.sub(r"^clinic_|-v\d+$", "", file.stem)
                clinic = clinic.title()   
                for row in csv.DictReader(f):
                    row['clinic']=clinic
                    data.append(row)
    except FileNotFoundError as e:
        raise FileNotFoundError(f'File Not Found {raw_path}') from e
    return data
def transform_claims(raw_rows,active_tiers, coverage_rates,max_limit):
    approved,rejected=[],[]
    seen=set()
    for p in raw_rows:
        cost= parse_positive_cost(p['cost'])
        test_code=clean_code(p['test_code'])
        if p['patient_id'] not in active_tiers:
            rejected.append((p['claim_id'],p['clinic'],'uninsured or inactive policy'))
            continue
        elif cost is None:
            rejected.append((p['claim_id'],p['clinic'],'invalid or non-positive cost'))
            continue
        elif cost > max_limit:
            rejected.append((p['claim_id'],p['clinic'],f'exceeds max limit {max_limit}'))
            continue
        key=(p['patient_id'],test_code,p['date'])
        if key in seen:
            rejected.append((p['claim_id'],p['clinic'],'duplicate claim for same test and date'))
            continue
        seen.add(key)
        tier=active_tiers.get(p['patient_id'])
        rate=coverage_rates.get(tier)
        insurer_pays=round(cost*rate,2)
        patient_pays = round(cost- insurer_pays, 2)
        approved.append({'claim_id':p['claim_id'],'patient_id':p['patient_id'],'patient_name':clean_name(p['patient_name'])
                         ,'test_code':test_code,'cost':cost,'clinic':p['clinic'],'date':p['date'],'insurer_pays':insurer_pays,'patient_pays':patient_pays})

    return approved,rejected
def load_outputs(approved,rejected, out_dir: Path):
    total_approved=len(approved)
    total_rejected=len(rejected)
    unique_patients_served=len({row['patient_id'] for row in approved})
    unique_tests_performed={row['test_code'] for row in approved}
    insurer_payout_by_clinic=defaultdict(float)
    for row in approved:
        insurer_payout_by_clinic[row['clinic']]+=row['insurer_pays']
    total_insurer_payout=sum(insurer_payout_by_clinic.values())
    summary = {
    'total_approved': total_approved,
    'total_rejected': total_rejected,
    'unique_patients_served': unique_patients_served,
    'unique_tests_performed': sorted(unique_tests_performed),
    'insurer_payout_by_clinic': {c: round(v, 2) for c, v in insurer_payout_by_clinic.items()},
    'total_insurer_payout': round(total_insurer_payout, 2),
}
    out_dir.mkdir(parents=True,exist_ok=True)
    approved_path=out_dir / 'approved_claims.csv'
    with approved_path.open('w',newline="",encoding='utf-8') as f:
        if approved:
            writer=csv.DictWriter(f,fieldnames=approved[0].keys())
            writer.writeheader()
            writer.writerows(approved)
    rejected_path=out_dir / 'rejected_claims.csv'
    with rejected_path.open('w',newline="",encoding='utf-8') as f:
        if rejected:
            writer=csv.writer(f)
            writer.writerow(['claim_id','clinic','reason'])
            writer.writerows(rejected)
    summary_path=out_dir / 'clinic_summary.json'
    with summary_path.open('w',encoding='utf-8') as f:
        json.dump(summary,f,indent=2)
    return summary
def run_pipeline(base_dir: Path):
    raw_path = base_dir / 'data' / 'raw'
    json_path = raw_path / 'insurance_policies.json'
    output_path = base_dir / 'output'
    active_tiers, coverage_rates, max_limit = load_policies(json_path)
    data = extract_claims(raw_path)
    approved, rejected = transform_claims(data, active_tiers, coverage_rates, max_limit)
    return load_outputs(approved, rejected, output_path)
def main():
    run_pipeline(Path("."))
if __name__ == "__main__":
    main()
assert clean_name("  ahmed   hassan ") == "Ahmed Hassan"
assert clean_code(" cbc ") == "CBC"
assert parse_positive_cost("250.50") == 250.5
assert parse_positive_cost("-10") is None
assert parse_positive_cost("abc") is None
summary = run_pipeline(Path("."))
assert summary["total_approved"] == 23
assert summary["total_rejected"] == 17
assert summary["total_insurer_payout"] == 9733.0
print("All ETL pipeline tests passed!")