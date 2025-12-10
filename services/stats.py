"""
Statistics tracking for admin panel.
Simple in-memory statistics (no database required).
"""
from datetime import datetime, date
from typing import Dict, Optional
from collections import defaultdict

# In-memory statistics storage
_stats: Dict[str, any] = {
    "today_requests": 0,
    "today_found": 0,
    "today_not_found": 0,
    "total_requests": 0,
    "total_not_found": 0,  # Total failed requests (all time)
    "last_request_time": None,
    "product_requests": defaultdict(int),  # product_code -> count
    "active_users": set(),  # user_id set (all time unique users)
    "today_active_users": set(),  # user_id set (today's unique users)
    "collection_selections": defaultdict(int),  # collection_name -> count
    "user_activity": defaultdict(int),  # user_id -> request count
    "user_successful_requests": defaultdict(int),  # user_id -> successful count
    "user_failed_requests": defaultdict(int),  # user_id -> failed count
    "user_first_activity": {},  # user_id -> datetime
    "user_last_activity": {},  # user_id -> datetime
    "user_info": {},  # user_id -> {"username": str, "first_name": str}
    "user_history": defaultdict(list),  # user_id -> list of history entries
    "last_user_id": None,  # Last user who made a request
    "last_username": None,  # Last user's username
    "last_date": None,  # Track date changes
}


def reset_daily_stats():
    """Reset daily statistics if date changed."""
    today = date.today()
    if _stats["last_date"] != today:
        _stats["today_requests"] = 0
        _stats["today_found"] = 0
        _stats["today_not_found"] = 0
        _stats["today_active_users"] = set()  # Reset today's active users
        _stats["last_date"] = today


def record_request(user_id: int, product_code: Optional[str] = None, found: bool = False, username: Optional[str] = None, first_name: Optional[str] = None, matched_count: int = 0):
    """
    Record a search request.
    
    Args:
        user_id: User ID who made the request
        product_code: Product code that was searched (optional)
        found: Whether the product was found
        username: User's username (optional)
        first_name: User's first name (optional)
        matched_count: Number of matched items (optional)
    """
    reset_daily_stats()
    
    _stats["today_requests"] += 1
    _stats["total_requests"] += 1
    
    if found:
        _stats["today_found"] += 1
        _stats["user_successful_requests"][user_id] += 1
    else:
        _stats["today_not_found"] += 1
        _stats["total_not_found"] += 1
        _stats["user_failed_requests"][user_id] += 1
    
    if product_code:
        _stats["product_requests"][product_code] += 1
    
    # Track unique users
    _stats["active_users"].add(user_id)
    _stats["today_active_users"].add(user_id)
    
    # Track user activity count
    _stats["user_activity"][user_id] += 1
    
    # Track first and last activity
    now = datetime.now()
    if user_id not in _stats["user_first_activity"]:
        _stats["user_first_activity"][user_id] = now
    _stats["user_last_activity"][user_id] = now
    
    # Store user info
    if username or first_name:
        if user_id not in _stats["user_info"]:
            _stats["user_info"][user_id] = {}
        if username:
            _stats["user_info"][user_id]["username"] = username
        if first_name:
            _stats["user_info"][user_id]["first_name"] = first_name
    
    # Store last user info
    _stats["last_user_id"] = user_id
    _stats["last_username"] = username or _stats["user_info"].get(user_id, {}).get("username") or f"ID: {user_id}"
    _stats["last_request_time"] = now
    
    # Record history
    section = "Umumiy qoldiq"
    request_text = product_code or "N/A"
    if found:
        result_text = f"✅ {matched_count} ta mahsulot" if matched_count > 0 else "✅ Topildi"
    else:
        result_text = "❌ Topilmadi"
    
    _stats["user_history"][user_id].append({
        "timestamp": now,
        "section": section,
        "request_text": request_text,
        "result": result_text
    })


def record_collection_selection(user_id: int, collection_name: str, found: bool = True, username: Optional[str] = None, first_name: Optional[str] = None, matched_count: int = 0):
    """
    Record a collection selection.
    
    Args:
        user_id: User ID who selected the collection
        collection_name: Name of the selected collection
        found: Whether products were found in the collection
        username: User's username (optional)
        first_name: User's first name (optional)
        matched_count: Number of matched items (optional)
    """
    reset_daily_stats()
    
    _stats["collection_selections"][collection_name] += 1
    
    # Also count as a request
    _stats["today_requests"] += 1
    _stats["total_requests"] += 1
    
    if found:
        _stats["today_found"] += 1
        _stats["user_successful_requests"][user_id] += 1
    else:
        _stats["today_not_found"] += 1
        _stats["total_not_found"] += 1
        _stats["user_failed_requests"][user_id] += 1
    
    # Track user activity
    _stats["user_activity"][user_id] += 1
    _stats["active_users"].add(user_id)
    _stats["today_active_users"].add(user_id)
    
    # Track first and last activity
    now = datetime.now()
    if user_id not in _stats["user_first_activity"]:
        _stats["user_first_activity"][user_id] = now
    _stats["user_last_activity"][user_id] = now
    
    # Store user info
    if username or first_name:
        if user_id not in _stats["user_info"]:
            _stats["user_info"][user_id] = {}
        if username:
            _stats["user_info"][user_id]["username"] = username
        if first_name:
            _stats["user_info"][user_id]["first_name"] = first_name
    
    # Update last user info
    _stats["last_user_id"] = user_id
    _stats["last_username"] = username or _stats["user_info"].get(user_id, {}).get("username") or f"ID: {user_id}"
    _stats["last_request_time"] = now
    
    # Record history
    section = "Kolleksiya"
    request_text = collection_name
    if found:
        result_text = f"✅ {matched_count} ta mahsulot" if matched_count > 0 else "✅ Topildi"
    else:
        result_text = "❌ Topilmadi"
    
    _stats["user_history"][user_id].append({
        "timestamp": now,
        "section": section,
        "request_text": request_text,
        "result": result_text
    })


