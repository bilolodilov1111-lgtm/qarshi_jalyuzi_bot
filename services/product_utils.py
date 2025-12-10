"""
Product utility functions for normalizing codes, parsing quantities, and formatting data.
"""
import re
from typing import Dict, List, Tuple


def normalize_code(code: str) -> str:
    """
    Normalize product code by removing spaces, converting to uppercase, and removing non-alphanumeric characters.
    
    Args:
        code: Product code string (e.g., " bn22-1 ", "8572", "ABC-123")
        
    Returns:
        Normalized code string (e.g., "BN221", "8572", "ABC123")
    """
    if not code:
        return ""
    
    # Remove leading/trailing whitespace and convert to uppercase
    normalized = str(code).strip().upper()
    
    # Remove all spaces
    normalized = re.sub(r'\s+', '', normalized)
    
    # Remove all non-alphanumeric characters (keep only letters and numbers)
    normalized = re.sub(r'[^A-Z0-9]', '', normalized)
    
    return normalized


def parse_quantity(quantity_str: str) -> float:
    """
    Parse quantity string to float, handling both comma and dot as decimal separators.
    Also removes "KV", "kv" and other text suffixes.
    
    Args:
        quantity_str: Quantity string (e.g., "69,75", " 10.5 ", "7.5 KV", "98.8 kv")
        
    Returns:
        Float value
    """
    if not quantity_str:
        return 0.0
    
    # Remove whitespace
    cleaned = str(quantity_str).strip()
    
    # Remove "KV", "kv" and other common suffixes (case insensitive)
    cleaned = re.sub(r'\s*(kv|кв|m2|m²|sq|sqm)\s*$', '', cleaned, flags=re.IGNORECASE)
    
    # Remove any remaining non-numeric characters except comma, dot, and minus
    # This handles cases like "7.5 KV" -> "7.5"
    cleaned = re.sub(r'[^\d.,\-]', '', cleaned)
    
    # Replace comma with dot for decimal separator
    cleaned = cleaned.replace(',', '.')
    
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        return 0.0


def format_quantity(quantity: float) -> str:
    """
    Format quantity value for display.
    
    Args:
        quantity: Quantity value as float
        
    Returns:
        Formatted string (e.g., "69.75 kv", "150 kv")
    """
    if quantity is None:
        return "0 kv"
    
    try:
        qty_float = float(quantity)
        # Format with 2 decimal places if needed, otherwise as integer
        if qty_float == int(qty_float):
            return f"{int(qty_float)} kv"
        else:
            return f"{qty_float:.2f} kv"
    except (ValueError, TypeError):
        return "0 kv"


def get_product_total(records: List[Dict], normalized_code: str, partial_match: bool = False) -> Tuple[float, List[Dict]]:
    """
    Get total quantity for a product code and all matching rows.
    Supports both exact match and partial match (e.g., "3209-8" matches "JL3209-8").
    
    Args:
        records: List of normalized record dictionaries
        normalized_code: Normalized product code to search for
        partial_match: If True, also matches codes that end with the search code or contain it
        
    Returns:
        Tuple of (total_quantity, list_of_matched_rows)
    """
    if not records or not normalized_code:
        return 0.0, []
    
    matched_rows = []
    total = 0.0
    
    for record in records:
        record_normalized = record.get("code_normalized", "")
        code_original = record.get("code", "")
        
        # Exact match
        if record_normalized == normalized_code:
            matched_rows.append(record)
            # Try to get quantity from various possible fields
            qty = record.get("quantity", 0)
            if isinstance(qty, str):
                qty = parse_quantity(qty)
            elif not isinstance(qty, (int, float)):
                qty = 0.0
            total += float(qty)
        # Partial match: search code is contained in record code (e.g., "3209-8" in "JL3209-8")
        elif partial_match:
            # Check if search code ends with record code or record code ends with search code
            # Or if search code is contained in record code
            if (normalized_code in record_normalized or 
                record_normalized.endswith(normalized_code) or 
                normalized_code.endswith(record_normalized)):
                # Make sure the match is meaningful (at least 3 characters)
                if len(normalized_code) >= 3 or len(record_normalized) >= 3:
                    matched_rows.append(record)
                    qty = record.get("quantity", 0)
                    if isinstance(qty, str):
                        qty = parse_quantity(qty)
                    elif not isinstance(qty, (int, float)):
                        qty = 0.0
                    total += float(qty)
    
    return total, matched_rows

