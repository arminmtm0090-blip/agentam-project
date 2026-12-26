import json
import os
import re
import time
from typing import Any, Dict, List, Tuple

import httpx
from dotenv import load_dotenv
from google import genai

load_dotenv(override=True)

DEFAULT_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.5-flash-lite",
]

DEFAULT_FREEMODEL_BASE_URL = "https://freemodel.in/v1"
DEFAULT_FREEMODEL_MODELS = [
    "deepseek-v4.1-flash-1017",
    "claude-haiku-5.5",
    "gpt-6.2-astra",
]


def _clean_env(name: str, default: str = "") -> str:
    load_dotenv(override=True)
    raw = os.getenv(name, default).strip()
    if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
        raw = raw[1:-1].strip()
    return raw


def get_provider() -> str:
    provider = _clean_env("LLM_PROVIDER").lower()
    if provider:
        return provider
    if _clean_env("OPENAI_COMPAT_API_KEY") or _clean_env("FREEMODEL_API_KEY") or _clean_env("API_TOKEN"):
        return "freemodel"
    return "gemini"


def get_gemini_key() -> str:
    key = _clean_env("GEMINI_API_KEY")
    return "" if key == "your_gemini_api_key_here" else key


def get_openai_compat_config() -> Tuple[str, str, List[str]]:
    api_key = (
        _clean_env("OPENAI_COMPAT_API_KEY")
        or _clean_env("FREEMODEL_API_KEY")
        or _clean_env("API_TOKEN")
    )
    base_url = _clean_env("OPENAI_COMPAT_BASE_URL", DEFAULT_FREEMODEL_BASE_URL).rstrip("/")
    env_models = _clean_env("OPENAI_COMPAT_MODELS")
    primary_model = _clean_env("OPENAI_COMPAT_MODEL")

    models: List[str] = []
    if env_models:
        models = [m.strip() for m in env_models.split(",") if m.strip()]
    if primary_model and primary_model not in models:
        models.insert(0, primary_model)
    if not models:
        models = list(DEFAULT_FREEMODEL_MODELS)
    return api_key, base_url, models


def get_gemini_models() -> List[str]:
    env_models = _clean_env("GEMINI_MODELS")
    if env_models:
        parsed = [m.strip() for m in env_models.split(",") if m.strip()]
        if parsed:
            return parsed
    return DEFAULT_GEMINI_MODELS


def get_active_api_status() -> Dict[str, Any]:
    provider = get_provider()
    if provider in ("openai_compatible", "freemodel"):
        api_key, base_url, models = get_openai_compat_config()
        provider_label = "FreeModel" if ("freemodel" in base_url.lower() or provider == "freemodel") else "OpenAI-Compatible"
        return {"active": bool(api_key), "provider": provider_label, "model": models[0]}
    return {"active": bool(get_gemini_key()), "provider": "Gemini", "model": get_gemini_models()[0]}


