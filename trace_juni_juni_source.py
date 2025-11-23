"""
Trace: Where does "Juni Juni" come from in direct extraction?
"""
import sys
sys.path.insert(0, 'D:/Task 1')

from app import DirectInvoiceParser
import fitz

# Run direct extraction on ONE page
parser = DirectInvoiceParser()
doc = fitz.open('uploads/ups_invoices-1-100.pdf')

# Page 13 (index 12) has Juni shipments
page = doc[12]
text = page.get_text()

# Get shipments from this page
shipments = parser._extract_shipments_from_page(text, 12)

print("="*100)
print("TRACE: What does DirectInvoiceParser._extract_shipments_from_page return?")
print("="*100)

for i, shipment in enumerate(shipments[:3]):
    tracking = shipment.get('tracking_number', 'N/A')
    sender = shipment.get('sender_name', 'N/A')
    receiver = shipment.get('receiver_name', 'N/A')

    print(f"\nShipment {i+1}:")
    print(f"  Tracking: {tracking}")
    print(f"  Sender: '{sender}'")
    print(f"  Receiver: '{receiver}'")

    if 'Juni Juni' in str(sender):
        print(f"  [BUG] Sender has 'Juni Juni' - this is the source!")
    if 'Juni' in str(sender) and sender.count('Juni') == 1:
        print(f"  [OK] Sender has single 'Juni'")

doc.close()
