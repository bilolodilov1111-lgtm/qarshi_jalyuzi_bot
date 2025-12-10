import asyncio
import base64
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import openai

from config import OPENAI_API_KEY, OPENAI_MODEL

logger = logging.getLogger(__name__)

# AI Generatsiya uchun USER PROMPT (vizual natija yaratishga yo'naltirilgan)
AI_GENERATION_USER_PROMPT = """Foydalanuvchi yuborgan 1-rasm — xona derazasi.
2-rasm — jalyuzi modeli.

Jalyuzi modelini derazaga O'RNATILGAN HOLATDA tasavvur qilib,
rang uyg'unligi, uslub, proporsiya va amaliy jihatdan tahlil qil.

Faqat vizual natijani va dizayn tavsiyasini yoz."""


@dataclass
class AIResult:
    image_bytes: Optional[bytes]
    description: Optional[str]


TMP_DIR = Path("tmp")


class OpenAIVisionService:
    """Service to interact with OpenAI Responses API for vision generation."""

    def __init__(self) -> None:
        if not OPENAI_API_KEY:
            logger.error("OPENAI_API_KEY is missing. Set it in the .env file.")
            raise ValueError("OPENAI_API_KEY is required")

        self.model = OPENAI_MODEL or "gpt-4o-mini"
        openai.api_key = OPENAI_API_KEY

        logger.info("OpenAI Vision Service initialized with model %s", self.model)

    async def generate_from_images(
        self,
        room_bytes: bytes,
        model_bytes: bytes,
    ) -> AIResult:
        """Generate blended image using OpenAI API with two user-provided images."""
        logger.info("Preparing OpenAI request for AI generation | model=%s", self.model)
        
        # Rasmlar mavjudligini tekshirish
        if not room_bytes or len(room_bytes) == 0:
            logger.error("CRITICAL: room_bytes is empty!")
            raise ValueError("Room image bytes cannot be empty")
        if not model_bytes or len(model_bytes) == 0:
            logger.error("CRITICAL: model_bytes is empty!")
            raise ValueError("Model image bytes cannot be empty")
        
        logger.info("Images received | room_size=%d bytes | model_size=%d bytes", len(room_bytes), len(model_bytes))

        room_b64 = self._encode_image(room_bytes)
        model_b64 = self._encode_image(model_bytes)
        
        # Base64 encoding muvaffaqiyatli bo'lganini tekshirish
        if not room_b64 or len(room_b64) == 0:
            logger.error("CRITICAL: room_b64 encoding failed!")
            raise ValueError("Room image base64 encoding failed")
        if not model_b64 or len(model_b64) == 0:
            logger.error("CRITICAL: model_b64 encoding failed!")
            raise ValueError("Model image base64 encoding failed")
        
        logger.info("Images encoded | room_b64_length=%d | model_b64_length=%d", len(room_b64), len(model_b64))

        TMP_DIR.mkdir(parents=True, exist_ok=True)
        (TMP_DIR / "room.png").write_bytes(room_bytes)
        (TMP_DIR / "model.png").write_bytes(model_bytes)

        try:
            response = await asyncio.to_thread(
                self._send_generation_request,
                room_b64,
                model_b64,
            )
        except Exception as exc:
            logger.error("OpenAI generation request failed: %s", exc, exc_info=True)
            raise

        return self._parse_response(response)

    def _send_generation_request(self, room_b64: str, model_b64: str):
        """Send generation request to OpenAI with two images."""
        logger.info("Sending AI generation request to OpenAI...")
        
        # Eski OpenAI SDK da rasm bilan ishlash uchun to'g'ri format
        # content ichida list formatida yuborilishi kerak
        # Har bir rasm image_url formatida bo'lishi kerak
        user_content = [
            {
                "type": "text",
                "text": AI_GENERATION_USER_PROMPT
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{room_b64}"
                }
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{model_b64}"
                }
            }
        ]
        
        messages = [
            {
                "role": "user",
                "content": user_content
            }
        ]
        
        # Log: rasm va matn borligini tekshirish
        has_text = any(item.get("type") == "text" for item in user_content)
        has_image = any(item.get("type") == "image_url" for item in user_content)
        image_count = sum(1 for item in user_content if item.get("type") == "image_url")
        logger.info("OpenAI request prepared | has_text=%s | has_image=%s | image_count=%d", has_text, has_image, image_count)
        
        # Rasm yuborilayotganini qo'shimcha tekshirish
        if not has_image:
            logger.error("CRITICAL: No images found in request content!")
            raise ValueError("Images must be included in the request")
        
        if image_count < 2:
            logger.warning("Only %d image(s) found, expected 2", image_count)
        
        try:
            # GPT-4o yoki gpt-4o-mini Vision modellari rasm bilan ishlashni qo'llab-quvvatlaydi
            # Eski SDK da ChatCompletion API ishlatiladi
            # MUHIM: Eski SDK da rasm bilan ishlash uchun model "gpt-4o" yoki "gpt-4o-mini" bo'lishi kerak
            response = openai.ChatCompletion.create(
                model="gpt-4o-mini",  # Vision qo'llab-quvvatlaydigan model
                messages=messages,
                temperature=0.7,
                max_tokens=1000,
            )
            
            # Eski SDK formatiga moslashtirish
            class MockResponse:
                def __init__(self, text_content):
                    class MockOutput:
                        def __init__(self, text):
                            class MockContent:
                                def __init__(self, text_val):
                                    self.type = "output_text"
                                    self.text = text_val
                            self.content = [MockContent(text)]
                    self.output = [MockOutput(text_content)]
            
            text_content = response.choices[0].message.content if response.choices else "Generatsiya yakunlandi."
            logger.info("OpenAI response received | response_length=%d | first_100_chars=%s", 
                       len(text_content) if text_content else 0,
                       (text_content[:100] + "...") if text_content and len(text_content) > 100 else text_content)
            return MockResponse(text_content)
        except Exception as exc:
            logger.error("OpenAI generation request failed: %s | exc_type=%s", exc, type(exc).__name__, exc_info=True)
            raise

    async def generate_from_image_and_text(
        self,
        image_bytes: bytes,
        text_prompt: str,
    ) -> AIResult:
        """Generate result using OpenAI Vision API with one image and text prompt."""
        logger.info("Preparing OpenAI Vision request for AI generation | model=%s", self.model)
        
        # Rasm mavjudligini tekshirish
        if not image_bytes or len(image_bytes) == 0:
            logger.error("CRITICAL: image_bytes is empty!")
            raise ValueError("Image bytes cannot be empty")
        
        if not text_prompt or not text_prompt.strip():
            logger.error("CRITICAL: text_prompt is empty!")
            raise ValueError("Text prompt cannot be empty")
        
        logger.info("Image and text received | image_size=%d bytes | prompt_length=%d", len(image_bytes), len(text_prompt))

        image_b64 = self._encode_image(image_bytes)
        
        # Base64 encoding muvaffaqiyatli bo'lganini tekshirish
        if not image_b64 or len(image_b64) == 0:
            logger.error("CRITICAL: image_b64 encoding failed!")
            raise ValueError("Image base64 encoding failed")
        
        logger.info("Image encoded | image_b64_length=%d", len(image_b64))

        TMP_DIR.mkdir(parents=True, exist_ok=True)
        (TMP_DIR / "ai_gen_image.png").write_bytes(image_bytes)

        try:
            response = await asyncio.to_thread(
                self._send_vision_request,
                image_b64,
                text_prompt,
            )
        except Exception as exc:
            logger.error("OpenAI Vision generation request failed: %s", exc, exc_info=True)
            raise

        return self._parse_response(response)

    def _send_vision_request(self, image_b64: str, text_prompt: str):
        """Send vision request to OpenAI with one image and text prompt."""
        logger.info("Sending AI Vision request to OpenAI...")
        
        # OpenAI Vision API format: image + text together
        user_content = [
            {
                "type": "text",
                "text": text_prompt
            },
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{image_b64}"
                }
            }
        ]
        
        messages = [
            {
                "role": "user",
                "content": user_content
            }
        ]
        
        # Log: rasm va matn borligini tekshirish
        has_text = any(item.get("type") == "text" for item in user_content)
        has_image = any(item.get("type") == "image_url" for item in user_content)
        image_count = sum(1 for item in user_content if item.get("type") == "image_url")
        logger.info("OpenAI Vision request prepared | has_text=%s | has_image=%s | image_count=%d", has_text, has_image, image_count)
        
        # Rasm yuborilayotganini qo'shimcha tekshirish
        if not has_image:
            logger.error("CRITICAL: No images found in Vision request content!")
            raise ValueError("Image must be included in the Vision request")
        
        if not has_text:
            logger.error("CRITICAL: No text prompt found in Vision request content!")
            raise ValueError("Text prompt must be included in the Vision request")
        
        try:
            # GPT-4o yoki gpt-4o-mini Vision modellari rasm bilan ishlashni qo'llab-quvvatlaydi
            response = openai.ChatCompletion.create(
                model="gpt-4o-mini",  # Vision qo'llab-quvvatlaydigan model
                messages=messages,
                temperature=0.7,
                max_tokens=1000,
            )
            
            # Eski SDK formatiga moslashtirish
            class MockResponse:
                def __init__(self, text_content):
                    class MockOutput:
                        def __init__(self, text):
                            class MockContent:
                                def __init__(self, text_val):
                                    self.type = "output_text"
                                    self.text = text_val
                            self.content = [MockContent(text)]
                    self.output = [MockOutput(text_content)]
            
            text_content = response.choices[0].message.content if response.choices else "Generatsiya yakunlandi."
            logger.info("OpenAI Vision response received | response_length=%d | first_100_chars=%s", 
                       len(text_content) if text_content else 0,
                       (text_content[:100] + "...") if text_content and len(text_content) > 100 else text_content)
            return MockResponse(text_content)
        except Exception as exc:
            logger.error("OpenAI Vision request failed: %s | exc_type=%s", exc, type(exc).__name__, exc_info=True)
            raise

    async def ai_generate_answer(
        self,
        text: Optional[str] = None,
        image_bytes: Optional[bytes] = None,
    ) -> str:
        """Generate textual answer for general questions."""
        if not text and not image_bytes:
            raise ValueError("Matn yoki rasm bo'lishi shart.")

        messages = []
        if text:
            messages.append({"role": "user", "content": text})
        elif image_bytes:
            # Eski SDK da rasm bilan ishlash qiyin, faqat matn qo'llab-quvvatlanadi
            logger.warning("Image-only requests not fully supported in old SDK, using text fallback")
            messages.append({"role": "user", "content": "Rasm tahlil qilish"})

        logger.info("Sending general question to OpenAI | has_text=%s | has_image=%s", bool(text), bool(image_bytes))

        try:
            response = await asyncio.to_thread(
                openai.ChatCompletion.create,
                model="gpt-4o-mini",
                messages=messages,
                temperature=0.4,
            )
        except Exception as exc:
            logger.error("OpenAI QA request failed: %s", exc, exc_info=True)
            raise

        return self._extract_text_from_chat(response)

    def _parse_response(self, response) -> AIResult:
        logger.info("Parsing OpenAI response payload...")
        image_bytes: Optional[bytes] = None
        description_parts: list[str] = []

        outputs = getattr(response, "output", []) or []
        for output in outputs:
            contents = getattr(output, "content", []) or []
            for content in contents:
                content_type = getattr(content, "type", None)
                if content_type == "output_image":
                    image_obj = getattr(content, "image", None)
                    b64_payload = getattr(image_obj, "base64", None) if image_obj else None
                    if b64_payload:
                        try:
                            image_bytes = base64.b64decode(b64_payload)
                        except Exception as decode_error:
                            logger.error("Failed to decode OpenAI image: %s", decode_error)
                elif content_type == "output_text":
                    text_obj = getattr(content, "text", None)
                    if isinstance(text_obj, str):
                        description_parts.append(text_obj.strip())

        if image_bytes:
            TMP_DIR.mkdir(parents=True, exist_ok=True)
            (TMP_DIR / "result.png").write_bytes(image_bytes)

        description = "\n".join(description_parts).strip() if description_parts else None

        logger.info(
            "OpenAI response parsed | has_image=%s | has_text=%s",
            bool(image_bytes),
            bool(description),
        )

        return AIResult(image_bytes=image_bytes, description=description)

    def _extract_text(self, response) -> str:
        parts: list[str] = []
        outputs = getattr(response, "output", []) or []
        for output in outputs:
            contents = getattr(output, "content", []) or []
            for content in contents:
                if getattr(content, "type", None) == "output_text":
                    text_obj = getattr(content, "text", None)
                    if isinstance(text_obj, str):
                        parts.append(text_obj.strip())

        return "\n\n".join(parts).strip() if parts else "Javob topilmadi."

    def _extract_text_from_chat(self, response) -> str:
        """Extract text from ChatCompletion response (old SDK format)."""
        try:
            if hasattr(response, "choices") and response.choices:
                choice = response.choices[0]
                # Eski SDK da choice dict yoki object bo'lishi mumkin
                if isinstance(choice, dict):
                    message = choice.get("message", {})
                    content = message.get("content", "") if isinstance(message, dict) else getattr(message, "content", "")
                else:
                    message = getattr(choice, "message", None)
                    content = getattr(message, "content", "") if message else ""
                
                if content:
                    return content.strip()
        except Exception as exc:
            logger.error("Failed to extract text from ChatCompletion response: %s", exc)
        
        return "Javob topilmadi."

    @staticmethod
    def _encode_image(data: bytes) -> str:
        if not data:
            raise ValueError("Image data is empty.")
        return base64.b64encode(data).decode("utf-8")

    @staticmethod
    def _image_content(b64_data: str) -> dict:
        return {
            "type": "input_image",
            "image_url": f"data:image/png;base64,{b64_data}",
        }


_service_instance: Optional[OpenAIVisionService] = None


def get_openai_service() -> OpenAIVisionService:
    global _service_instance
    if _service_instance is None:
        _service_instance = OpenAIVisionService()
    return _service_instance