def _extract_json(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        try:
            return json.loads(fence_match.group(1))
        except json.JSONDecodeError:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    return json.loads(cleaned)


class MultiProviderLLMClient:
    """کلاینت هوشمند با پشتیبانی از FreeModel، APIهای سازگار با OpenAI و Gemini."""

    def generate_json(self, prompt: str) -> Tuple[Dict[str, Any], str]:
        provider = get_provider()
        if provider in ("openai_compatible", "freemodel"):
            return self._call_openai_compatible(prompt)
        return self._call_gemini(prompt)

    def _call_gemini(self, prompt: str) -> Tuple[Dict[str, Any], str]:
        api_key = get_gemini_key()
        if not api_key:
            raise RuntimeError("NO_API_KEY")

        client = genai.Client(api_key=api_key)
        models = get_gemini_models()
        last_error = None

        for model_name in models:
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                    )
                    text = getattr(response, "text", "") or ""
                    if not text.strip():
                        raise ValueError("پاسخ خالی از مدل دریافت شد.")
                    return _extract_json(text), model_name
                except Exception as exc:
                    last_error = exc
                    err_str = str(exc)
                    if "503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    break

        raise RuntimeError(f"خطا در ارتباط با Gemini: {last_error}")

    def _call_openai_compatible(self, prompt: str) -> Tuple[Dict[str, Any], str]:
        api_key, base_url, models = get_openai_compat_config()
        if not api_key:
            raise RuntimeError("NO_API_KEY")

        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        last_error: Any = None

        with httpx.Client(timeout=90.0) as client:
            for model_name in models:
                payload = {
                    "model": model_name,
                    "messages": [
                        {"role": "system", "content": "همیشه فقط و فقط JSON معتبر به زبان فارسی برگردان."},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.4,
                }
                for attempt in range(2):
                    try:
                        resp = client.post(url, headers=headers, json=payload)
                        if resp.status_code in (429, 500, 502, 503, 504):
                            last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                            time.sleep(1.5 * (attempt + 1))
                            continue
                        if resp.status_code >= 400:
                            last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
                            break
                        data = resp.json()
                        choices = data.get("choices") or []
                        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
                        if not text.strip():
                            raise ValueError("پاسخ خالی از مدل دریافت شد.")
                        return _extract_json(text), model_name
                    except Exception as exc:
                        last_error = exc
                        time.sleep(1.0 * (attempt + 1))

        raise RuntimeError(f"خطا در ارتباط با API ({base_url}): {last_error}")


llm_client = MultiProviderLLMClient()


class ExamDesignerAgent:
    """ایجنت تحلیل جزوه و طراحی آزمون ساختاریافته."""

    def run(self, course_name: str, lecture_text: str, weights: List[float], style: str) -> Dict[str, Any]:
        trimmed_text = lecture_text[:18000]
        total_score = round(sum(weights), 2)
        weights_str = ", ".join(str(w) for w in weights)

        prompt = f"""
تو یک استاد دانشگاه حرفه‌ای و طراح آزمون هستی.
بر اساس متن جزوه زیر برای درس «{course_name}»، دقیقاً {len(weights)} سوال با بارم‌های [{weights_str}] (جمع کل: {total_score}) و با سبک «{style}» طراحی کن.

خروجی را **فقط و فقط** به صورت یک JSON معتبر با ساختار زیر برگردان (بدون هیچ متن اضافه‌ای):
{{
  "course_name": "{course_name}",
  "total_score": {total_score},
  "summary_topics": ["مبحث ۱", "مبحث ۲", "مبحث ۳"],
  "questions": [
    {{
      "number": 1,
      "score": {weights[0] if weights else 2},
      "question_type": "تشریحی / تستی / تحلیلی",
      "question": "متن سوال به زبان فارسی روان و دقیق",
      "answer": "پاسخنامه تشریحی و کامل"
    }}
  ]
}}

متن جزوه:
{trimmed_text}
"""
        try:
            data, model_used = llm_client.generate_json(prompt)
            data["model_used"] = model_used
            return data
        except RuntimeError as e:
            if str(e) == "NO_API_KEY":
                return self._demo_exam(course_name, weights, total_score)
            raise

    def _demo_exam(self, course_name: str, weights: List[float], total_score: float) -> Dict[str, Any]:
        questions = [
            {
                "number": idx,
                "score": w,
                "question_type": "تشریحی (حالت نمایشی)",
                "question": f"سوال نمونه شماره {idx} از درس {course_name} (برای فعال‌سازی هوش مصنوعی، کلید API را در فایل .env قرار دهید).",
                "answer": "پس از وارد کردن کلید API در فایل .env، پاسخنامه واقعی بر اساس جزوه شما تولید می‌شود.",
            }
            for idx, w in enumerate(weights, start=1)
        ]
        return {
            "course_name": course_name,
            "total_score": total_score,
            "summary_topics": ["مفاهیم پایه جزوه", "تحلیل ساختارها", "کاربردهای عملی"],
            "questions": questions,
            "model_used": "demo-mode",
        }


class EducationalContentAgent:
    """عامل هوشمند خلاصه‌سازی و تبدیل جزوه به ۶ قالب محتوای آموزشی بر اساس سطح کاربر."""

    def run(self, course_name: str, lecture_text: str, level: str = "متوسط") -> Dict[str, Any]:
        trimmed_text = lecture_text[:18000]
        level_guide = {
            "مبتدی": "توضیحات بسیار ساده، شهودی، بدون اصطلاحات سنگین و مناسب کسی که اولین بار با مبحث آشنا می‌شود.",
            "متوسط": "تعادل بین سادگی و دقت علمی، مناسب دانشجویی که می‌خواهد هم مفهوم را بفهمد و هم برای امتحان آماده شود.",
            "دانشگاهی": "دقیق، علمی، ساختاریافته با اصطلاحات تخصصی استاندارد و عمق تحلیلی بالا.",
        }.get(level, "متعادل و آموزشی")

        prompt = f"""
تو یک عامل هوشمند تبدیل جزوه دانشگاهی به محتوای آموزشی هستی.
درس: «{course_name}»
سطح توضیحات انتخاب‌شده توسط کاربر: «{level}» ({level_guide})

متن جزوه زیر را تحلیل کن و آن را به ۶ بخش آموزشی ساختاریافته تبدیل کن.
خروجی را **فقط و فقط** به صورت یک JSON معتبر با ساختار دقیق زیر به زبان فارسی برگردان:
{{
  "course_name": "{course_name}",
  "level": "{level}",
  "simple_summary": "خلاصه ساده و روان برای مبتدی (۲ تا ۳ پاراگراف شفاف)",
  "technical_summary": "خلاصه تخصصی و علمی با کلیدواژه‌های دقیق دانشگاهی",
  "difficult_concepts": [
    {{
      "concept": "نام مفهوم دشوار",
      "explanation": "توضیح شفاف و گام‌به‌گام متناسب با سطح {level}"
    }}
  ],
  "examples": [
    "مثال کاربردی و قابل فهم شماره ۱",
    "مثال کاربردی و قابل فهم شماره ۲",
    "مثال کاربردی و قابل فهم شماره ۳"
  ],
  "exam_tips": [
    "نکته امتحانی و پرتکرار شماره ۱",
    "نکته امتحانی و پرتکرار شماره ۲",
    "نکته امتحانی و پرتکرار شماره ۳"
  ],
  "glossary": [
    {{
      "term": "اصطلاح تخصصی",
      "definition": "تعریف کوتاه، دقیق و قابل فهم"
    }}
  ]
}}

متن جزوه:
{trimmed_text}
"""
        try:
            data, model_used = llm_client.generate_json(prompt)
            data["model_used"] = model_used
            return data
        except RuntimeError as e:
            if str(e) == "NO_API_KEY":
                return self._demo_content(course_name, level)
            raise

    def _demo_content(self, course_name: str, level: str) -> Dict[str, Any]:
        return {
            "course_name": course_name,
            "level": level,
            "simple_summary": f"این خروجی نمایشی برای درس «{course_name}» در سطح «{level}» است. کلید API خود را در فایل .env وارد کنید تا متن جزوه شما تحلیل شود.",
            "technical_summary": f"خلاصه تخصصی درس «{course_name}» پس از وارد کردن کلید API در فایل .env تولید خواهد شد.",
            "difficult_concepts": [
                {
                    "concept": "مفهوم کلیدی نمونه",
                    "explanation": "توضیح مرحله‌به‌مرحله این مفهوم پس از فعال‌سازی API تولید می‌شود.",
                }
            ],
            "examples": [
                "مثال کاربردی اول پس از فعال‌سازی API",
                "مثال کاربردی دوم پس از فعال‌سازی API",
            ],
            "exam_tips": [
                "نکات امتحانی کلیدی فصل پس از اتصال API استخراج می‌شوند.",
            ],
            "glossary": [
                {"term": "اصطلاح نمونه", "definition": "تعریف دقیق اصطلاح پس از فعال‌سازی API."}
            ],
            "model_used": "demo-mode",
        }


exam_agent = ExamDesignerAgent()
educational_agent = EducationalContentAgent()
