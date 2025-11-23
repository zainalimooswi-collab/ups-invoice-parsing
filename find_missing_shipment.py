"""
Find the missing shipment(s) in Excel that exist in PDF
"""
import fitz
import re
from openpyxl import load_workbook

# Get all tracking numbers from PDF
doc = fitz.open('uploads/ups_invoices-1-100.pdf')
pdf_trackings = set()

for page_num in range(len(doc)):
    page = doc[page_num]
    text = page.get_text()

    # Find all tracking numbers
    tracking_matches = re.findall(r'1Z[A-Z0-9]{16}', text)
    for tracking in tracking_matches:
        pdf_trackings.add(tracking)

doc.close()

# Get all tracking numbers from Excel
wb = load_workbook('outputs/ups_invoice_CORRECTED.xlsx')
ws = wb.active

headers = [cell.value for cell in ws[1]]
tracking_idx = headers.index('tracking_number')
row_type_idx = headers.index('ROW_TYPE')

excel_trackings = set()
for row in ws.iter_rows(min_row=2, values_only=True):
    if row[row_type_idx] and 'Shipment' in str(row[row_type_idx]):
        tracking = row[tracking_idx]
        if tracking:
            excel_trackings.add(tracking)

wb.close()

# Find missing
missing = pdf_trackings - excel_trackings

print(f"PDF has {len(pdf_trackings)} unique tracking numbers")
print(f"Excel has {len(excel_trackings)} unique tracking numbers")
print(f"\nMissing in Excel: {len(missing)} shipments")

if missing:
    print("\nMissing tracking numbers:")
    for tracking in sorted(missing):
        # Find which page it's on
        doc = fitz.open('uploads/ups_invoices-1-100.pdf')
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            if tracking in text:
                # Get some context
                lines = text.split('\n')
                for i, line in enumerate(lines):
                    if tracking in line:
                        print(f"\n  {tracking} (Page {page_num + 1})")
                        # Print a few lines around it
                        for j in range(max(0, i-2), min(len(lines), i+5)):
                            print(f"    {lines[j]}")
                        break
                break
        doc.close()
