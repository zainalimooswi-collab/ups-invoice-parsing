import fitz  # PyMuPDF
import re

# Open the PDF
doc = fitz.open('uploads/ups_invoices-1-100.pdf')

# Search all pages for tracking numbers
print("Searching all pages for tracking numbers...")
for page_idx in range(min(20, len(doc))):
    page = doc[page_idx]
    text = page.get_text()

    # Search for tracking numbers
    matches = re.findall(r'1Z[A-Z0-9]{16}', text)

    if matches:
        print(f"\n{'='*100}")
        print(f"PAGE {page_idx + 1} - Found {len(matches)} tracking numbers")
        print('='*100)

        # Print first 2000 chars of this page
        print(text[:2000])
        break

doc.close()
