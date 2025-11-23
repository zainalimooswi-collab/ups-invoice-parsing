"""
ENHANCED UPS Invoice Matrix Processing Engine
Handles ALL shipment variations INCLUDING billing adjustments, multi-package, and API sections
"""

import re
import pandas as pd
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime
from ups_field_definitions import UPSFieldMatrix
import logging

logger = logging.getLogger(__name__)

class UPSMatrixProcessor:
    """Enhanced processor for UPS invoice matrix extraction with adjustment support"""
    
    def __init__(self):
        self.field_matrix = UPSFieldMatrix()
        self.compiled_patterns = self.field_matrix.compiled_patterns
        
    def process_shipment_matrix(self, matrix_text: str, invoice_data: Dict[str, Any], coordinate_data: Dict = None, is_adjustment_section: bool = False) -> Dict[str, Any]:
        """
        ENHANCED: Process a single shipment matrix with adjustment detection
        """
        # Initialize shipment with invoice-level data
        shipment = invoice_data.copy()
        
        # Initialize all possible fields with None
        for field_name in self.field_matrix.field_definitions.keys():
            if field_name not in shipment:
                shipment[field_name] = None
        
        print(f"DEBUG: Processing matrix with text length: {len(matrix_text)}")
        print(f"Matrix preview: {matrix_text[:300]}...")
        
        # CRITICAL: Detect if this is a billing adjustment record
        is_adjustment = self._detect_billing_adjustment(matrix_text) or is_adjustment_section
        shipment['is_billing_adjustment'] = is_adjustment
        
        if is_adjustment:
            print(f"DEBUG: Detected BILLING ADJUSTMENT record")
            adjustment_data = self._extract_adjustment_data(matrix_text)
            shipment.update(adjustment_data)
            return shipment
        
        # Detect if this is a multi-package (Hundredweight) entry
        is_multi_package = self._detect_multi_package(matrix_text)
        shipment['is_multi_package'] = is_multi_package
        
        if is_multi_package:
            print(f"DEBUG: Detected MULTI-PACKAGE (Hundredweight) record")
            multi_data = self._extract_multi_package_data(matrix_text)
            shipment.update(multi_data)
            # Extract individual tracking numbers as sub-shipments if present
            sub_trackings = self._extract_sub_trackings(matrix_text)
            if sub_trackings:
                shipment['sub_tracking_numbers'] = sub_trackings

            # Extract references for multi-package shipments
            reference_data = self._extract_references_enhanced(matrix_text)
            if reference_data:
                shipment.update(reference_data)
                print(f"DEBUG: Multi-package references extracted: {reference_data}")

            # Extract sender information
            sender_data = self._extract_sender_information(matrix_text)
            if sender_data:
                shipment.update(sender_data)
                print(f"DEBUG: Multi-package sender extracted: {sender_data}")

            # Extract receiver information
            receiver_data = self._extract_receiver_information_fixed(matrix_text)
            if receiver_data:
                shipment.update(receiver_data)
                print(f"DEBUG: Multi-package receiver extracted: {receiver_data}")

            # Summary logging
            print(f"DEBUG: Multi-package shipment complete - {shipment.get('tracking_number')}, {shipment.get('package_count')} packages")

            return shipment
        
        # Detect API-based shipment
        is_api_shipment = self._detect_api_shipment(matrix_text)
        shipment['is_api_shipment'] = is_api_shipment
        
        if is_api_shipment:
            print(f"DEBUG: Detected API SHIPMENT record")
            api_data = self._extract_api_shipment_data(matrix_text)
            shipment.update(api_data)
        
        # Step 1: Extract main shipment line with MULTIPLE robust patterns
        # Pass section_date from invoice_data if available
        section_date = invoice_data.get('section_date')
        main_line_data = self._extract_main_shipment_line_robust(matrix_text, section_date)
        if main_line_data:
            shipment.update(main_line_data)
            print(f"DEBUG: Main line extracted: {main_line_data}")
        else:
            # Fallback: Try to extract at least tracking number
            tracking_match = re.search(r'1Z[A-Z0-9]{16}', matrix_text)
            if tracking_match:
                shipment['tracking_number'] = tracking_match.group()
                print(f"DEBUG: Fallback - extracted tracking only: {tracking_match.group()}")
        
        # Step 2: Extract surcharges with three-value patterns
        surcharge_data = self._extract_all_surcharges(matrix_text)
        if surcharge_data:
            shipment.update(surcharge_data)
            print(f"DEBUG: Surcharges extracted: {len(surcharge_data)} items")
        
        # Step 3: Extract reference numbers and IDs
        reference_data = self._extract_references_enhanced(matrix_text)
        if reference_data:
            shipment.update(reference_data)
            print(f"DEBUG: References extracted: {reference_data}")
        
        # Step 4: Extract receiver information (OPTIONAL - may not exist)
        receiver_data = self._extract_receiver_information_fixed(matrix_text)
        if receiver_data:
            shipment.update(receiver_data)
            print(f"DEBUG: Receiver data extracted: {receiver_data}")
        else:
            print(f"DEBUG: No receiver data found (may be adjustment record)")
        
        # Step 5: Extract sender information (OPTIONAL - may not exist)
        sender_data = self._extract_sender_information(matrix_text)
        if sender_data:
            shipment.update(sender_data)
            print(f"DEBUG: Sender data extracted: {sender_data}")
        else:
            print(f"DEBUG: No sender data found (may be adjustment record)")
        
        # Step 6: Extract line totals specifically
        total_data = self._extract_line_totals(matrix_text)
        if total_data:
            shipment.update(total_data)
            print(f"DEBUG: Line totals extracted: {total_data}")
        
        # Step 7: Extract additional fields using compiled patterns
        for field_name, patterns in self.compiled_patterns.items():
            if field_name in shipment and shipment[field_name] is not None:
                continue
                
            field_def = self.field_matrix.field_definitions[field_name]
            
            for pattern in patterns:
                match = pattern.search(matrix_text)
                if match:
                    try:
                        self._extract_field_value(shipment, field_name, field_def, match)
                        break
                    except Exception as e:
                        logger.warning(f"Error extracting {field_name}: {e}")
                        continue
        
        # Step 8: Post-processing and validation
        self._post_process_shipment_data(shipment)
        
        return shipment
    
    def _detect_billing_adjustment(self, matrix_text: str) -> bool:
        """
        Detect if this is a billing adjustment/correction record
        """
        adjustment_indicators = [
            r'Residential/Commercial\s+Adjustments',
            r'Adjustment\s+Amount',
            r'Recorded\s+Corrected',
            r'Pickup\s+Record\s+Entry',
            r'Weight\s+Adjustments',
            r'Dimensional\s+Weight\s+Adjustments',
            r'Address\s+Correction\s+Adjustments',
            r'Shipping\s+Charge\s+Corrections'
        ]
        
        for indicator in adjustment_indicators:
            if re.search(indicator, matrix_text, re.IGNORECASE):
                return True
        
        # Check for adjustment pattern: has tracking but shows "Original" and "Corrected" lines
        has_tracking = bool(re.search(r'1Z[A-Z0-9]{16}', matrix_text))
        has_original_corrected = bool(re.search(r'(Original Service|Corrected Service)', matrix_text, re.IGNORECASE))
        
        return has_tracking and has_original_corrected
    
    def _detect_multi_package(self, matrix_text: str) -> bool:
        """Detect multi-package Hundredweight shipments"""
        indicators = [
            r'Hundredweight',
            r'package shipment',
            r'Third Party'
        ]

        # Count tracking numbers
        all_trackings = re.findall(r'1Z[A-Z0-9]{16}', matrix_text)
        has_multiple_trackings = len(all_trackings) > 1

        # Check each indicator
        matched_indicators = []
        for ind in indicators:
            if re.search(ind, matrix_text, re.IGNORECASE):
                matched_indicators.append(ind)

        has_indicator = len(matched_indicators) > 0
        is_multi = has_indicator and has_multiple_trackings

        # Reduced logging for production
        if is_multi:
            print(f"DEBUG: Multi-package detected ({len(all_trackings)} trackings, indicators: {matched_indicators})")

        return is_multi
    
    def _detect_api_shipment(self, matrix_text: str) -> bool:
        """Detect API-based shipments"""
        return bool(re.search(r'Shipping\s+API', matrix_text, re.IGNORECASE))
    
    def _extract_adjustment_data(self, matrix_text: str) -> Dict[str, Any]:
        """
        FIXED: Extract data from billing adjustment records, capturing BOTH original and corrected charges with improved patterns
        """
        adjustment_data = {
            'record_type': 'Billing Adjustment',
            'is_billing_adjustment': True
        }
        
        # Extract tracking number
        tracking_match = re.search(r'1Z[A-Z0-9]{16}', matrix_text)
        if tracking_match:
            adjustment_data['tracking_number'] = tracking_match.group()
            adjustment_data['adjusted_tracking_number'] = tracking_match.group()

        # IMPROVED: Extract shipped date with multiple attempts
        date_match = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)', matrix_text)
        if date_match:
            adjustment_data['shipment_date'] = self._parse_date(date_match.group(1))
            adjustment_data['adjustment_date'] = self._parse_date(date_match.group(1))
        else:
            # Fallback: Try to find date near "Shipped Date" or "Pickup Date" keywords
            date_keyword_match = re.search(r'(?:Shipped|Pickup)\s+Date[:\s]+(\d{2}/\d{2}(?:/\d{2,4})?)', matrix_text, re.IGNORECASE)
            if date_keyword_match:
                adjustment_data['shipment_date'] = self._parse_date(date_keyword_match.group(1))
                adjustment_data['adjustment_date'] = self._parse_date(date_keyword_match.group(1))
                print(f"DEBUG: Found adjustment date near keyword: {date_keyword_match.group(1)}")
            else:
                print(f"WARNING: No date found in adjustment record for tracking {adjustment_data.get('tracking_number', 'UNKNOWN')}")
        
        # Extract pickup record entry number
        pickup_record_match = re.search(r'Pickup\s+Record\s+Entry.*?(\d+)', matrix_text, re.IGNORECASE)
        if pickup_record_match:
            adjustment_data['pickup_record_entry'] = pickup_record_match.group(1)
        
        # FIXED: Extract original line - full pattern including date, tracking, service, zip, zone, weight, charges
        original_pattern = r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+([A-Za-z0-9\s]+?)(?=\s+\d{5})\s+(\d{5})\s+(\d+)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        original_match = re.search(original_pattern, matrix_text, re.IGNORECASE)
        if original_match:
            groups = original_match.groups()
            adjustment_data['original_shipment_date'] = self._parse_date(groups[0])
            adjustment_data['original_tracking_number'] = groups[1]
            adjustment_data['original_service_type'] = self._clean_service_name(groups[2])
            adjustment_data['original_destination_zip'] = groups[3]
            adjustment_data['original_zone'] = self._parse_integer(groups[4])
            adjustment_data['original_weight'] = self._parse_float(groups[5])
            adjustment_data['original_published_charge'] = self._parse_currency(groups[6])
            adjustment_data['original_incentive_credit'] = self._parse_currency(groups[7])
            adjustment_data['original_billed_charge'] = self._parse_currency(groups[8])
            print(f"DEBUG: Original charges extracted: P={groups[6]}, I={groups[7]}, B={groups[8]}")
        
        # FIXED: Extract corrected line - service zip zone weight charges (no date/tracking)
        corrected_pattern = r'([A-Za-z0-9\s]+?)(?=\s+\d{5})\s+(\d{5})\s+(\d+)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        corrected_match = re.search(corrected_pattern, matrix_text[original_match.end():] if original_match else matrix_text, re.IGNORECASE)
        if corrected_match:
            groups = corrected_match.groups()
            adjustment_data['corrected_service_type'] = self._clean_service_name(groups[0])
            adjustment_data['corrected_destination_zip'] = groups[1]
            adjustment_data['corrected_zone'] = self._parse_integer(groups[2])
            adjustment_data['corrected_weight'] = self._parse_float(groups[3])
            adjustment_data['corrected_published_charge'] = self._parse_currency(groups[4])
            adjustment_data['corrected_incentive_credit'] = self._parse_currency(groups[5])
            adjustment_data['corrected_billed_charge'] = self._parse_currency(groups[6])
            print(f"DEBUG: Corrected charges extracted: P={groups[4]}, I={groups[5]}, B={groups[6]}")
        
        # Extract fuel surcharge adjustment
        fuel_adj_pattern = r'Fuel\s+Surcharge\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        fuel_adj_match = re.search(fuel_adj_pattern, matrix_text, re.IGNORECASE)
        if fuel_adj_match:
            adjustment_data['fuel_adjustment_published'] = self._parse_currency(fuel_adj_match.group(1))
            adjustment_data['fuel_adjustment_incentive'] = self._parse_currency(fuel_adj_match.group(2))
            adjustment_data['fuel_adjustment_billed'] = self._parse_currency(fuel_adj_match.group(3))
            adjustment_data['fuel_adjustment_amount'] = self._parse_currency(fuel_adj_match.group(4))
        
        # Extract surcharges that may be part of adjustment
        surcharge_data = self._extract_all_surcharges(matrix_text)
        if surcharge_data:
            adjustment_data.update(surcharge_data)
        
        # Extract final adjustment amount
        adjustment_amount_pattern = r'Adjustment\s+Amount\s+(-?[\d,]+\.\d{2})'
        adj_amount_match = re.search(adjustment_amount_pattern, matrix_text, re.IGNORECASE)
        if adj_amount_match:
            adjustment_data['adjustment_amount'] = self._parse_currency(adj_amount_match.group(1))
            adjustment_data['billed_charge'] = self._parse_currency(adj_amount_match.group(1))
        
        # Extract references if present
        reference_data = self._extract_references_enhanced(matrix_text)
        if reference_data:
            adjustment_data.update(reference_data)
        
        return adjustment_data
    
    def _extract_multi_package_data(self, matrix_text: str) -> Dict[str, Any]:
        """IMPROVED: Extract data for multi-package Hundredweight shipments, including third-party"""
        multi_data = {
            'record_type': 'Multi-Package Hundredweight',
            'is_multi_package': True,
            'package_count': 0
        }

        # Extract main tracking (first one)
        main_tracking_match = re.search(r'1Z[A-Z0-9]{16}', matrix_text)
        if main_tracking_match:
            multi_data['tracking_number'] = main_tracking_match.group()

        # Extract date, service, zip, zone, total weight
        # Pattern 1: With all three charges (regular billing)
        multi_pattern = r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Ground\s+)?Hundredweight[^\d]*?)\s+(\d{5})\s+(\d+)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        match = re.search(multi_pattern, matrix_text, re.IGNORECASE)

        if not match:
            # Pattern 2: Third-party with only 2 charges (published and incentive, billed is in "Third Party" line)
            multi_pattern_3p = r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Ground\s+)?Hundredweight[^\d]*?)\s+(?:Third\s+Party\s+)?(\d{5})\s+(\d+)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})'
            match = re.search(multi_pattern_3p, matrix_text, re.IGNORECASE)

        if match:
            groups = match.groups()
            multi_data['shipment_date'] = self._parse_date(groups[0])
            multi_data['service_type'] = self._clean_service_name(groups[2])
            multi_data['destination_zip'] = groups[3]
            multi_data['zone'] = self._parse_integer(groups[4])
            multi_data['weight'] = self._parse_float(groups[5])
            multi_data['total_weight'] = self._parse_float(groups[5])
            multi_data['published_charge'] = self._parse_currency(groups[6])
            multi_data['incentive_credit'] = self._parse_currency(groups[7])
            if len(groups) > 8:
                multi_data['billed_charge'] = self._parse_currency(groups[8])
            print(f"DEBUG _extract_multi_package_data: Main pattern matched, service={groups[2]}, weight={groups[5]}")
        else:
            # FALLBACK: Try to extract date, zip, and zone separately for third-party shipments
            date_match = re.search(r'(\d{2}/\d{2}(?:/\d{2,4})?)', matrix_text)
            if date_match:
                multi_data['shipment_date'] = self._parse_date(date_match.group(1))
                print(f"DEBUG: Multi-package fallback date: {date_match.group(1)}")

            # Extract ZIP code
            zip_match = re.search(r'\b(\d{5}(?:-\d{4})?)\b', matrix_text)
            if zip_match:
                multi_data['destination_zip'] = zip_match.group(1)
                print(f"DEBUG: Multi-package fallback ZIP: {zip_match.group(1)}")

            # Extract zone (look for single or double digit followed by weight or charges)
            zone_match = re.search(r'\b(\d{1,2})\s+(?:\d+(?:\.\d+)?)\s+(?:[\d,]+\.\d{2})', matrix_text)
            if zone_match:
                multi_data['zone'] = self._parse_integer(zone_match.group(1))
                print(f"DEBUG: Multi-package fallback Zone: {zone_match.group(1)}")

        # Extract package count from "X package shipment"
        pkg_count_match = re.search(r'(\d+)\s+package\s+shipment', matrix_text, re.IGNORECASE)
        if pkg_count_match:
            multi_data['package_count'] = self._parse_integer(pkg_count_match.group(1))
            multi_data['number_of_packages'] = self._parse_integer(pkg_count_match.group(1))
            print(f"DEBUG _extract_multi_package_data: Package count extracted = {pkg_count_match.group(1)}")
        else:
            print(f"DEBUG _extract_multi_package_data: No package count found in matrix text")

        # IMPROVED: Extract third party info with better parsing
        third_party_match = re.search(r'Third Party:\s*(.+?)(?=\n|$|\d{2}/\d{2}|1Z[A-Z0-9]{16})', matrix_text, re.IGNORECASE | re.DOTALL)
        if third_party_match:
            third_party_info = third_party_match.group(1).strip()
            multi_data['third_party_billed'] = third_party_info
            print(f"DEBUG: Third party info: {third_party_info}")

        # Extract customer weight
        cust_weight_match = re.search(r'Customer\s+Weight\s+(\d+(?:\.\d+)?)', matrix_text, re.IGNORECASE)
        if cust_weight_match:
            multi_data['customer_weight'] = self._parse_float(cust_weight_match.group(1))
            print(f"DEBUG _extract_multi_package_data: Customer weight extracted = {cust_weight_match.group(1)}")

        return multi_data
    
    def _extract_sub_trackings(self, matrix_text: str) -> List[str]:
        """IMPROVED: Extract all sub-tracking numbers in multi-package shipments"""
        # Find ALL tracking numbers in the matrix
        all_trackings = re.findall(r'1Z[A-Z0-9]{16}', matrix_text)

        # Remove duplicates while preserving order
        seen = set()
        unique_trackings = []
        for tracking in all_trackings:
            if tracking not in seen:
                seen.add(tracking)
                unique_trackings.append(tracking)

        # Return all except the first one (which is the main tracking)
        # The first tracking is the master, rest are sub-trackings
        sub_trackings = unique_trackings[1:] if len(unique_trackings) > 1 else []

        # Reduced logging
        if sub_trackings:
            print(f"DEBUG: Extracted {len(sub_trackings)} sub-tracking numbers")

        return sub_trackings
    
    def _extract_api_shipment_data(self, matrix_text: str) -> Dict[str, Any]:
        """Extract data specific to API shipments, including totals"""
        api_data = {
            'record_type': 'API Shipment',
            'is_api_shipment': True
        }
        
        # Extract total line for API shipments
        total_pattern = r'Total\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        total_match = re.search(total_pattern, matrix_text, re.IGNORECASE)
        if total_match:
            api_data['line_total_published'] = self._parse_currency(total_match.group(1))
            api_data['line_total_incentive'] = self._parse_currency(total_match.group(2))
            api_data['line_total_billed'] = self._parse_currency(total_match.group(3))
        
        # Extract customer weight if present
        weight_match = re.search(r'Customer Weight\s+(\d+(?:\.\d+)?)', matrix_text, re.IGNORECASE)
        if weight_match:
            api_data['customer_weight'] = self._parse_float(weight_match.group(1))
        
        return api_data
    
    def _extract_line_totals(self, matrix_text: str) -> Dict[str, Any]:
        """FIXED: Extract line totals specifically, including from API and other sections"""
        total_data = {}
        
        # Pattern for explicit Total lines
        total_patterns = [
            r'Total\s+([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
            r'Total for Internet-ID.*?([\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
        ]
        
        for pattern in total_patterns:
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                groups = match.groups()
                total_data['line_total_published'] = self._parse_currency(groups[0])
                total_data['line_total_incentive'] = self._parse_currency(groups[1])
                total_data['line_total_billed'] = self._parse_currency(groups[2])
                print(f"DEBUG: Line total extracted: P={groups[0]}, I={groups[1]}, B={groups[2]}")
                return total_data
        
        return total_data
    
    def _extract_sender_information(self, matrix_text: str) -> Dict[str, Any]:
        """IMPROVED: Extract sender information with comprehensive multi-line address support"""
        sender_data = {}

        # Pattern for Sender line - allow longer name and multi-line
        sender_pattern = r'Sender\s*:\s*([A-Z][A-Za-z\s,&\.\-\']+?)(?=\s*\d{1,5}|$|\nReceiver|\n1st ref|\nUserID)'
        match = re.search(sender_pattern, matrix_text, re.IGNORECASE | re.DOTALL)

        if match:
            sender_name = match.group(1).strip()
            sender_name = re.sub(r'\s+', ' ', sender_name)

            # Clean sender name - remove trailing address components
            sender_name = re.sub(r'\s+\d+\s+[A-Za-z\s]+$', '', sender_name)

            if len(sender_name) >= 3:
                sender_data['sender_name'] = sender_name
                print(f"DEBUG: Found sender name: {sender_name}")

                # IMPROVED: Extract complete multi-line sender address
                # Look for everything from name end until a known marker
                remaining = matrix_text[match.end():]

                # Stop at these markers
                stop_markers = [
                    r'\nReceiver\s*:',
                    r'\nMessage\s+Codes\s*:',
                    r'\n1st\s+ref\s*:',
                    r'\nUserID\s*:',
                    r'\nTotal\s+for',
                    r'\n1Z[A-Z0-9]{16}',  # Next tracking number
                    r'\nCustomer\s+Weight'
                ]

                # Find earliest marker
                end_pos = len(remaining)
                for marker in stop_markers:
                    marker_match = re.search(marker, remaining, re.IGNORECASE)
                    if marker_match and marker_match.start() < end_pos:
                        end_pos = marker_match.start()

                # Extract address text
                addr_text = remaining[:end_pos].strip()

                # Look for address pattern with street number and state/ZIP
                # Capture everything from first number to state + ZIP
                addr_match = re.search(
                    r'(\d+[^\n]*?[A-Z]{2}\s+\d{5}(?:-\d{4})?)',
                    addr_text,
                    re.IGNORECASE | re.DOTALL
                )

                if addr_match:
                    sender_address = addr_match.group(1).strip()
                    # Clean up - replace newlines with spaces, normalize whitespace
                    sender_address = re.sub(r'\s*\n\s*', ' ', sender_address)
                    sender_address = re.sub(r'\s+', ' ', sender_address)

                    # Remove any trailing charges or weights
                    sender_address = re.sub(r'\s*[\d,]+\.\d{2}\s*$', '', sender_address)
                    sender_address = re.sub(r'\s*\d+\s*lbs?\s*$', '', sender_address, flags=re.IGNORECASE)

                    sender_data['sender_address'] = sender_address
                    print(f"DEBUG: Found sender address: {sender_address}")

        return sender_data
    
    def _extract_main_shipment_line_robust(self, matrix_text: str, section_date: str = None) -> Dict[str, Any]:
        """
        ROBUST extraction that handles ALL UPS invoice variations:
        1. With Customer Weight line
        2. WITHOUT Customer Weight line
        3. Different service type formats
        4. Various spacing patterns

        Args:
            matrix_text: The text to parse
            section_date: Optional section-level date (for API sections where one date applies to multiple shipments)
        """

        main_data = {}
        
        # PATTERN SET 1: Full format WITH explicit weight/zone (MOST COMPLETE)
        full_patterns = [
            # Pattern 1a: Date + Tracking + Service + ZIP + Zone + Weight + 3 charges
            r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Ground|Air|Express|Next\s+Day|2nd\s+Day|3\s*Day|Standard|Hundredweight)[^\d]*?(?:Residential|Commercial)?)\s+(\d{5}(?:-\d{4})?)\s+(\d{1,4})\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
            
            # Pattern 1b: With postal code (Canada/International)
            r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Standard|Express|Expedited)[^\d]*?)\s+([A-Z0-9]{6,7})\s+(\d{1,4})\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
        ]
        
        # PATTERN SET 2: WITHOUT explicit zone/weight in main line (COMMON VARIATION)
        no_zone_patterns = [
            # Pattern 2a: Date + Tracking + Service + ZIP + Weight + 3 charges (NO ZONE)
            r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Ground|Air|Express|Next\s+Day|2nd\s+Day|3\s*Day|Standard|Hundredweight)[^\d]*?(?:Residential|Commercial)?)\s+(\d{5}(?:-\d{4})?)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',

            # Pattern 2b: With postal code
            r'(\d{2}/\d{2})\s+(1Z[A-Z0-9]{16})\s+((?:Standard|Express|Expedited)[^\d]*?)\s+([A-Z0-9]{6,7})\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
        ]

        # PATTERN SET 2B: NO DATE patterns (for API sections where date appears only once)
        no_date_patterns = [
            # Pattern 2b1: Tracking + Service + ZIP + Zone + Weight + 3 charges (NO DATE)
            r'(1Z[A-Z0-9]{16})\s+((?:Ground|Air|Express|Next\s+Day|2nd\s+Day|3\s*Day|Standard|Hundredweight)[^\d]*?(?:Residential|Commercial)?)\s+(\d{5}(?:-\d{4})?)\s+(\d{1,4})\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',

            # Pattern 2b2: Tracking + Service + ZIP + Weight + 3 charges (NO DATE, NO ZONE)
            r'(1Z[A-Z0-9]{16})\s+((?:Ground|Air|Express|Next\s+Day|2nd\s+Day|3\s*Day|Standard|Hundredweight)[^\d]*?(?:Residential|Commercial)?)\s+(\d{5}(?:-\d{4})?)\s+(\d+(?:\.\d+)?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
        ]
        
        # PATTERN SET 3: Minimal - just tracking + service + charges (FALLBACK)
        minimal_patterns = [
            # Pattern 3a: Tracking + Service + 3 charges (extract from anywhere)
            r'(1Z[A-Z0-9]{16})\s+((?:Ground|Air|Express|Next\s+Day|2nd\s+Day|3\s*Day|Standard|Hundredweight)[^\d]*?)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
        ]
        
        # Try Pattern Set 1: Full format
        for i, pattern in enumerate(full_patterns):
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                try:
                    groups = match.groups()
                    print(f"DEBUG: FULL pattern {i+1} matched with {len(groups)} groups")
                    
                    main_data.update({
                        'shipment_date': self._parse_date(groups[0]),
                        'pickup_date': self._parse_date(groups[0]),
                        'tracking_number': groups[1],
                        'service_type': self._clean_service_name(groups[2]),
                        'destination_zip': groups[3],
                        'zone': self._parse_integer(groups[4]),
                        'weight': self._parse_float(groups[5]),
                        'published_charge': self._parse_currency(groups[6]),
                        'incentive_credit': self._parse_currency(groups[7]),
                        'billed_charge': self._parse_currency(groups[8])
                    })
                    
                    print(f"DEBUG: Successfully extracted FULL main line data")
                    return main_data
                    
                except Exception as e:
                    print(f"DEBUG: Error processing full pattern {i+1}: {e}")
                    continue
        
        # Try Pattern Set 2: Without zone
        for i, pattern in enumerate(no_zone_patterns):
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                try:
                    groups = match.groups()
                    print(f"DEBUG: NO-ZONE pattern {i+1} matched with {len(groups)} groups")

                    main_data.update({
                        'shipment_date': self._parse_date(groups[0]),
                        'pickup_date': self._parse_date(groups[0]),
                        'tracking_number': groups[1],
                        'service_type': self._clean_service_name(groups[2]),
                        'destination_zip': groups[3],
                        'weight': self._parse_float(groups[4]),
                        'published_charge': self._parse_currency(groups[5]),
                        'incentive_credit': self._parse_currency(groups[6]),
                        'billed_charge': self._parse_currency(groups[7])
                    })

                    # Try to extract zone separately
                    zone_match = re.search(r'\s+(\d{1,3})\s+' + re.escape(groups[4]), matrix_text)
                    if zone_match:
                        main_data['zone'] = self._parse_integer(zone_match.group(1))

                    print(f"DEBUG: Successfully extracted NO-ZONE main line data")
                    return main_data

                except Exception as e:
                    print(f"DEBUG: Error processing no-zone pattern {i+1}: {e}")
                    continue

        # Try Pattern Set 2B: Without date (for API sections)
        for i, pattern in enumerate(no_date_patterns):
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                try:
                    groups = match.groups()
                    print(f"DEBUG: NO-DATE pattern {i+1} matched with {len(groups)} groups")

                    if len(groups) == 8:
                        # Pattern with zone
                        main_data.update({
                            'tracking_number': groups[0],
                            'service_type': self._clean_service_name(groups[1]),
                            'destination_zip': groups[2],
                            'zone': self._parse_integer(groups[3]),
                            'weight': self._parse_float(groups[4]),
                            'published_charge': self._parse_currency(groups[5]),
                            'incentive_credit': self._parse_currency(groups[6]),
                            'billed_charge': self._parse_currency(groups[7])
                        })
                    else:
                        # Pattern without zone
                        main_data.update({
                            'tracking_number': groups[0],
                            'service_type': self._clean_service_name(groups[1]),
                            'destination_zip': groups[2],
                            'weight': self._parse_float(groups[3]),
                            'published_charge': self._parse_currency(groups[4]),
                            'incentive_credit': self._parse_currency(groups[5]),
                            'billed_charge': self._parse_currency(groups[6])
                        })

                    # CRITICAL FIX: Always try to extract date when no-date pattern matched
                    # Look for date BEFORE the tracking number (within 100 chars)
                    tracking_pos = match.start()
                    search_start = max(0, tracking_pos - 100)
                    search_text = matrix_text[search_start:tracking_pos + 50]

                    date_match = re.search(r'(\d{2}/\d{2})', search_text)
                    if date_match:
                        parsed_date = self._parse_date(date_match.group(1))
                        if parsed_date:
                            main_data['shipment_date'] = parsed_date
                            main_data['pickup_date'] = parsed_date
                            print(f"DEBUG: Found date near tracking: {date_match.group(1)} -> {parsed_date}")
                    else:
                        # FALLBACK: Use section_date if available (passed as parameter)
                        if section_date:
                            parsed_date = self._parse_date(section_date)
                            if parsed_date:
                                main_data['shipment_date'] = parsed_date
                                main_data['pickup_date'] = parsed_date
                                print(f"DEBUG: Using section-level date: {section_date} -> {parsed_date}")

                    print(f"DEBUG: Successfully extracted NO-DATE main line data")
                    return main_data

                except Exception as e:
                    print(f"DEBUG: Error processing no-date pattern {i+1}: {e}")
                    continue
        
        # Try Pattern Set 3: Minimal fallback
        for i, pattern in enumerate(minimal_patterns):
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                try:
                    groups = match.groups()
                    print(f"DEBUG: MINIMAL pattern {i+1} matched with {len(groups)} groups")

                    main_data.update({
                        'tracking_number': groups[0],
                        'service_type': self._clean_service_name(groups[1]),
                        'published_charge': self._parse_currency(groups[2]),
                        'incentive_credit': self._parse_currency(groups[3]),
                        'billed_charge': self._parse_currency(groups[4])
                    })

                    # IMPROVED: Try to extract date NEAR the tracking number first
                    tracking_pos = match.start()
                    search_start = max(0, tracking_pos - 100)
                    search_text_near = matrix_text[search_start:tracking_pos + 50]

                    date_match = re.search(r'(\d{2}/\d{2})', search_text_near)
                    if date_match:
                        parsed_date = self._parse_date(date_match.group(1))
                        if parsed_date:
                            main_data['shipment_date'] = parsed_date
                            main_data['pickup_date'] = parsed_date
                            print(f"DEBUG: Found date near tracking (minimal): {date_match.group(1)} -> {parsed_date}")
                    else:
                        # Fallback: search anywhere in text
                        date_match_anywhere = re.search(r'(\d{2}/\d{2})', matrix_text)
                        if date_match_anywhere:
                            parsed_date = self._parse_date(date_match_anywhere.group(1))
                            if parsed_date:
                                main_data['shipment_date'] = parsed_date
                                main_data['pickup_date'] = parsed_date
                                print(f"DEBUG: Found date anywhere (minimal): {date_match_anywhere.group(1)} -> {parsed_date}")
                        else:
                            # FALLBACK: Use section_date if available (passed as parameter)
                            if section_date:
                                parsed_date = self._parse_date(section_date)
                                if parsed_date:
                                    main_data['shipment_date'] = parsed_date
                                    main_data['pickup_date'] = parsed_date
                                    print(f"DEBUG: Using section-level date (minimal): {section_date} -> {parsed_date}")

                    # Try to extract ZIP separately - look near tracking first
                    zip_match = re.search(r'\b(\d{5}(?:-\d{4})?)\b', search_text_near)
                    if zip_match:
                        main_data['destination_zip'] = zip_match.group(1)
                    else:
                        # Fallback: search whole text
                        zip_match_anywhere = re.search(r'\b(\d{5}(?:-\d{4})?)\b', matrix_text)
                        if zip_match_anywhere:
                            main_data['destination_zip'] = zip_match_anywhere.group(1)

                    # Try to extract zone and weight from Customer Weight line or elsewhere
                    weight_match = re.search(r'Customer\s+Weight\s+(\d+(?:\.\d+)?)', matrix_text, re.IGNORECASE)
                    if weight_match:
                        main_data['customer_weight'] = self._parse_float(weight_match.group(1))

                    print(f"DEBUG: Successfully extracted MINIMAL main line data")
                    return main_data

                except Exception as e:
                    print(f"DEBUG: Error processing minimal pattern {i+1}: {e}")
                    continue

        # CRITICAL FIX: Final aggressive date search if no pattern matched
        # This ensures we don't have shipments with NO_DATE
        if main_data and not main_data.get('shipment_date'):
            print("DEBUG: Attempting aggressive date search as final fallback")

            # Try to find ANY date pattern in the entire text
            all_dates = list(re.finditer(r'(\d{2}/\d{2}(?:/\d{2,4})?)', matrix_text))

            if all_dates:
                # Use the first date found (most likely to be the shipment date)
                date_str = all_dates[0].group(1)
                parsed_date = self._parse_date(date_str)
                if parsed_date:
                    main_data['shipment_date'] = parsed_date
                    main_data['pickup_date'] = parsed_date
                    print(f"DEBUG: Aggressive search found date: {date_str} -> {parsed_date}")

            # If still no date and section_date is available, use it
            if not main_data.get('shipment_date') and section_date:
                parsed_date = self._parse_date(section_date)
                if parsed_date:
                    main_data['shipment_date'] = parsed_date
                    main_data['pickup_date'] = parsed_date
                    print(f"DEBUG: Using section_date as final fallback: {section_date} -> {parsed_date}")

            # If STILL no date, log warning
            if not main_data.get('shipment_date'):
                print(f"WARNING: No date found for tracking {main_data.get('tracking_number', 'UNKNOWN')} even after aggressive search")
                main_data['shipment_date'] = 'NO_DATE'
                main_data['pickup_date'] = 'NO_DATE'

        print("DEBUG: No main line pattern matched")
        return main_data
    
    def _extract_receiver_information_fixed(self, matrix_text: str) -> Dict[str, Any]:
        """IMPROVED: Extract receiver with comprehensive multi-line address support"""

        receiver_data = {}

        # Find tracking number boundary
        tracking_match = re.search(r'1Z[A-Z0-9]{16}', matrix_text)
        if not tracking_match:
            return receiver_data

        shipment_section = matrix_text[tracking_match.end():]

        # IMPROVED: Receiver pattern for multi-line with better boundaries
        receiver_pattern = r'Receiver\s*:\s*([A-Z][A-Za-z\s,&\.\-\']+?)(?=\s*\d{1,5}|$|\nSender|\nMessage\s+Codes|\n1st\s+ref|\nUserID)'
        match = re.search(receiver_pattern, shipment_section, re.IGNORECASE | re.DOTALL)

        if match:
            receiver_name = match.group(1).strip()
            receiver_name = re.sub(r'\s+', ' ', receiver_name)

            # Clean receiver name - remove trailing address components
            receiver_name = re.sub(r'\s+\d+\s+[A-Za-z\s]+$', '', receiver_name)

            if len(receiver_name) >= 2:
                receiver_data['receiver_name'] = receiver_name
                print(f"DEBUG: Found receiver name: {receiver_name}")

                # IMPROVED: Extract complete multi-line receiver address
                # Look for everything from name end until a known marker
                remaining = shipment_section[match.end():]

                # Stop at these markers
                stop_markers = [
                    r'\nSender\s*:',
                    r'\nMessage\s+Codes\s*:',
                    r'\n1st\s+ref\s*:',
                    r'\n2nd\s+ref\s*:',
                    r'\nUserID\s*:',
                    r'\nTotal\s+for',
                    r'\n1Z[A-Z0-9]{16}',  # Next tracking number
                    r'\nCustomer\s+Weight',
                    r'\nDimensions\s*='
                ]

                # Find earliest marker
                end_pos = len(remaining)
                for marker in stop_markers:
                    marker_match = re.search(marker, remaining, re.IGNORECASE)
                    if marker_match and marker_match.start() < end_pos:
                        end_pos = marker_match.start()

                # Extract address text
                addr_text = remaining[:end_pos].strip()

                # Look for address pattern with street number and state/ZIP
                # Capture everything from first number to state + ZIP
                addr_match = re.search(
                    r'(\d+[^\n]*?[A-Z]{2}\s+\d{5}(?:-\d{4})?)',
                    addr_text,
                    re.IGNORECASE | re.DOTALL
                )

                if addr_match:
                    receiver_address = addr_match.group(1).strip()
                    # Clean up - replace newlines with spaces, normalize whitespace
                    receiver_address = re.sub(r'\s*\n\s*', ' ', receiver_address)
                    receiver_address = re.sub(r'\s+', ' ', receiver_address)

                    # Remove any trailing charges or weights
                    receiver_address = re.sub(r'\s*[\d,]+\.\d{2}\s*$', '', receiver_address)
                    receiver_address = re.sub(r'\s*\d+\s*lbs?\s*$', '', receiver_address, flags=re.IGNORECASE)

                    # Remove dimensions if they got included
                    receiver_address = re.sub(r'\s*\d+\s*x\s*\d+\s*x\s*\d+\s*in.*$', '', receiver_address, flags=re.IGNORECASE)

                    receiver_data['receiver_address'] = receiver_address
                    print(f"DEBUG: Found receiver address: {receiver_address}")

        return receiver_data
    
    def _extract_all_surcharges(self, matrix_text: str) -> Dict[str, Any]:
        """Extract all surcharges with their published/incentive/billed values"""
        
        surcharge_data = {}
        
        surcharge_patterns = {
            'residential_surcharge': [
                r'Residential\s+Surcharge\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                r'Residential\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'fuel_surcharge': [
                r'Fuel\s+Surcharge\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'delivery_area_surcharge': [
                r'Delivery\s+Area\s+Surcharge\s*(?:-\s*(?:Extended|Remote))?\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                r'(?:Extended|Remote)\s+Area\s+Surcharge\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                r'DAS\s*-\s*(?:Extended|Remote)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'large_package_surcharge': [
                r'Large\s+Package\s+Surcharge\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'additional_handling': [
                r'Additional\s+Handling\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'saturday_delivery': [
                r'Saturday\s+Delivery\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'signature_required': [
                r'Signature\s+(?:Required|Option)\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'adult_signature_required': [
                r'Adult\s+Signature\s+Required\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'address_correction': [
                # Standard format with three charges
                r'Address\s+Correction\s*(?:Fee|Charge)?\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                # Format with ZIP codes mentioned (e.g., "corrected ZIP from 84043 to 84048")
                r'Address\s+Correction.*?(?:corrected|from)\s+(?:ZIP\s+)?(\d{5}).*?(?:to|→)\s+(\d{5}).*?([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                # Simplified format without "Fee" or "Charge"
                r'Address\s+Correction\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                # Format in adjustment sections
                r'Adjustment.*?Address.*?([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})',
                # Single charge format (when only billed amount is shown)
                r'Address\s+Correction.*?([\d,]+\.\d{2})\s*$'
            ],
            'over_maximum_limits': [
                r'Over\s+Maximum\s+Limits\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'peak_surcharge': [
                r'Peak\s+(?:Season\s+)?Surcharge\s+([\d,]+\.\d{2})\s*(-?[\d,]+\.\d{2})\s+([\d,]+\.\d{2})'
            ],
            'dimensions': [
                r'(?:Audited|Customer Entered)\s+Dimensions\s*=\s*(\d+\s*x\s*\d+\s*x\s*\d+\s*in)',
                r'Customer Entered Dimensions\s*=\s*([\d\sx]+in)'
            ],
            'customer_weight': [
                r'Customer\s+Weight\s+(\d+(?:\.\d+)?)'
            ]
        }

        for surcharge_name, patterns in surcharge_patterns.items():
            for pattern in patterns:
                match = re.search(pattern, matrix_text, re.IGNORECASE)
                if match:
                    try:
                        if surcharge_name == 'dimensions':
                            surcharge_data[surcharge_name] = match.group(1).strip()
                            print(f"DEBUG: Extracted dimensions: {match.group(1)}")
                        elif surcharge_name == 'customer_weight':
                            surcharge_data[surcharge_name] = self._parse_float(match.group(1))
                            print(f"DEBUG: Extracted customer_weight: {match.group(1)}")
                        else:
                            # IMPROVED: Handle different numbers of groups for address correction
                            groups = match.groups()
                            num_groups = len(groups)

                            if num_groups >= 3:
                                # Standard three-charge format or more groups
                                # For address correction with ZIP codes, groups might be (zip1, zip2, pub, inc, bill)
                                if num_groups == 5 and surcharge_name == 'address_correction':
                                    # ZIP code format: (original_zip, corrected_zip, published, incentive, billed)
                                    surcharge_data['address_correction_original_zip'] = groups[0]
                                    surcharge_data['address_correction_corrected_zip'] = groups[1]
                                    published = self._parse_currency(groups[2])
                                    incentive = self._parse_currency(groups[3])
                                    billed = self._parse_currency(groups[4])
                                    print(f"DEBUG: Address correction with ZIP change: {groups[0]} → {groups[1]}")
                                else:
                                    # Standard format: (published, incentive, billed)
                                    published = self._parse_currency(groups[-3])
                                    incentive = self._parse_currency(groups[-2])
                                    billed = self._parse_currency(groups[-1])

                                surcharge_data[f"{surcharge_name}_published"] = published
                                surcharge_data[f"{surcharge_name}_incentive"] = incentive
                                surcharge_data[f"{surcharge_name}_billed"] = billed

                                surcharge_data[surcharge_name] = {
                                    'published': published,
                                    'incentive': incentive,
                                    'billed': billed
                                }

                                print(f"DEBUG: Extracted {surcharge_name}: P={published}, I={incentive}, B={billed}")
                            elif num_groups == 1:
                                # Single charge format (only billed amount)
                                billed = self._parse_currency(groups[0])
                                surcharge_data[f"{surcharge_name}_billed"] = billed
                                surcharge_data[surcharge_name] = {'billed': billed}
                                print(f"DEBUG: Extracted {surcharge_name} (single charge): B={billed}")
                        break

                    except Exception as e:
                        print(f"DEBUG: Error extracting {surcharge_name}: {e}")
                        continue
        
        return surcharge_data
    
    def _extract_references_enhanced(self, matrix_text: str) -> Dict[str, Any]:
        """Extract references and UserID"""
        
        reference_data = {}
        
        # Extract UserID
        userid_patterns = [
            r'UserID:\s*([A-Za-z0-9\-]+)',
            r'User\s*ID:\s*([A-Za-z0-9\-]+)',
            # Alternative: Reconstruct from number pattern like "6516 9525 8 05"
            r'(\d{4})\s+(\d{4})\s+(\d+)\s+(\d+)\s*(?:Sender|Receiver|$)'
        ]

        for i, pattern in enumerate(userid_patterns):
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                if i < 2:
                    # Standard "UserID:" format
                    reference_data['user_id'] = match.group(1).strip()
                else:
                    # Number-based format - reconstruct with hyphens
                    reference_data['user_id'] = f"{match.group(1)}-{match.group(2)}-{match.group(3)}-{match.group(4)}"
                print(f"DEBUG: Extracted UserID: {reference_data['user_id']}")
                break
        
        # Extract 1st reference
        first_ref_patterns = [
            r'1st\s+ref:\s*([A-Za-z0-9\-_]+)',
            r'Ref\s*1:\s*([A-Za-z0-9\-_]+)',
            # Alternative: number-based format like "1 17365 17365260"
            r'\b1\s+\d+\s+([A-Za-z0-9]+)\s+2\s+'
        ]

        for pattern in first_ref_patterns:
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                reference_data['first_reference'] = match.group(1).strip()
                print(f"DEBUG: Extracted 1st ref: {match.group(1)}")
                break
        
        # Extract 2nd reference
        second_ref_patterns = [
            r'2nd\s+ref:\s*([A-Za-z0-9\-_]+)',
            r'Ref\s*2:\s*([A-Za-z0-9\-_]+)',
            # Alternative: number-based format like "2 18982 18982019"
            r'\b2\s+\d+\s+([A-Za-z0-9]+)\s+'
        ]

        for pattern in second_ref_patterns:
            match = re.search(pattern, matrix_text, re.IGNORECASE)
            if match:
                reference_data['second_reference'] = match.group(1).strip()
                print(f"DEBUG: Extracted 2nd ref: {match.group(1)}")
                break
        
        return reference_data
    
    def _extract_field_value(self, shipment: Dict, field_name: str, field_def, match):
        """Extract field value based on its type"""
        
        try:
            if field_def.data_type == 'currency_triple':
                if len(match.groups()) >= 3:
                    published = self._parse_currency(match.group(1))
                    incentive = self._parse_currency(match.group(2))
                    billed = self._parse_currency(match.group(3))
                    
                    shipment[f"{field_name}_published"] = published
                    shipment[f"{field_name}_incentive"] = incentive
                    shipment[f"{field_name}_billed"] = billed
                    
                    shipment[field_name] = {
                        'published': published,
                        'incentive': incentive,
                        'billed': billed
                    }
            
            elif field_def.data_type == 'currency':
                shipment[field_name] = self._parse_currency(match.group(1))
            
            elif field_def.data_type == 'float':
                shipment[field_name] = self._parse_float(match.group(1))
            
            elif field_def.data_type == 'integer':
                shipment[field_name] = self._parse_integer(match.group(1))
            
            elif field_def.data_type == 'date':
                shipment[field_name] = self._parse_date(match.group(1))
            
            else:
                value = match.group(1).strip()
                if len(value) > 0:
                    shipment[field_name] = value
        
        except Exception as e:
            logger.warning(f"Error extracting {field_name}: {e}")

    def _post_process_shipment_data(self, shipment: Dict):
        """Post-process without fabrication"""

        # Clean service type
        if shipment.get('service_type'):
            service = shipment['service_type']
            service = re.sub(r'\s+\d{5}\s*', '', service)
            service = ' '.join(service.split())
            shipment['service_type'] = service

        # Validate tracking number
        if shipment.get('tracking_number'):
            tracking = shipment['tracking_number']
            if not (tracking.startswith('1Z') and len(tracking) == 18):
                tracking_match = re.search(r'1Z[A-Z0-9]{16}', str(tracking))
                shipment['tracking_number'] = tracking_match.group() if tracking_match else None

        # CRITICAL FIX: Validate ZIP codes and ensure they're NOT part of tracking number
        if shipment.get('destination_zip'):
            zip_code = str(shipment['destination_zip'])
            tracking = str(shipment.get('tracking_number', ''))

            # Check if the ZIP code is actually part of the tracking number
            if tracking and zip_code in tracking:
                print(f"WARNING: destination_zip '{zip_code}' found in tracking number '{tracking}' - clearing invalid ZIP")
                shipment['destination_zip'] = None
            elif not re.match(r'^\d{5}(-\d{4})?$', zip_code):
                zip_match = re.search(r'\d{5}(?:-\d{4})?', zip_code)
                shipment['destination_zip'] = zip_match.group() if zip_match else None

    def _parse_currency(self, value: str) -> Optional[float]:
        """Enhanced currency parsing"""
        if not value:
            return None
        try:
            cleaned = str(value).replace(',', '').replace('$', '').strip()
            return float(cleaned)
        except (ValueError, TypeError):
            return None
    
    def _parse_float(self, value: str) -> Optional[float]:
        """Enhanced float parsing"""
        if not value:
            return None
        try:
            cleaned = str(value).replace(',', '').strip()
            return float(cleaned)
        except (ValueError, TypeError):
            return None
    
    def _parse_integer(self, value: str) -> Optional[int]:
        """Enhanced integer parsing"""
        if not value:
            return None
        try:
            cleaned = str(value).replace(',', '').strip()
            return int(cleaned)
        except (ValueError, TypeError):
            return None
    
    def _parse_date(self, value: str, invoice_year: int = None) -> Optional[str]:
        """Enhanced date parsing"""
        if not value:
            return None
        
        try:
            if re.match(r'\d{1,2}/\d{1,2}', value):
                month, day = value.split('/')
                year = invoice_year or datetime.now().year
                return f"{year}-{int(month):02d}-{int(day):02d}"
            elif re.match(r'\d{1,2}/\d{1,2}/\d{2,4}', value):
                month, day, year = value.split('/')
                if len(year) == 2:
                    year = 2000 + int(year)
                return f"{int(year)}-{int(month):02d}-{int(day):02d}"
            else:
                return value.strip()
                
        except (ValueError, IndexError):
            return value.strip() 
        
    def _clean_service_name(self, service: str) -> str:
        """Clean service name"""
        if not service:
            return None
        
        service = re.sub(r'\s+\d{5}', '', service)
        service = re.sub(r'\s+\d{1,3}(?=\s+\d+\.\d+\s+[\d,]+\.\d{2})', '', service)
        service = ' '.join(service.split()).strip()
        
        valid_services = ['ground', 'air', 'express', 'next', 'day', 'select', 'standard', 'saver', 'residential', 'commercial', 'hundredweight']
        if not any(keyword in service.lower() for keyword in valid_services):
            return None
        
        return service