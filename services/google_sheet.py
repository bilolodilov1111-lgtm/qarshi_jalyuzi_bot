import asyncio
import logging
import time
from typing import Dict, List, Optional

import aiohttp
import gspread
from google.oauth2.service_account import Credentials

from config import GOOGLE_SHEET_ID, SERVICE_ACCOUNT_FILE, BASE_DIR, GOOGLE_WORKSHEET_NAME, DEFAULT_IMAGE_URL
from services.product_utils import normalize_code

logger = logging.getLogger(__name__)


class GoogleSheetService:
    """Service for interacting with Google Sheets"""

    def __init__(self):
        self.sheet_id = GOOGLE_SHEET_ID
        self.service_account_file = BASE_DIR / SERVICE_ACCOUNT_FILE
        self.worksheet_name = GOOGLE_WORKSHEET_NAME
        self.client = None
        self._connect_lock = None
        self._records_cache: Optional[List[Dict]] = None
        self._cache_timestamp: float = 0.0
        self._cache_ttl = 300  # seconds
        self._images_cache: Optional[Dict[str, str]] = None
        self._images_cache_timestamp: float = 0.0
        self.products_sheet_name = "sheets1"
        self.images_sheet_name = "sheets2"
        # images_by_code: {normalize(code): image_url}
        self.images_by_code = {}
        # image_map: {normalize(code): image_url} - sync yuklash uchun
        self.image_map = {}

    async def _ensure_client(self):
        """Ensure Google Sheets client is initialized off the event loop."""
        if self.client:
            return
        if self._connect_lock is None:
            self._connect_lock = asyncio.Lock()
        async with self._connect_lock:
            if self.client:
                return
            await asyncio.to_thread(self._connect)

    def _convert_google_drive_link(self, url: str) -> str:
        """
        Convert Google Drive sharing link to direct image link
        
        Args:
            url: Google Drive link or direct image URL
            
        Returns:
            Direct image URL
        """
        if not url or not isinstance(url, str):
            return url
        
        url = url.strip()
        
        # If it's already a direct image URL, return as is
        if url.startswith('http://') or url.startswith('https://'):
            # Check if it's a Google Drive link
            if 'drive.google.com' in url:
                file_id = None
                
                # Format 1: https://drive.google.com/file/d/FILE_ID/view
                # Format 2: https://drive.google.com/file/d/FILE_ID/edit
                if '/file/d/' in url:
                    try:
                        file_id = url.split('/file/d/')[1].split('/')[0]
                        logger.info(f"Extracted file ID from /file/d/ format: {file_id}")
                    except Exception as e:
                        logger.error(f"Error extracting file ID from /file/d/ format: {e}")
                
                # Format 3: https://drive.google.com/open?id=FILE_ID
                # Format 4: https://drive.google.com/uc?id=FILE_ID
                elif 'id=' in url:
                    try:
                        # Extract file ID from id= parameter
                        file_id = url.split('id=')[1].split('&')[0].split('#')[0].split('?')[0]
                        logger.info(f"Extracted file ID from id= format: {file_id}")
                    except Exception as e:
                        logger.error(f"Error extracting file ID from id= format: {e}")
                
                # Format 5: https://drive.google.com/file/d/FILE_ID (without /view or /edit)
                elif '/file/d/' in url:
                    try:
                        parts = url.split('/file/d/')
                        if len(parts) > 1:
                            file_id = parts[1].split('/')[0].split('?')[0].split('#')[0]
                            logger.info(f"Extracted file ID from /file/d/ (no suffix) format: {file_id}")
                    except Exception as e:
                        logger.error(f"Error extracting file ID: {e}")
                
                # If file ID was extracted, convert to direct image link
                if file_id:
                    direct_url = f"https://drive.google.com/uc?export=view&id={file_id}"
                    logger.info(f"Converted Google Drive link: {url[:50]}... -> {direct_url}")
                    return direct_url
                else:
                    logger.warning(f"Could not extract file ID from Google Drive link: {url}")
                    return url
            else:
                # Not a Google Drive link, return as is
                return url
        else:
            # Not a valid URL, return as is
            return url

    def _normalize_record(self, record: Dict) -> Dict:
        """
        Normalize record from sheets1.
        Sheets1 contains only: code, quantity, collection, date
        """
        normalized_keys = {str(k or "").strip().lower(): v for k, v in record.items()}
        code_original = record.get("code") or ""
        
        # Get quantity from raw record (will be parsed in read_products())
        quantity_raw = normalized_keys.get("quantity") or normalized_keys.get("qty") or normalized_keys.get("kv") or ""
        
        # Sheets1 faqat: code, quantity, collection, date
        return {
            "code": code_original,
            "code_normalized": normalize_code(code_original),
            "quantity": quantity_raw,  # Will be processed in read_products()
            "collection": normalized_keys.get("collection"),
            "date": normalized_keys.get("date") or normalized_keys.get("sana"),
        }

    def _connect(self):
        """Connect to Google Sheets API"""
        try:
            if not self.sheet_id:
                raise ValueError("GOOGLE_SHEET_ID is not set in config")

            if not self.service_account_file.exists():
                raise FileNotFoundError(
                    f"Service account file not found: {self.service_account_file}\n"
                    "Please create service_account.json file with Google Sheets credentials."
                )

            # Define the scope
            scope = [
                'https://spreadsheets.google.com/feeds',
                'https://www.googleapis.com/auth/drive'
            ]

            # Authenticate and create the client
            creds = Credentials.from_service_account_file(
                str(self.service_account_file),
                scopes=scope
            )
            self.client = gspread.authorize(creds)

            logger.info("Successfully connected to Google Sheets")

        except Exception as e:
            logger.error(f"Error connecting to Google Sheets: {e}")
            raise

    def _get_images_records(self) -> Dict[str, str]:
        """
        Fetch image records from sheets2 synchronously.
        Sheets2 contains only: code, image_url
        Returns: {normalize(code): image_url}
        """
        try:
            # Agar client bo'lmasa, bo'sh dict qaytar
            if not self.client:
                # Client ni yaratishga urinish
                try:
                    self._connect()
                except Exception as e:
                    logger.warning(f"Could not connect to Google Sheets in _get_images_records: {e}")
                    return {}
            
            spreadsheet = self.client.open_by_key(self.sheet_id)
            try:
                worksheet = spreadsheet.worksheet(self.images_sheet_name)
            except Exception as exc:
                logger.error(f"Worksheet '{self.images_sheet_name}' not found: {exc}")
                return {}

            raw_values = worksheet.get_all_values()
            if not raw_values or len(raw_values) < 2:
                return {}

            headers = raw_values[0]
            code_idx = None
            image_idx = None
            
            # Headers ni tekshirish - case-insensitive
            for idx, header in enumerate(headers):
                header_lower = (header or "").strip().lower()
                if header_lower == "code":
                    code_idx = idx
                elif header_lower in ["image_url", "imageurl", "image url", "image"]:
                    image_idx = idx

            if code_idx is None:
                logger.warning("'code' column not found in sheets2")
                return {}
            
            if image_idx is None:
                logger.warning("'image_url' column not found in sheets2")
                # image_idx None bo'lsa ham davom etamiz, lekin image_url bo'sh qoladi

            # Sheets2 faqat: code, image_url
            image_map: Dict[str, str] = {}
            for row in raw_values[1:]:
                if code_idx >= len(row):
                    continue
                code_value = row[code_idx] if code_idx < len(row) else ""
                if not code_value:
                    continue
                
                image_value = ""
                if image_idx is not None and image_idx < len(row):
                    image_value = (row[image_idx] or "").strip()
                
                # Har qanday link formatini qabul qilish (bo'sh bo'lmasa)
                if image_value:
                    # Faqat bo'sh bo'lmagan qiymatni saqlash
                    code_norm = normalize_code(code_value)
                    if code_norm:
                        image_map[code_norm] = image_value
                        logger.debug(f"Mapped code '{code_norm}' to image URL: {image_value[:50]}...")

            logger.info(f"Loaded {len(image_map)} image records from sheets2")
            return image_map

        except Exception as e:
            logger.error(f"Error fetching image records: {e}")
            return {}

    async def _get_records(self) -> List[Dict]:
        """Fetch and cache worksheet records."""
        now = time.time()
        if self._records_cache and (now - self._cache_timestamp) < self._cache_ttl:
            return self._records_cache

        await self._ensure_client()

        def _fetch_records():
            spreadsheet = self.client.open_by_key(self.sheet_id)

            worksheet = None
            target_name = (self.products_sheet_name or "").strip()
            if target_name:
                try:
                    worksheet = spreadsheet.worksheet(target_name)
                    logger.info(f"Using worksheet '{target_name}'")
                except Exception as exc:
                    logger.warning(
                        f"Worksheet '{target_name}' not found: {exc}. Falling back to first sheet."
                    )

            if worksheet is None:
                worksheet = spreadsheet.sheet1
                logger.info(f"Defaulting to worksheet '{worksheet.title}'")

            raw_values = worksheet.get_all_values()
            if not raw_values:
                logger.info("Google Sheets returned no data")
                return []

            headers = raw_values[0]
            data_rows = raw_values[1:]
            normalized_records = []

            for row_values in data_rows:
                # Ensure row has same length as headers
                if len(row_values) < len(headers):
                    row_values = row_values + [""] * (len(headers) - len(row_values))
                elif len(row_values) > len(headers):
                    row_values = row_values[:len(headers)]

                record = {headers[idx]: row_values[idx] for idx in range(len(headers))}
                normalized_records.append(self._normalize_record(record))

            if normalized_records:
                logger.info(f"Available columns in Google Sheets: {list(normalized_records[0].keys())}")

            return normalized_records

        records = await asyncio.to_thread(_fetch_records)
        self._records_cache = records
        self._cache_timestamp = now
        return records

    async def _get_image_records(self) -> Dict[str, str]:
        """
        Fetch and cache image records from sheets2.
        Sheets2 contains only: code, image_url
        """
        now = time.time()
        if self._images_cache and (now - self._images_cache_timestamp) < self._cache_ttl:
            return self._images_cache

        await self._ensure_client()

        def _fetch_image_records():
            spreadsheet = self.client.open_by_key(self.sheet_id)
            try:
                worksheet = spreadsheet.worksheet(self.images_sheet_name)
            except Exception as exc:
                logger.error(f"Worksheet '{self.images_sheet_name}' not found: {exc}")
                return {}

            raw_values = worksheet.get_all_values()
            if not raw_values or len(raw_values) < 2:
                return {}

            headers = raw_values[0]
            code_idx = None
            image_idx = None
            
            # Headers ni tekshirish - case-insensitive
            for idx, header in enumerate(headers):
                header_lower = (header or "").strip().lower()
                if header_lower == "code":
                    code_idx = idx
                elif header_lower in ["image_url", "imageurl", "image url", "image"]:
                    image_idx = idx

            if code_idx is None:
                logger.warning("'code' column not found in sheets2")
                return {}
            
            if image_idx is None:
                logger.warning("'image_url' column not found in sheets2")
                # image_idx None bo'lsa ham davom etamiz, lekin image_url bo'sh qoladi

            # Sheets2 faqat: code, image_url
            image_map: Dict[str, str] = {}
            for row in raw_values[1:]:
                if code_idx >= len(row):
                    continue
                code_value = row[code_idx] if code_idx < len(row) else ""
                if not code_value:
                    continue
                
                image_value = ""
                if image_idx is not None and image_idx < len(row):
                    image_value = (row[image_idx] or "").strip()

                code_norm = normalize_code(code_value)
                if not code_norm:
                    continue

                # image_value bo'sh bo'lsa ham qo'shamiz (default_image uchun)
                image_map[code_norm] = image_value

            logger.info(f"Loaded {len(image_map)} image records from sheets2")
            return image_map

        image_records = await asyncio.to_thread(_fetch_image_records)
        self._images_cache = image_records
        self._images_cache_timestamp = now
        # images_by_code ni yangilash: {normalize(code): image_url}
        self.images_by_code = image_records.copy() if image_records else {}
        return image_records

    async def read_products(self) -> List[Dict]:
        """
        Read products from Google Sheets and keep quantity values exactly as provided.
        No numeric conversions or formatting changes are applied here.
        """
        raw_records = await self._get_records()
        products = []
        
        for row in raw_records:
            qty_original = row.get("quantity")
            # quantity aynan sheetsdagi ko‘rinishda qaytishi kerak
            if qty_original is None:
                qty_str = ""
            else:
                qty_str = str(qty_original).strip()

            row_copy = row.copy()
            row_copy["quantity"] = qty_str
            products.append(row_copy)
        
        return products

    async def get_product_data(self, product_code: str) -> Optional[Dict]:
        """
        Get product data from Google Sheets by product code.
        Supports universal search: exact match, startswith, endswith, or contains.
        
        Args:
            product_code: Product code to search for (e.g., MRC1221, 3209-8)
            
        Returns:
            Dictionary with product data (quantity, collection, date, image_url)
            or None if not found
        """
        # 1) Foydalanuvchi kiritgan kodni normalizatsiya qilish
        user_code_norm = normalize_code(product_code or "")
        if not user_code_norm:
            return None

        try:
            products = await self.read_products()

            matched_rows = []
            for row in products:
                # 2) Google Sheets'dagi har bir row["code"] maydonini normalizatsiya qilish
                row_code_original = row.get("code", "")
                if not row_code_original:
                    continue
                    
                # Sheet'dagi kodni normalizatsiya qilish
                sheet_code_norm = row.get("code_normalized", "")
                if not sheet_code_norm:
                    sheet_code_norm = normalize_code(str(row_code_original))
                
                # 3) Universal qidiruv qoidasi - 4 ta shartdan biri bajarilsa kifoya
                matches = False
                
                # Shart 1: sheet_code_norm == user_code_norm
                if sheet_code_norm == user_code_norm:
                    matches = True
                # Shart 2: sheet_code_norm.startswith(user_code_norm)
                elif sheet_code_norm.startswith(user_code_norm):
                    matches = True
                # Shart 3: sheet_code_norm.endswith(user_code_norm)
                elif sheet_code_norm.endswith(user_code_norm):
                    matches = True
                # Shart 4: user_code_norm sheet_code_norm ichida mavjud bo'lsa
                elif user_code_norm in sheet_code_norm:
                    matches = True
                
                if matches:
                    qty_value = row.get("quantity")
                    qty_str = ""
                    if qty_value is not None:
                        qty_str = str(qty_value).strip()
                    # Row nusxasini yaratish
                    row_copy = row.copy()
                    row_copy['quantity'] = qty_str
                    row_copy['code_original'] = row_code_original  # Original code ni saqlash
                    matched_rows.append(row_copy)

            # 4) Agar matched_rows bo'sh bo'lsa
            if not matched_rows:
                return None

            # 5) Client ni ta'minlash va image_map ni yuklash
            await self._ensure_client()
            if not self.image_map:
                self.image_map = self._get_images_records()

            # 6) Bir xil kodli qatorlar uchun: collection, date
            # Agar bir xil bo'lsa birinchisi, har xil bo'lsa "N/A"
            def collect_value(key: str) -> str:
                values = [p.get(key) for p in matched_rows if p.get(key)]
                if not values:
                    return "N/A"
                unique_values = {v for v in values}
                if len(unique_values) == 1:
                    return values[0]
                return "N/A"

            collection = collect_value("collection")
            date = collect_value("date")

            # Original code ni olish (sheets'dagi kabi)
            original_code = matched_rows[0].get("code_original") or matched_rows[0].get("code") or product_code
            
            # Rasm ulashish - matched_rows tayyor bo'lgandan keyin, RETURN dan oldin
            # image_map ni yangilash (agar bo'sh bo'lsa)
            if not self.image_map:
                self.image_map = self._get_images_records()
                logger.info(f"Reloaded image_map with {len(self.image_map)} records")
            
            for item in matched_rows:
                code = item.get("code_normalized", "")
                image_url = self.image_map.get(code, "")
                item["image_url"] = image_url
                if image_url:
                    logger.debug(f"Found image_url for code '{code}': {image_url[:50]}...")
                else:
                    logger.debug(f"No image_url found for code '{code}'")
            
            return {
                "code": user_code_norm,
                "original_code": original_code,
                "collection": collection,
                "date": date,
                "matched_rows": matched_rows,
            }

        except Exception as e:
            logger.error(f"Error fetching product data: {e}")
            raise

    async def get_product_data_by_collection(self, product_code: str, collection: str) -> Optional[Dict]:
        """
        Get product data from Google Sheets by product code filtered by collection.
        Supports universal search: exact match, startswith, endswith, or contains.
        Only returns products that match the specified collection.
        
        Args:
            product_code: Product code to search for (e.g., MRC1221, 3209-8)
            collection: Collection name to filter by (e.g., "0-start", "1-stage")
            
        Returns:
            Dictionary with product data (quantity, collection, date)
            or None if not found
        """
        # 1) Foydalanuvchi kiritgan kodni normalizatsiya qilish
        user_code_norm = normalize_code(product_code or "")
        if not user_code_norm:
            return None

        try:
            products = await self.read_products()

            matched_rows = []
            for row in products:
                # 2) Collection filter - faqat mos kolleksiyadagi mahsulotlar
                row_collection = row.get("collection", "")
                row_collection_clean = str(row_collection).replace("\u00A0", " ").strip()
                collection_clean = str(collection).replace("\u00A0", " ").strip()
                if row_collection_clean != collection_clean:
                    continue
                
                # 3) Google Sheets'dagi har bir row["code"] maydonini normalizatsiya qilish
                row_code_original = row.get("code", "")
                if not row_code_original:
                    continue
                    
                # Sheet'dagi kodni normalizatsiya qilish
                sheet_code_norm = row.get("code_normalized", "")
                if not sheet_code_norm:
                    sheet_code_norm = normalize_code(str(row_code_original))
                
                # 4) Universal qidiruv qoidasi - 4 ta shartdan biri bajarilsa kifoya
                matches = False
                
                # Shart 1: sheet_code_norm == user_code_norm
                if sheet_code_norm == user_code_norm:
                    matches = True
                # Shart 2: sheet_code_norm.startswith(user_code_norm)
                elif sheet_code_norm.startswith(user_code_norm):
                    matches = True
                # Shart 3: sheet_code_norm.endswith(user_code_norm)
                elif sheet_code_norm.endswith(user_code_norm):
                    matches = True
                # Shart 4: user_code_norm sheet_code_norm ichida mavjud bo'lsa
                elif user_code_norm in sheet_code_norm:
                    matches = True
                
                if matches:
                    qty_value = row.get("quantity")
                    qty_str = ""
                    if qty_value is not None:
                        qty_str = str(qty_value).strip()
                    # Row nusxasini yaratish
                    row_copy = row.copy()
                    row_copy['quantity'] = qty_str
                    row_copy['code_original'] = row_code_original  # Original code ni saqlash
                    matched_rows.append(row_copy)

            # 5) Agar matched_rows bo'sh bo'lsa
            if not matched_rows:
                return None

            # 6) Bir xil kodli qatorlar uchun: collection, date
            # Agar bir xil bo'lsa birinchisi, har xil bo'lsa "N/A"
            def collect_value(key: str) -> str:
                values = [p.get(key) for p in matched_rows if p.get(key)]
                if not values:
                    return "N/A"
                unique_values = {v for v in values}
                if len(unique_values) == 1:
                    return values[0]
                return "N/A"

            collection_value = collect_value("collection")
            date = collect_value("date")

            # Original code ni olish (sheets'dagi kabi)
            original_code = matched_rows[0].get("code_original") or matched_rows[0].get("code") or product_code
            
            return {
                "code": user_code_norm,
                "original_code": original_code,
                "collection": collection_value,
                "date": date,
                "matched_rows": matched_rows,
            }

        except Exception as e:
            logger.error(f"Error fetching product data by collection: {e}")
            raise

    async def get_all_products_by_collection(self, collection: str) -> List[Dict]:
        """
        Get all products from Google Sheets filtered by collection name.
        Case-insensitive comparison.
        
        Args:
            collection: Collection name to filter by (e.g., "0-start", "1-stage")
            
        Returns:
            List of product dictionaries with code, quantity, collection, date
            Empty list if not found
        """
        try:
            products = await self.read_products()
            
            matched_rows = []
            for row in products:
                # Collection filter
                row_collection = row.get("collection", "")
                row_collection_clean = str(row_collection).replace("\u00A0", " ").strip()
                collection_clean = str(collection).replace("\u00A0", " ").strip()
                if row_collection_clean != collection_clean:
                    continue
                
                # Row nusxasini yaratish
                row_code_original = row.get("code", "")
                qty_value = row.get("quantity")
                qty_str = ""
                if qty_value is not None:
                    qty_str = str(qty_value).strip()
                
                row_copy = {
                    "code": row_code_original,
                    "code_original": row_code_original,
                    "quantity": qty_str,
                    "collection": row_collection_clean,
                    "date": row.get("date", ""),
                }
                matched_rows.append(row_copy)
            
            return matched_rows

        except Exception as e:
            logger.error(f"Error fetching all products by collection: {e}")
            return []

    async def download_image(self, url: str) -> Optional[bytes]:
        """
        Download an image from a given URL.

        Args:
            url: Image URL (Google Drive links should already be converted)

        Returns:
            Bytes of the downloaded image or None if download fails
        """
        if not url:
            return None

        try:
            converted_url = self._convert_google_drive_link(url)
            timeout = aiohttp.ClientTimeout(total=30)
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
            }

            async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                async with session.get(converted_url) as response:
                    if response.status != 200:
                        logger.error(f"Failed to download image {converted_url}: HTTP {response.status}")
                        return None

                    content_type = response.headers.get("Content-Type", "")
                    if "image" not in content_type:
                        logger.error(f"URL does not point to an image: {converted_url} ({content_type})")
                        return None

                    image_bytes = await response.read()
                    if not image_bytes:
                        logger.error(f"Downloaded image is empty: {converted_url}")
                        return None

                    return image_bytes
        except Exception as e:
            logger.error(f"Error downloading image {url}: {e}")
            return None

    async def update_image_url(self, product_code: str, image_url: str) -> bool:
        """
        Update image_url in sheets2 for a given product code.
        
        Args:
            product_code: Product code to update (will be normalized)
            image_url: Image URL to set
            
        Returns:
            True if update successful, False otherwise
        """
        try:
            await self._ensure_client()
            product_code_norm = normalize_code(product_code)
            
            if not product_code_norm:
                logger.error(f"Invalid product code: {product_code}")
                return False
            
            def _update_image_url():
                spreadsheet = self.client.open_by_key(self.sheet_id)
                try:
                    worksheet = spreadsheet.worksheet(self.images_sheet_name)
                except Exception as exc:
                    logger.error(f"Worksheet '{self.images_sheet_name}' not found: {exc}")
                    return False
                
                raw_values = worksheet.get_all_values()
                if not raw_values or len(raw_values) < 2:
                    logger.warning("sheets2 is empty or has no data rows")
                    return False
                
                headers = raw_values[0]
                code_idx = None
                image_idx = None
                
                # Find column indices
                for idx, header in enumerate(headers):
                    header_lower = (header or "").strip().lower()
                    if header_lower == "code":
                        code_idx = idx
                    elif header_lower in ["image_url", "imageurl", "image url", "image"]:
                        image_idx = idx
                
                if code_idx is None:
                    logger.error("'code' column not found in sheets2")
                    return False
                
                if image_idx is None:
                    logger.error("'image_url' column not found in sheets2")
                    return False
                
                # Find the row with matching code
                row_to_update = None
                for row_idx, row in enumerate(raw_values[1:], start=2):  # Start from row 2 (1-indexed)
                    if code_idx >= len(row):
                        continue
                    code_value = row[code_idx] if code_idx < len(row) else ""
                    if not code_value:
                        continue
                    
                    code_norm = normalize_code(code_value)
                    if code_norm == product_code_norm:
                        row_to_update = row_idx
                        break
                
                if row_to_update is None:
                    logger.warning(f"Code '{product_code}' not found in sheets2")
                    return False
                
                # Ensure row has enough columns
                current_row = raw_values[row_to_update - 1]  # Convert to 0-indexed
                while len(current_row) <= image_idx:
                    current_row.append("")
                
                # Update the image_url
                current_row[image_idx] = image_url
                
                # Update the row in the sheet
                range_name = f"{self.images_sheet_name}!{row_to_update}:{row_to_update}"
                worksheet.update(range_name, [current_row], value_input_option='RAW')
                
                logger.info(f"Updated image_url for code '{product_code}' in sheets2")
                
                # Invalidate cache
                self._images_cache = None
                self._images_cache_timestamp = 0.0
                
                return True
            
            return await asyncio.to_thread(_update_image_url)
            
        except Exception as e:
            logger.error(f"Error updating image_url in sheets2: {e}")
            return False