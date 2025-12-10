"""
Admin utility functions for checking admin permissions.
"""
from config import ADMINS, HELPER_ADMINS


def is_admin(user_id: int) -> bool:
    """
    Check if user is a main admin (has all permissions).
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        True if user is a main admin, False otherwise
    """
    return user_id in ADMINS


def is_helper_admin(user_id: int) -> bool:
    """
    Check if user is a helper admin (has limited permissions).
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        True if user is a helper admin, False otherwise
    """
    return user_id in HELPER_ADMINS


def is_any_admin(user_id: int) -> bool:
    """
    Check if user is any type of admin (main or helper).
    
    Args:
        user_id: Telegram user ID
        
    Returns:
        True if user is any admin, False otherwise
    """
    return is_admin(user_id) or is_helper_admin(user_id)

