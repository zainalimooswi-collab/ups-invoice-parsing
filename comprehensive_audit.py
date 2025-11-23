"""
Comprehensive audit of UPS invoice parser accuracy
Compares extracted data against PDF source for all fields
"""
from openpyxl import load_workbook
import fitz
import re

def extract_shipment_from_pdf(pdf_path, tracking_number):
    """Extract complete shipment data from PDF for a specific tracking number"""
    doc = fitz.open(pdf_path)

    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()

        if tracking_number in text:
            # Find the shipment block
            lines = text.split('\n')
            shipment_data = {
                'tracking': tracking_number,
                'date': None,
                'service': None,
                'zip': None,
                'zone': None,
                'weight': None,
                'published': None,
                'incentive': None,
                'billed': None,
                'customer_weight': None,
                'fuel_published': None,
                'fuel_incentive': None,
                'fuel_billed': None,
                'residential_published': None,
                'residential_incentive': None,
                'residential_billed': None,
                'sender_name': None,
                'sender_address': None,
                'receiver_name': None,
                'receiver_address': None,
                'first_ref': None,
                'second_ref': None,
                'user_id': None,
                'dimensions': None,
                'total_published': None,
                'total_incentive': None,
                'total_billed': None
            }

            # Extract main line data
            main_pattern = rf'(\d{{2}}/\d{{2}})\s+{re.escape(tracking_number)}\s+([\w\s]+?)\s+(\d{{5}})\s+(\d{{1,4}})\s+(\d+)\s+([\d,]+\.\d{{2}})\s+(-?[\d,]+\.\d{{2}})\s+([\d,]+\.\d{{2}})'
            main_match = re.search(main_pattern, text)
            if main_match:
                shipment_data['date'] = main_match.group(1)
                shipment_data['service'] = main_match.group(2).strip()
                shipment_data['zip'] = main_match.group(3)
                shipment_data['zone'] = main_match.group(4)
                shipment_data['weight'] = main_match.group(5)
                shipment_data['published'] = main_match.group(6)
                shipment_data['incentive'] = main_match.group(7)
                shipment_data['billed'] = main_match.group(8)

            # Extract Customer Weight
            cw_match = re.search(r'Customer Weight\s+([\d.]+)', text)
            if cw_match:
                shipment_data['customer_weight'] = cw_match.group(1)

            # Extract Fuel Surcharge
            fuel_match = re.search(r'Fuel Surcharge\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})', text)
            if fuel_match:
                shipment_data['fuel_published'] = fuel_match.group(1)
                shipment_data['fuel_incentive'] = fuel_match.group(2)
                shipment_data['fuel_billed'] = fuel_match.group(3)

            # Extract Residential Surcharge
            res_match = re.search(r'Residential(?:\s+Surcharge)?\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})', text)
            if res_match:
                shipment_data['residential_published'] = res_match.group(1)
                shipment_data['residential_incentive'] = res_match.group(2)
                shipment_data['residential_billed'] = res_match.group(3)

            # Extract Total
            total_match = re.search(r'Total\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})', text)
            if total_match:
                shipment_data['total_published'] = total_match.group(1)
                shipment_data['total_incentive'] = total_match.group(2)
                shipment_data['total_billed'] = total_match.group(3)

            # Extract Sender
            sender_match = re.search(r'Sender\s*:\s*([A-Za-z\s]+)', text)
            if sender_match:
                shipment_data['sender_name'] = sender_match.group(1).strip()

            # Extract Receiver
            receiver_match = re.search(r'Receiver:\s*([A-Z][A-Za-z\s]+)', text)
            if receiver_match:
                shipment_data['receiver_name'] = receiver_match.group(1).strip()

            # Extract References
            ref1_match = re.search(r'1st ref:\s*(\d+)', text)
            if ref1_match:
                shipment_data['first_ref'] = ref1_match.group(1)

            ref2_match = re.search(r'2nd ref:\s*(\d+)', text)
            if ref2_match:
                shipment_data['second_ref'] = ref2_match.group(1)

            userid_match = re.search(r'UserID:\s*([A-Za-z0-9\-]+)', text)
            if userid_match:
                shipment_data['user_id'] = userid_match.group(1)

            # Extract Dimensions
            dim_match = re.search(r'Dimensions\s*=\s*([^\n]+)', text)
            if dim_match:
                shipment_data['dimensions'] = dim_match.group(1).strip()

            doc.close()
            return shipment_data

    doc.close()
    return None

# Load Excel
wb = load_workbook('outputs/ups_invoice_CORRECTED.xlsx')
ws = wb.active

headers = [cell.value for cell in ws[1]]

print("="*120)
print("COMPREHENSIVE AUDIT: Comparing Excel Data vs PDF Source")
print("="*120)

# Analyze first 5 shipments in detail
shipment_count = 0
issues_found = []

