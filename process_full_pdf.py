"""
Process the full PDF and generate corrected Excel output
"""
import os
import uuid
from text_extractor import PDFTextExtractor
from invoice_parser import InvoiceParser
from matrix_processor import UPSMatrixProcessor
from app import DirectInvoiceParser, merge_direct_fields_with_matrix, create_enhanced_matrix_excel

pdf_path = 'uploads/ups_invoices-1-100.pdf'
output_path = 'outputs/ups_invoice_CORRECTED.xlsx'

print("="*100)
print("PROCESSING FULL PDF WITH CORRECTED ZIP CODE EXTRACTION")
print("="*100)

# Step 1: Matrix-based extraction
extractor = PDFTextExtractor(pdf_path)
parser = InvoiceParser()
matrix_processor = UPSMatrixProcessor()

invoice_groups = extractor.extract_invoice_groups()
print(f"\nFound {len(invoice_groups)} invoice groups")

all_shipments = []
for group_idx, group in enumerate(invoice_groups):
    invoice_header = group.get('invoice_header', {})
    invoice_number = invoice_header.get('invoice_number', f'Invoice_{group_idx + 1}')

    print(f"\nProcessing invoice group {group_idx + 1}/{len(invoice_groups)}: {invoice_number}")

    for page_num in group['pages']:
        if extractor.is_empty_page(page_num):
            continue

        image, words, boxes = extractor.extract_page_data(page_num)
        page_shipments = parser.parse_invoice(image, words, boxes)

        if page_shipments:
            for shipment in page_shipments:
                shipment['page_number'] = page_num + 1
                shipment['invoice_group'] = group_idx + 1

                # Add invoice header data
                for key, value in invoice_header.items():
                    if not shipment.get(key) and value:
                        shipment[key] = value

                # Ensure invoice number is set
                if not shipment.get('invoice_number'):
                    shipment['invoice_number'] = invoice_number

                all_shipments.append(shipment)

    print(f"  Completed: {len([s for s in all_shipments if s.get('invoice_number') == invoice_number])} shipments found")

extractor.close()

print(f"\n{'='*100}")
print(f"Matrix extraction completed: {len(all_shipments)} total shipments")
print('='*100)

# Step 2: Direct extraction
print("\nRunning direct field extraction...")
direct_parser = DirectInvoiceParser()
direct_extracted_data = direct_parser.extract_direct_fields(pdf_path)
print(f"Direct extraction found {len(direct_extracted_data)} shipments")

# Step 3: Merge
print("\nMerging direct fields with matrix data...")
merged_shipments = merge_direct_fields_with_matrix(all_shipments, direct_extracted_data)

# Step 4: Generate Excel
print(f"\nGenerating Excel file: {output_path}")
create_enhanced_matrix_excel(merged_shipments, output_path)

print(f"\n{'='*100}")
print(f"SUCCESS! Excel file generated: {output_path}")
print(f"Total shipments: {len(merged_shipments)}")
print('='*100)

# Verify a few destination ZIPs
print("\nVerifying destination ZIP codes (first 10 shipments):")
print("-"*100)
for i, shipment in enumerate(merged_shipments[:10]):
    tracking = shipment.get('tracking_number', 'N/A')
    dest_zip = shipment.get('destination_zip', 'N/A')
    print(f"{i+1}. Tracking: {tracking:<20} | Dest ZIP: {dest_zip:<10}")

print("\nDone!")
