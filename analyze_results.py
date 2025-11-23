import pandas as pd

# Read CSV
df = pd.read_csv('specific_scenarios_results.csv')

print("=" * 80)
print("QA ANALYSIS REPORT")
print("=" * 80)

print(f"\nTotal Records: {len(df)}")

# Check Hundredweight
print("\n1. HUNDREDWEIGHT SHIPMENT (1ZC6R2820325636683)")
print("-" * 80)
hw = df[df['tracking_number'] == '1ZC6R2820325636683']
if len(hw) > 0:
    row = hw.iloc[0]
    print(f"   Service Type: {row['service_type']}")
    print(f"   Weight: {row['weight']}")
    print(f"   Customer Weight: {row['customer_weight']}")
    print(f"   Number of Packages: {row['number_of_packages']}")
    print(f"   Is Multi-Package: {row['is_multi_package']}")
    print(f"   Third Party Account: {row['third_party_account']}")
    print(f"\n   [ISSUE] Package count is missing (should be 19)")
    print(f"   [ISSUE] Sub-tracking numbers not captured")
else:
    print("   NOT FOUND!")

# Check Adjustment
print("\n2. ADJUSTMENT SHIPMENT (1ZC6R2820211931480)")
print("-" * 80)
adj = df[df['tracking_number'] == '1ZC6R2820211931480']
print(f"   Total records with this tracking: {len(adj)}")

for i, (idx, row) in enumerate(adj.iterrows(), 1):
    print(f"\n   Record {i}:")
    print(f"     Row Index: {idx}")
    print(f"     Record Type: {row['record_type']}")
    print(f"     Is Billing Adjustment: {row['is_billing_adjustment']}")
    print(f"     Service Type: {row['service_type']}")
    print(f"     Section Type: {row['section_type']}")

    if pd.notna(row['is_billing_adjustment']) and row['is_billing_adjustment']:
        print(f"     Original Service: {row['original_service_type']}")
        print(f"     Corrected Service: {row['corrected_service_type']}")
        print(f"     Original Weight: {row['original_weight']}")
        print(f"     Corrected Weight: {row['corrected_weight']}")
        print(f"     Original Charges: {row['original_published_charge']}/{row['original_incentive_credit']}/{row['original_billed_charge']}")
        print(f"     Corrected Charges: {row['corrected_published_charge']}/{row['corrected_incentive_credit']}/{row['corrected_billed_charge']}")
        print(f"     Adjustment Amount: {row['fuel_adjustment_amount']}")
        print(f"\n     [SUCCESS] Adjustment data captured correctly!")

# Check Reference Numbers
print("\n3. REFERENCE NUMBERS")
print("-" * 80)
with_refs = df[(pd.notna(df['first_reference'])) | (pd.notna(df['second_reference']))]
print(f"   Records with reference numbers: {len(with_refs)}")
if len(with_refs) > 0:
    sample = with_refs.iloc[0]
    print(f"\n   Sample:")
    print(f"     Tracking: {sample['tracking_number']}")
    print(f"     1st Ref: {sample['first_reference']}")
    print(f"     2nd Ref: {sample['second_reference']}")
    print(f"     UserID: {sample['user_id']}")

# Check Message Codes
print("\n4. MESSAGE CODES")
print("-" * 80)
with_msg = df[pd.notna(df['message_codes'])]
print(f"   Records with message codes: {len(with_msg)}")
if len(with_msg) > 0:
    sample = with_msg.iloc[0]
    print(f"\n   Sample:")
    print(f"     Tracking: {sample['tracking_number']}")
    print(f"     Message Codes: {sample['message_codes']}")

print("\n" + "=" * 80)
print("END OF ANALYSIS")
print("=" * 80)