def get_stats() -> Dict:
    """
    Get current statistics.
    
    Returns:
        Dictionary with all statistics
    """
    reset_daily_stats()
    
    # Find TOP-5 most requested products
    top_products = sorted(
        _stats["product_requests"].items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    top_5_products = [(code, count) for code, count in top_products]
    
    # Find TOP-5 most selected collections
    top_collections = sorted(
        _stats["collection_selections"].items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    top_5_collections = [(name, count) for name, count in top_collections]
    
    # Find TOP-5 most active users
    top_users = sorted(
        _stats["user_activity"].items(),
        key=lambda x: x[1],
        reverse=True
    )[:5]
    top_5_users = []
    for user_id, count in top_users:
        user_info = _stats["user_info"].get(user_id, {})
        username = user_info.get("username")
        first_name = user_info.get("first_name")
        
        if username:
            display_name = f"@{username}"
        elif first_name:
            display_name = first_name
        else:
            display_name = f"ID: {user_id}"
        
        top_5_users.append((display_name, count))
    
    last_request_str = "Hech qachon"
    if _stats["last_request_time"]:
        last_request_str = _stats["last_request_time"].strftime("%Y-%m-%d %H:%M:%S")
    
    last_user_display = _stats["last_username"] or f"ID: {_stats['last_user_id']}" if _stats["last_user_id"] else "N/A"
    
    return {
        "today_requests": _stats["today_requests"],
        "today_found": _stats["today_found"],
        "today_not_found": _stats["today_not_found"],
        "total_requests": _stats["total_requests"],
        "total_not_found": _stats["total_not_found"],
        "total_unique_users": len(_stats["active_users"]),
        "today_active_users": len(_stats["today_active_users"]),
        "top_5_products": top_5_products,
        "top_5_collections": top_5_collections,
        "top_5_users": top_5_users,
        "last_request_time": last_request_str,
        "last_user": last_user_display,
    }


def get_all_users() -> list:
    """
    Get list of all users with their basic info.
    
    Returns:
        List of tuples: (user_id, display_name, total_requests)
    """
    users = []
    for user_id in _stats["active_users"]:
        user_info = _stats["user_info"].get(user_id, {})
        username = user_info.get("username")
        first_name = user_info.get("first_name")
        
        # Create display name
        if first_name:
            display_name = first_name
        elif username:
            display_name = f"@{username}"
        else:
            display_name = f"ID: {user_id}"
        
        total_requests = _stats["user_activity"].get(user_id, 0)
        users.append((user_id, display_name, total_requests))
    
    # Sort by total requests (descending)
    users.sort(key=lambda x: x[2], reverse=True)
    return users


def get_user_details(user_id: int) -> Optional[Dict]:
    """
    Get detailed information about a specific user.
    
    Args:
        user_id: User ID to get details for
        
    Returns:
        Dictionary with user details or None if user not found
    """
    if user_id not in _stats["active_users"]:
        return None
    
    user_info = _stats["user_info"].get(user_id, {})
    username = user_info.get("username")
    first_name = user_info.get("first_name")
    
    total_requests = _stats["user_activity"].get(user_id, 0)
    successful_requests = _stats["user_successful_requests"].get(user_id, 0)
    failed_requests = _stats["user_failed_requests"].get(user_id, 0)
    
    first_activity = _stats["user_first_activity"].get(user_id)
    last_activity = _stats["user_last_activity"].get(user_id)
    
    first_activity_str = first_activity.strftime("%Y-%m-%d %H:%M") if first_activity else "N/A"
    last_activity_str = last_activity.strftime("%Y-%m-%d %H:%M") if last_activity else "N/A"
    
    # Get user history (sorted by timestamp, most recent first)
    history_entries = _stats["user_history"].get(user_id, [])
    history_sorted = sorted(history_entries, key=lambda x: x["timestamp"], reverse=True)
    
    return {
        "user_id": user_id,
        "first_name": first_name or "N/A",
        "username": username,
        "total_requests": total_requests,
        "successful_requests": successful_requests,
        "failed_requests": failed_requests,
        "first_activity": first_activity_str,
        "last_activity": last_activity_str,
        "history": history_sorted,
    }


def delete_user_from_stats(user_id: int):
    """Delete user from statistics (called from settings)"""
    _stats["active_users"].discard(user_id)
    _stats["today_active_users"].discard(user_id)
    _stats["user_activity"].pop(user_id, None)
    _stats["user_successful_requests"].pop(user_id, None)
    _stats["user_failed_requests"].pop(user_id, None)
    _stats["user_first_activity"].pop(user_id, None)
    _stats["user_last_activity"].pop(user_id, None)
    _stats["user_info"].pop(user_id, None)
    _stats["user_history"].pop(user_id, None)