for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
    row_type = row[headers.index('ROW_TYPE')]

    if row_type and 'Shipment' in str(row_type):
        shipment_count += 1
        if shipment_count > 5:
            break

        tracking = row[headers.index('tracking_number')]

        print(f"\n{'='*120}")
        print(f"SHIPMENT #{shipment_count}: {tracking}")
        print('='*120)

        # Get PDF data
        pdf_data = extract_shipment_from_pdf('uploads/ups_invoices-1-100.pdf', tracking)

        if not pdf_data:
            print(f"  WARNING: Tracking {tracking} not found in PDF!")
            continue

        # Compare each field
        fields_to_check = [
            ('shipment_date', 'date', 'Date'),
            ('service_type', 'service', 'Service Type'),
            ('destination_zip', 'zip', 'Destination ZIP'),
            ('zone', 'zone', 'Zone'),
            ('weight', 'weight', 'Weight'),
            ('published_charge', 'published', 'Published Charge'),
            ('incentive_credit', 'incentive', 'Incentive Credit'),
            ('billed_charge', 'billed', 'Billed Charge'),
            ('customer_weight', 'customer_weight', 'Customer Weight'),
            ('fuel_surcharge_published', 'fuel_published', 'Fuel Surcharge Published'),
            ('fuel_surcharge_incentive', 'fuel_incentive', 'Fuel Surcharge Incentive'),
            ('fuel_surcharge_billed', 'fuel_billed', 'Fuel Surcharge Billed'),
            ('residential_surcharge_published', 'residential_published', 'Residential Surcharge Published'),
            ('residential_surcharge_incentive', 'residential_incentive', 'Residential Surcharge Incentive'),
            ('residential_surcharge_billed', 'residential_billed', 'Residential Surcharge Billed'),
            ('sender_name', 'sender_name', 'Sender Name'),
            ('receiver_name', 'receiver_name', 'Receiver Name'),
            ('first_reference', 'first_ref', 'First Reference'),
            ('second_reference', 'second_ref', 'Second Reference'),
            ('user_id', 'user_id', 'User ID'),
            ('dimensions', 'dimensions', 'Dimensions'),
            ('line_total_published', 'total_published', 'Total Published'),
            ('line_total_incentive', 'total_incentive', 'Total Incentive'),
            ('line_total_billed', 'total_billed', 'Total Billed')
        ]

        for excel_field, pdf_field, display_name in fields_to_check:
            try:
                excel_val = row[headers.index(excel_field)] if excel_field in headers else None
                pdf_val = pdf_data[pdf_field]

                # Normalize values for comparison
                excel_str = str(excel_val).strip() if excel_val not in [None, ''] else None
                pdf_str = str(pdf_val).strip() if pdf_val not in [None, ''] else None

                # Clean currency values
                if excel_str and '$' in excel_str:
                    excel_str = excel_str.replace('$', '').replace(',', '').strip()
                if pdf_str:
                    pdf_str = pdf_str.replace(',', '').strip()

                # Compare
                status = "?"
                if excel_str is None and pdf_str is None:
                    status = "BOTH EMPTY"
                elif excel_str is None:
                    status = "MISSING IN EXCEL"
                    issues_found.append({
                        'tracking': tracking,
                        'field': display_name,
                        'issue': 'missing',
                        'pdf_value': pdf_str
                    })
                elif pdf_str is None:
                    status = "NOT IN PDF"
                elif excel_str == pdf_str or (excel_str and pdf_str and excel_str in pdf_str):
                    status = "OK"
                else:
                    status = "MISMATCH"
                    issues_found.append({
                        'tracking': tracking,
                        'field': display_name,
                        'issue': 'mismatch',
                        'excel_value': excel_str,
                        'pdf_value': pdf_str
                    })

                # Print with color coding
                if status in ["OK", "BOTH EMPTY"]:
                    print(f"  [OK] {display_name:<30}: Excel={excel_str}, PDF={pdf_str}")
                elif status == "MISSING IN EXCEL":
                    print(f"  [MISSING] {display_name:<30}: Excel=NONE, PDF={pdf_str}")
                elif status == "MISMATCH":
                    print(f"  [FAIL] {display_name:<30}: Excel={excel_str}, PDF={pdf_str}")
                else:
                    print(f"  [INFO] {display_name:<30}: {status}")

            except Exception as e:
                print(f"  [ERROR] {display_name}: {str(e)}")

wb.close()

print(f"\n\n{'='*120}")
print(f"SUMMARY OF ISSUES FOUND")
print('='*120)

if not issues_found:
    print("\n  No issues found! All fields match perfectly.")
else:
    print(f"\n  Total Issues: {len(issues_found)}")

    # Group by issue type
    missing_count = len([i for i in issues_found if i['issue'] == 'missing'])
    mismatch_count = len([i for i in issues_found if i['issue'] == 'mismatch'])

    print(f"  - Missing fields: {missing_count}")
    print(f"  - Mismatched values: {mismatch_count}")

    print("\n  Top Issues:")
    issue_types = {}
    for issue in issues_found:
        field = issue['field']
        if field not in issue_types:
            issue_types[field] = 0
        issue_types[field] += 1

    for field, count in sorted(issue_types.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"    - {field}: {count} occurrences")

print('='*120)
