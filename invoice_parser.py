"""
ENHANCED Invoice Parser - Captures ALL shipments including billing adjustments, multi-package, and API
"""

import re
from typing import List, Dict, Optional, Tuple
from datetime import datetime
from PIL import Image
from matrix_processor import UPSMatrixProcessor

class InvoiceParser:
    def __init__(self):
        """Initialize UPS Invoice Matrix Parser with enhanced accuracy"""
        self.matrix_processor = UPSMatrixProcessor()
        
    def is_invoice_page(self, words: List[str]) -> bool:
        """Check if page contains invoice data"""
        # Filter out None values from words
        valid_words = [w for w in words if w is not None]
        text_lower = ' '.join(valid_words).lower()
        indicators = [
            'delivery service invoice', 
            'tracking number', 
            'account number',
            '1z',
            'published charge',
            'incentive credit',
            'billed charge'
        ]
        return any(indicator in text_lower for indicator in indicators)

    def parse_invoice(self, image: Image.Image, words: List[str], boxes: List[List[int]]) -> List[Dict[str, str]]:
        """
        Parse invoice data using enhanced matrix-based extraction
        Handles both regular shipments AND billing adjustments
        """
        if not self.is_invoice_page(words):
            return []
        
        try:
            text_with_coords = self._create_spatial_text(words, boxes)
            full_text = ' '.join(words)
            
            print(f"DEBUG: Processing text of length {len(full_text)}")
            print(f"DEBUG: First 500 chars: {full_text[:500]}")
            
            invoice_data = self._extract_invoice_level_data(full_text)
            print(f"DEBUG: Invoice data extracted: {invoice_data}")
            
            # CRITICAL: Detect sections first
            sections = self._split_invoice_into_sections(full_text)
            print(f"DEBUG: Found {len(sections)} sections")
            
            result_list = []
            
            # Process each section
            for section_idx, section in enumerate(sections):
                print(f"\n=== Processing Section {section_idx + 1}: {section['section_type']} ===")

                # CRITICAL FIX: Extract section-level date for API sections
                # In API sections, one date often applies to multiple shipments
                section_date = None
                if section['is_api']:
                    date_match = re.search(r'(\d{2}/\d{2})', section['text'])
                    if date_match:
                        section_date = date_match.group(1)
                        print(f"DEBUG: Section-level date found: {section_date}")

                # Create section-specific invoice data with section date if found
                section_invoice_data = invoice_data.copy()
                if section_date:
                    section_invoice_data['section_date'] = section_date

                # Split section into shipment matrices
                shipment_matrices = self._split_into_robust_shipment_matrices(
                    section['text'],
                    text_with_coords,
                    is_adjustment_section=section['is_adjustment'],
                    is_api_section=section['is_api']
                )

                print(f"DEBUG: Found {len(shipment_matrices)} shipment matrices in section")

                for i, matrix in enumerate(shipment_matrices):
                    print(f"\nDEBUG: Processing matrix {i+1} in section {section_idx + 1}:")
                    print(f"Matrix text preview: {matrix['matrix_text'][:200]}...")

                    shipment_data = self.matrix_processor.process_shipment_matrix(
                        matrix['matrix_text'],
                        section_invoice_data,
                        matrix.get('coordinate_data', {}),
                        matrix['is_adjustment_section']
                    )
                    
                    if shipment_data and shipment_data.get('tracking_number'):
                        shipment_data['matrix_index'] = i + 1
                        shipment_data['section_type'] = section['section_type']
                        shipment_data['processing_type'] = 'Matrix-Based'

                        # QA CHECK: Track duplicates in result_list
                        tracking_num = shipment_data.get('tracking_number')
                        existing_count = sum(1 for s in result_list if s.get('tracking_number') == tracking_num)

                        result_list.append(shipment_data)

                        print(f"DEBUG: Shipment {i+1} processed successfully: {tracking_num}")
                        if existing_count > 0:
                            print(f"  - [DUPLICATE] This is occurrence #{existing_count + 1} of {tracking_num}")
                            print(f"  - Total shipments with this tracking so far: {existing_count + 1}")
                        print(f"DEBUG: Record type: {shipment_data.get('record_type', 'Regular Shipment')}")
                        print(f"DEBUG: Fields populated: {len([k for k, v in shipment_data.items() if v is not None])}")
                    else:
                        print(f"DEBUG: Matrix {i+1} failed to extract valid shipment data")
            
            return result_list
            
        except Exception as e:
            print(f"Error in parsing: {e}")
            import traceback
            traceback.print_exc()
            return []

    def _split_invoice_into_sections(self, text: str) -> List[Dict]:
        """
        FIXED: Split invoice into logical sections (regular shipments vs adjustments vs API)
        """
        sections = []
        
        # Find main section boundaries
        adjustment_section_markers = [
            r'Adjustments\s+&\s+Other\s+Charges',
            r'Residential/Commercial\s+Adjustments',
            r'Weight\s+Adjustments',
            r'Dimensional\s+Weight\s+Adjustments',
            r'Address\s+Correction\s+Adjustments'
        ]
        
        api_section_markers = [
            r'Shipping\s+API',
            r'Outbound\s+Shipping\s+API'
        ]
        
        # Find API section first (may appear before adjustments)
        api_start = None
        for marker in api_section_markers:
            match = re.search(marker, text, re.IGNORECASE)
            if match:
                api_start = match.start()
                print(f"DEBUG: Found API section at position {api_start}")
                break
        
        # Find adjustment section
        adjustment_start = None
        for marker in adjustment_section_markers:
            match = re.search(marker, text, re.IGNORECASE)
            if match:
                adjustment_start = match.start()
                print(f"DEBUG: Found adjustment section at position {adjustment_start}")
                break
        
        pos = 0
        if api_start and (not adjustment_start or api_start < adjustment_start):
            # Regular section before API
            regular_text = text[pos:api_start].strip()
            if regular_text:
                sections.append({
                    'section_type': 'Regular Shipments',
                    'text': regular_text,
                    'is_adjustment': False,
                    'is_api': False,
                    'start_pos': pos,
                    'end_pos': api_start
                })
            pos = api_start
            
            # API section
            api_end = adjustment_start if adjustment_start else len(text)
            api_text = text[pos:api_end].strip()
            if api_text:
                sections.append({
                    'section_type': 'Shipping API',
                    'text': api_text,
                    'is_adjustment': False,
                    'is_api': True,
                    'start_pos': pos,
                    'end_pos': api_end
                })
            pos = api_end
        else:
            # Regular section before adjustment
            regular_text = text[pos:adjustment_start].strip() if adjustment_start else text
            if regular_text:
                sections.append({
                    'section_type': 'Regular Shipments',
                    'text': regular_text,
                    'is_adjustment': False,
                    'is_api': False,
                    'start_pos': pos,
                    'end_pos': adjustment_start if adjustment_start else len(text)
                })
        
        if adjustment_start:
            # Adjustment section
            adjustment_end_markers = [
                r'Total\s+Adjustments\s+&\s+Other\s+Charges',
                r'Invoice\s+Messaging',
                r'Page\s+\d+\s+of\s+\d+'
            ]
            
            adjustment_end = len(text)
            for marker in adjustment_end_markers:
                match = re.search(marker, text[adjustment_start:], re.IGNORECASE)
                if match:
                    adjustment_end = adjustment_start + match.end()
                    break
            
            adjustment_section_text = text[adjustment_start:adjustment_end].strip()
            
            if adjustment_section_text:
                sections.append({
                    'section_type': 'Adjustments & Other Charges',
                    'text': adjustment_section_text,
                    'is_adjustment': True,
                    'is_api': False,
                    'start_pos': adjustment_start,
                    'end_pos': adjustment_end
                })
        
        return sections

    def _create_spatial_text(self, words: List[str], boxes: List[List[int]]) -> Dict:
        """Create spatial mapping of text for better matrix parsing"""
        spatial_data = {
            'words': [],
            'lines': [],
            'columns': []
        }
        
        word_coords = []
        for i, (word, box) in enumerate(zip(words, boxes)):
            word_coords.append({
                'text': word,
                'x': box[0],
                'y': box[1],
                'width': box[2] - box[0],
                'height': box[3] - box[1],
                'index': i
            })
        
        lines = self._group_words_by_lines(word_coords)
        spatial_data['lines'] = lines
        
        columns = self._identify_column_structure(lines)
        spatial_data['columns'] = columns
        
        return spatial_data
    
    def _group_words_by_lines(self, word_coords: List[Dict], y_tolerance: int = 5) -> List[List[Dict]]:
        """Group words into lines based on Y coordinates"""
        if not word_coords:
            return []
        
        sorted_words = sorted(word_coords, key=lambda w: w['y'])
        
        lines = []
        current_line = [sorted_words[0]]
        current_y = sorted_words[0]['y']
        
        for word in sorted_words[1:]:
            if abs(word['y'] - current_y) <= y_tolerance:
                current_line.append(word)
            else:
                current_line.sort(key=lambda w: w['x'])
                lines.append(current_line)
                current_line = [word]
                current_y = word['y']
        
        if current_line:
            current_line.sort(key=lambda w: w['x'])
            lines.append(current_line)
        
        return lines
    
    def _identify_column_structure(self, lines: List[List[Dict]]) -> Dict:
        """Identify column structure for matrix parsing"""
        if not lines:
            return {}
        
        x_positions = {}
        for line in lines:
            for word in line:
                x = word['x']
                matched = False
                for existing_x in x_positions:
                    if abs(x - existing_x) <= 20:
                        x_positions[existing_x].append(word)
                        matched = True
                        break
                if not matched:
                    x_positions[x] = [word]
        
        sorted_columns = sorted(x_positions.items())
        
        return {
            'column_positions': [x for x, words in sorted_columns],
            'column_data': dict(sorted_columns)
        }
    
    def _extract_invoice_level_data(self, text: str) -> Dict[str, str]:
        """FIXED: Extract data common to all shipments, with strict invoice number pattern"""
        invoice_data = {}
        
        # FIXED Invoice Number - strict pattern to avoid concatenation, exact 10 chars
        invoice_patterns = [
            r'Invoice\s+Number\s+([A-Z0-9]{10})',
            r'Invoice\s+Number\s*:\s*([A-Z0-9]{10})',
            r'Delivery\s+Service\s+Invoice.*?([A-Z0-9]{10})$'  # Ensure it's the last 10 chars
        ]
        
        for pattern in invoice_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                inv_num = match.group(1).strip()
                if len(inv_num) == 10 and re.match(r'^[A-Z0-9]{10}$', inv_num):
                    invoice_data['invoice_number'] = inv_num
                    print(f"DEBUG: Extracted invoice number: {inv_num}")
                    break
        
        # Account Number
        account_patterns = [
            r'Account\s+Number\s+([A-Z0-9]{4,})',
            r'Account\s+Number\s*:\s*([A-Z0-9]{4,})',
            r'Account\s+([A-Z0-9]{4,})(?=\s)',
            r'AccountNumber\s*([A-Z0-9]{4,})'
        ]
        
        for pattern in account_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                invoice_data['account_number'] = match.group(1).strip()
                break
        
        # Invoice Date
        date_patterns = [
            r'Invoice\s+Date\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})',
            r'Invoice\s+Date\s*:\s*([A-Za-z]+\s+\d{1,2},\s+\d{4})',
            r'Invoice\s+Date\s+(\d{1,2}/\d{1,2}/\d{4})',
            r'((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4})'
        ]
        
        for pattern in date_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                invoice_data['invoice_date'] = match.group(1).strip()
                try:
                    year_match = re.search(r'\d{4}', match.group(1))
                    if year_match:
                        invoice_data['invoice_year'] = int(year_match.group())
                except:
                    invoice_data['invoice_year'] = datetime.now().year
                break
        
        # Control ID
        control_patterns = [
            r'Control\s+ID\s+([A-Z0-9\-#]+)',
            r'Control\s*ID\s*:\s*([A-Z0-9\-#]+)'
        ]
        
        for pattern in control_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                invoice_data['control_id'] = match.group(1).strip()
                break
        
        # Sender information (invoice level - may not exist for all shipments)
        sender_patterns = [
            r'(?:Ship\s+From|Shipped\s+from):\s*([A-Z][A-Za-z0-9\s&\.,\(\)\-\']+?)(?:\s+\d|\n)',
            r'From:\s*([A-Z][A-Za-z0-9\s&\.,\(\)\-\']+?)(?:\s+\d|\n)',
            r'([A-Z][A-Z\s&\.,\(\)\-\']{2,40})\s*\([A-Z\-]+\)',
        ]
        
        for pattern in sender_patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                sender_name = self._clean_company_name(match.group(1))
                if self._is_valid_company_name(sender_name):
                    invoice_data['sender_name'] = sender_name
                    break
        
        # Sender address
        sender_address_patterns = [
            r'([A-Z][A-Za-z0-9\s&\.,\(\)\-\']+?)\s*\([A-Z\-]+\)\s*,?\s*(\d+[^\n]+)',
            r'(?:Ship\s+From|From):\s*[^,\n]+,\s*([0-9][^\n]+)',
        ]
        
        for pattern in sender_address_patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                if len(match.groups()) >= 2:
                    sender_address = self._clean_address(match.group(2))
                else:
                    sender_address = self._clean_address(match.group(1))
                    
                if self._is_valid_address(sender_address):
                    invoice_data['sender_address'] = sender_address
                    break
        
        return invoice_data
    
    def _split_into_robust_shipment_matrices(
        self,
        text: str,
        spatial_data: Dict,
        is_adjustment_section: bool = False,
        is_api_section: bool = False
    ) -> List[Dict]:
        """
        FIXED: Split shipments using ONLY tracking numbers, handle multi-package and API continuations
        """
        matrices = []

        # STRATEGY: Find ALL tracking numbers first
        tracking_pattern = r'1Z[A-Z0-9]{16}'
        all_trackings = list(re.finditer(tracking_pattern, text))

        print(f"DEBUG: Found {len(all_trackings)} tracking numbers in this section")

        if not all_trackings:
            return matrices

        # For API sections, handle continued listings and multi-trackings (but still include dates)
        if is_api_section:
            # FIXED: Don't use separate function - process normally to include dates
            # grouped_matrices = self._group_api_multi_trackings(text, all_trackings)
            # matrices.extend(grouped_matrices)
            # return matrices
            pass  # Fall through to normal processing

        # Track which trackings have been processed as part of multi-package shipments
        processed_tracking_indices = set()

        # Process each tracking number as a potential shipment/adjustment
        for i, tracking_match in enumerate(all_trackings):
            # Skip if this tracking was already processed as part of a multi-package shipment
            if i in processed_tracking_indices:
                print(f"DEBUG: Skipping tracking {i+1} - already included in multi-package shipment")
                continue

            start_pos = tracking_match.start()

            # Look backwards to find date or other start markers
            pre_text = text[max(0, start_pos - 200):start_pos]

            # IMPROVED: Look for multi-package header (e.g., "Shaded area denotes 19 package shipment")
            # Allow for date or other text after "package shipment"
            package_count_match = re.search(r'((?:Shaded area denotes\s+)?(\d+)\s+package\s+shipment)', pre_text, re.IGNORECASE)

            # Multi-package detection logging (reduced for production)
            if package_count_match:
                print(f"DEBUG: Multi-package header detected for tracking #{i+1}")

            if package_count_match:
                # Include the package count line in the matrix
                start_pos = start_pos - len(package_count_match.group(0))
                print(f"  - Adjusted start_pos to include package count header")

            # For adjustment sections, look for different markers
            if is_adjustment_section:
                # Look for Pickup Record Entry, Shipped Date, etc.
                date_match = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)\s*$', text[max(0, start_pos - 150):start_pos])
                if date_match:
                    start_pos = start_pos - len(date_match.group(0))
            else:
                # Regular shipment and API sections - look for date
                date_match = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)\s*$', text[max(0, start_pos - 150):start_pos])
                if date_match:
                    start_pos = start_pos - len(date_match.group(0))
            
            # Determine end position
            if i + 1 < len(all_trackings):
                # IMPROVED: For multi-package shipments, extend to include sub-trackings
                # Check if this is a multi-package shipment
                is_multi_pkg = package_count_match is not None or 'Hundredweight' in text[start_pos:start_pos+500] or 'hundredweight' in text[start_pos:start_pos+500]

                if is_multi_pkg and package_count_match:
                    # Extract package count
                    pkg_count = int(package_count_match.group(2))

                    print(f"DEBUG: Multi-package shipment detected!")
                    print(f"  - Package count from header: {pkg_count}")
                    print(f"  - Current tracking index: {i}")
                    print(f"  - Total trackings in section: {len(all_trackings)}")

                    # Extend end position to include all sub-trackings
                    # Look for the next (pkg_count) tracking numbers
                    end_tracking_idx = min(i + pkg_count, len(all_trackings))
                    if end_tracking_idx < len(all_trackings):
                        end_pos = all_trackings[end_tracking_idx].start()
                    else:
                        # Last shipment in section
                        end_pos = len(text)

                    # Mark sub-trackings as processed so they're not created as separate matrices
                    for sub_idx in range(i + 1, end_tracking_idx):
                        processed_tracking_indices.add(sub_idx)
                        print(f"  - Marking tracking #{sub_idx+1} as processed (sub-tracking)")

                    print(f"  - Matrix will extend from tracking #{i+1} to #{end_tracking_idx} (includes {end_tracking_idx - i} trackings)")
                else:
                    # Regular shipment - end at next tracking number
                    end_pos = all_trackings[i + 1].start()

                    # Look backwards from next tracking to find its start
                    next_pre_text = text[max(0, end_pos - 150):end_pos]
                    next_date_match = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)\s*$', next_pre_text)
                    if next_date_match:
                        end_pos = end_pos - len(next_date_match.group(0))
            else:
                # Last shipment in section
                end_markers = [
                    r'Total\s+for\s+Internet[-\s]*ID',
                    r'Total\s+Shipping',
                    r'Total\s+.*?Adjustments',
                    r'Message\s+Codes:',
                    r'Page\s+\d+\s+of\s+\d+',
                    r'Account\s+Status',
                    r'Invoice\s+Messaging'
                ]
                
                end_pos = len(text)
                for marker in end_markers:
                    marker_match = re.search(marker, text[start_pos:], re.IGNORECASE)
                    if marker_match:
                        potential_end = start_pos + marker_match.start()
                        if potential_end > start_pos + 50:
                            end_pos = potential_end
                            break
            
            matrix_text = text[start_pos:end_pos].strip()
            
            # Skip if too small
            if len(matrix_text) < 30:
                print(f"DEBUG: Skipping tracking {i+1} - matrix too small ({len(matrix_text)} chars)")
                continue
            
            # Validate this is a real record (has tracking + some charges)
            has_charges = bool(re.search(r'-?[\d,]+\.\d{2}', matrix_text))
            
            if not has_charges:
                print(f"DEBUG: Skipping tracking {i+1} - no charge pattern found")
                continue
            
            # Extract basic info
            tracking_num = tracking_match.group()
            date_in_matrix = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)', matrix_text)
            
            matrix_info = {
                'matrix_text': matrix_text,
                'shipment_date': date_in_matrix.group(1) if date_in_matrix else None,
                'tracking_number': tracking_num,
                'start_pos': start_pos,
                'end_pos': end_pos,
                'coordinate_data': {},
                'matrix_length': len(matrix_text),
                'is_adjustment_section': is_adjustment_section,
                'is_api_section': is_api_section
            }
            
            matrices.append(matrix_info)
            
            # QA CHECK: Detect and log duplicate tracking numbers
            duplicate_count = sum(1 for m in matrices if m['tracking_number'] == tracking_num)
            is_duplicate = duplicate_count > 0

            print(f"DEBUG: Matrix {i+1} created:")
            print(f"  - Date: {matrix_info['shipment_date']}")
            print(f"  - Tracking: {matrix_info['tracking_number']}")
            if is_duplicate:
                print(f"  - [DUPLICATE] occurrence #{duplicate_count + 1}")
            print(f"  - Length: {matrix_info['matrix_length']}")
            print(f"  - Is Adjustment Section: {is_adjustment_section}")
            print(f"  - Is API Section: {is_api_section}")
            print(f"  - Preview: {matrix_text[:100]}...")
        
        return matrices
    
    def _group_api_multi_trackings(self, text: str, all_trackings: List[re.Match]) -> List[Dict]:
        """Group multiple trackings in API sections for Hundredweight"""
        grouped = []
        
        i = 0
        while i < len(all_trackings):
            tracking_match = all_trackings[i]
            start_pos = tracking_match.start()
            
            # Check if this is start of multi-package
            if re.search(r'Hundredweight', text[start_pos:start_pos+100], re.IGNORECASE):
                # Find all subsequent trackings until next date or end
                end_pos = len(text)
                for j in range(i+1, len(all_trackings)):
                    next_pos = all_trackings[j].start()
                    if re.search(r'\d{2}/\d{2}', text[next_pos-50:next_pos]):
                        end_pos = next_pos
                        break
                
                matrix_text = text[start_pos:end_pos].strip()
                tracking_num = tracking_match.group()
                
                matrix_info = {
                    'matrix_text': matrix_text,
                    'shipment_date': re.search(r'(\d{2}/\d{2})', matrix_text).group(1) if re.search(r'(\d{2}/\d{2})', matrix_text) else None,
                    'tracking_number': tracking_num,  # Main tracking
                    'start_pos': start_pos,
                    'end_pos': end_pos,
                    'coordinate_data': {},
                    'matrix_length': len(matrix_text),
                    'is_adjustment_section': False,
                    'is_api_section': True
                }
                grouped.append(matrix_info)
                i = j if 'j' in locals() else len(all_trackings)
            else:
                # Single shipment
                end_pos = all_trackings[i+1].start() if i+1 < len(all_trackings) else len(text)
                matrix_text = text[start_pos:end_pos].strip()
                tracking_num = tracking_match.group()
                
                matrix_info = {
                    'matrix_text': matrix_text,
                    'shipment_date': re.search(r'(\d{2}/\d{2})', matrix_text).group(1) if re.search(r'(\d{2}/\d{2})', matrix_text) else None,
                    'tracking_number': tracking_num,
                    'start_pos': start_pos,
                    'end_pos': end_pos,
                    'coordinate_data': {},
                    'matrix_length': len(matrix_text),
                    'is_adjustment_section': False,
                    'is_api_section': True
                }
                grouped.append(matrix_info)
                i += 1
        
        return grouped
    
    def _is_valid_company_name(self, name: str) -> bool:
        """Validate company name"""
        if not name or len(name) < 2:
            return False
        
        invalid_terms = [
            'total', 'charge', 'published', 'incentive', 'billed', 'surcharge',
            'weight', 'dimensions', 'customer', 'fuel', 'residential',
            'message', 'codes', 'adjustment', 'billing', 'correction',
            'internet-id', 'shipping', 'api', 'outbound', 'invoice', 'number',
            'date', 'account', 'ground', 'air', 'express', 'next', 'day',
            'tracking', 'zone', 'pickup', 'delivery'
        ]
        
        name_lower = name.lower()
        for term in invalid_terms:
            if term in name_lower:
                return False
        
        return bool(re.match(r'^[A-Z][A-Za-z0-9\s&\.,\(\)\-\']+', name))
    
    def _is_valid_address(self, address: str) -> bool:
        """Validate address"""
        if not address or len(address) < 5:
            return False
        
        address_indicators = ['street', 'st', 'avenue', 'ave', 'drive', 'dr', 'road', 'rd', 'court', 'ct', 'boulevard', 'blvd', 'lane', 'ln']
        
        return (re.search(r'\d', address) and 
                (any(indicator in address.lower() for indicator in address_indicators) or re.search(r'[A-Z]{2}\s+\d{5}', address)))
    
    def _clean_company_name(self, name: str) -> str:
        """Clean company name"""
        if not name:
            return ''
        
        exclusions = [
            'Customer', 'Weight', 'Residential', 'Surcharge', 'Fuel', 
            'Next', 'Day', 'Air', 'Ground', 'Total', 'Published', 'Incentive',
            'Charge', 'Credit', 'Billed', 'Dimensions', 'Message', 'Codes',
            'Internet-ID', 'Shipping', 'API', 'Outbound', 'Adjustment',
            'Billing', 'Correction', 'Goodwill', 'Invoice', 'Number', 'Date',
            'Account', 'Tracking', 'Zone', 'Pickup', 'Delivery'
        ]
        
        cleaned = name
        for exclusion in exclusions:
            cleaned = re.sub(rf'\b{exclusion}\b', '', cleaned, flags=re.IGNORECASE)
        
        cleaned = re.sub(r'\$?[\d,]+\.\d{2}', '', cleaned)
        cleaned = re.sub(r'\b\d+(?:\.\d+)?\s*(?:lb|lbs)\b', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'\s+', ' ', cleaned)
        cleaned = cleaned.strip(' .,:-')
        
        return cleaned
    
    def _clean_address(self, address: str) -> str:
        """FIXED: Clean address, preserve multi-line and stop before invoice terms"""
        if not address:
            return ''
        
        # Remove prices and weights
        cleaned = re.sub(r'\$?[\d,]+\.\d{2}(?:\s*-?[\d,]+\.\d{2})*', '', address)
        cleaned = re.sub(r'\d+\s*x\s*\d+\s*x\s*\d+\s*in', '', cleaned, flags=re.IGNORECASE)  # Remove dimensions
        cleaned = re.sub(r'Fuel\s+Surcharge\s+[\d\.\s\-]+', '', cleaned, flags=re.IGNORECASE)  # Remove fuel surcharge lines
        cleaned = re.sub(r'1st ref:\s*\d+\s+2nd ref:\s*\d+', '', cleaned, flags=re.IGNORECASE)  # Remove ref lines
        cleaned = re.sub(r'Sender\s*:\s*[^\n]+', '', cleaned, flags=re.IGNORECASE)  # Remove sender lines if mixed
        cleaned = re.sub(r'Receiver\s*:\s*[^\n]+', '', cleaned, flags=re.IGNORECASE)  # Remove receiver if mixed
        cleaned = re.sub(r'Total|Published|Incentive|Billed|Customer|Weight|Dimensions', '', cleaned, flags=re.IGNORECASE)
        cleaned = ' '.join(cleaned.split()).strip()
        
        # Stop before next shipment indicators
        cleaned = re.sub(r'\s+(1Z[A-Z0-9]{16}|\d{2}/\d{2})', '', cleaned)
        
        return cleaned