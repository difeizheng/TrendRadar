# coding=utf-8
"""
AI 翻译器模块

对推送内容进行多语言翻译
基于 LiteLLM 统一接口，支持 100+ AI 提供商
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List

from trendradar.ai.client import AIClient
from trendradar.ai.prompt_loader import load_prompt_template
from trendradar.ai.cache import TranslationCache


@dataclass
class TranslationResult:
    """翻译结果"""
    translated_text: str = ""       # 翻译后的文本
    original_text: str = ""         # 原始文本
    success: bool = False           # 是否成功
    error: str = ""                 # 错误信息


@dataclass
class BatchTranslationResult:
    """批量翻译结果"""
    results: List[TranslationResult] = field(default_factory=list)
    success_count: int = 0
    fail_count: int = 0
    total_count: int = 0
    prompt: str = ""                # debug: 发送给 AI 的完整 prompt
    raw_response: str = ""          # debug: AI 原始响应
    parsed_count: int = 0           # debug: AI 响应解析出的条目数


class AITranslator:
    """AI 翻译器"""

    def __init__(self, translation_config: Dict[str, Any], ai_config: Dict[str, Any], cache: TranslationCache = None):
        """
        初始化 AI 翻译器

        Args:
            translation_config: AI 翻译配置 (AI_TRANSLATION)
            ai_config: AI 模型配置（LiteLLM 格式）
            cache: 翻译缓存实例（可选）
        """
        self.translation_config = translation_config
        self.ai_config = ai_config
        self.cache = cache

        # 翻译配置
        self.enabled = translation_config.get("ENABLED", False)
        self.target_language = translation_config.get("LANGUAGE", "English")
        self.scope = translation_config.get("SCOPE", {"HOTLIST": True, "RSS": True, "STANDALONE": True})

        # 创建 AI 客户端（基于 LiteLLM）
        self.client = AIClient(ai_config)

        # 加载提示词模板
        self.system_prompt, self.user_prompt_template = load_prompt_template(
            translation_config.get("PROMPT_FILE", "ai_translation_prompt.txt"),
            label="翻译",
        )

    def translate(self, text: str) -> TranslationResult:
        """
        翻译单条文本

        Args:
            text: 要翻译的文本

        Returns:
            TranslationResult: 翻译结果
        """
        result = TranslationResult(original_text=text)

        if not self.enabled:
            result.error = "翻译功能未启用"
            return result

        if not self.client.api_key:
            result.error = "未配置 AI API Key"
            return result

        if not text or not text.strip():
            result.translated_text = text
            result.success = True
            return result

        try:
            # 构建提示词
            user_prompt = self.user_prompt_template
            user_prompt = user_prompt.replace("{target_language}", self.target_language)
            user_prompt = user_prompt.replace("{content}", text)

            # 调用 AI API
            response = self._call_ai(user_prompt)
            result.translated_text = response.strip()
            result.success = True

        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            if len(error_msg) > 100:
                error_msg = error_msg[:100] + "..."
            result.error = f"翻译失败 ({error_type}): {error_msg}"

        return result

    def translate_batch(self, texts: List[str]) -> BatchTranslationResult:
        """
        批量翻译文本（支持缓存 + 分块调用，最小化 AI token 消耗）

        Args:
            texts: 要翻译的文本列表

        Returns:
            BatchTranslationResult: 批量翻译结果
        """
        batch_result = BatchTranslationResult(total_count=len(texts))

        if not self.enabled:
            for text in texts:
                batch_result.results.append(TranslationResult(
                    original_text=text,
                    error="翻译功能未启用"
                ))
            batch_result.fail_count = len(texts)
            return batch_result

        if not self.client.api_key:
            for text in texts:
                batch_result.results.append(TranslationResult(
                    original_text=text,
                    error="未配置 AI API Key"
                ))
            batch_result.fail_count = len(texts)
            return batch_result

        if not texts:
            return batch_result

        # 初始化结果列表
        for text in texts:
            batch_result.results.append(TranslationResult(original_text=text))

        # 处理空文本
        non_empty_indices = []
        non_empty_texts = []
        for i, text in enumerate(texts):
            if text and text.strip():
                non_empty_indices.append(i)
                non_empty_texts.append(text)
            else:
                batch_result.results[i].translated_text = text
                batch_result.results[i].success = True
                batch_result.success_count += 1

        if not non_empty_texts:
            return batch_result

        # 缓存命中检查
        cached = self.cache.get_cached(non_empty_texts) if self.cache else {}
        for orig_idx, translated in cached.items():
            batch_result.results[orig_idx].translated_text = translated
            batch_result.results[orig_idx].success = True
            batch_result.success_count += 1

        # 筛选未命中的文本
        uncached_indices = [i for i in non_empty_indices if i not in cached]
        uncached_texts = [non_empty_texts[non_empty_indices.index(i)] for i in uncached_indices]

        if not uncached_texts:
            print(f"[翻译] 全部命中缓存 ({len(texts)} 条)")
            return batch_result

        print(f"[翻译] 缓存命中 {len(cached)}/{len(non_empty_texts)} 条，发送 {len(uncached_texts)} 条新文本")

        # 分块翻译未命中的文本
        chunk_size = getattr(self, '_chunk_size', 20)
        chunks = []
        for i in range(0, len(uncached_texts), chunk_size):
            chunk_texts = uncached_texts[i:i + chunk_size]
            chunk_indices = uncached_indices[i:i + chunk_size]
            chunks.append((chunk_indices, chunk_texts))

        if len(chunks) > 1:
            print(f"[翻译] 分 {len(chunks)} 块翻译，每块最多 {chunk_size} 条")

        for chunk_idx, (indices, texts_chunk) in enumerate(chunks, 1):
            try:
                batch_content = self._format_batch_content(texts_chunk)
                user_prompt = self.user_prompt_template
                user_prompt = user_prompt.replace("{target_language}", self.target_language)
                user_prompt = user_prompt.replace("{content}", batch_content)

                response = self._call_ai(user_prompt)
                translated_texts, raw_parsed_count = self._parse_batch_response(response, len(texts_chunk))

                for idx, translated in zip(indices, translated_texts):
                    batch_result.results[idx].translated_text = translated
                    batch_result.results[idx].success = True
                    batch_result.success_count += 1
                    batch_result.parsed_count += 1
                    # 存入缓存
                    if self.cache and translated:
                        self.cache.save(texts_chunk[indices.index(idx)], translated)

            except Exception as chunk_err:
                # 分块失败时，逐条重试
                print(f"[翻译] 第 {chunk_idx} 块翻译失败（{len(texts_chunk)} 条），逐条重试...")
                for idx, text in zip(indices, texts_chunk):
                    try:
                        user_prompt = self.user_prompt_template
                        user_prompt = user_prompt.replace("{target_language}", self.target_language)
                        user_prompt = user_prompt.replace("{content}", text)
                        response = self._call_ai(user_prompt)
                        translated = response.strip()
                        batch_result.results[idx].translated_text = translated
                        batch_result.results[idx].success = True
                        batch_result.success_count += 1
                        batch_result.parsed_count += 1
                        # 存入缓存
                        if self.cache and translated:
                            self.cache.save(text, translated)
                    except Exception:
                        error_msg = f"批量翻译失败: {type(chunk_err).__name__}: {str(chunk_err)[:100]}"
                        batch_result.results[idx].error = error_msg
                        batch_result.fail_count += 1

        # 定期清理过期缓存
        if self.cache:
            self.cache.cleanup_expired()
            stats = self.cache.get_stats()
            print(f"[翻译] 缓存状态: {stats['total']} 条记录")

        return batch_result

    def _format_batch_content(self, texts: List[str]) -> str:
        """格式化批量翻译内容"""
        lines = []
        for i, text in enumerate(texts, 1):
            lines.append(f"[{i}] {text}")
        return "\n".join(lines)

    def _parse_batch_response(self, response: str, expected_count: int) -> tuple:
        """
        解析批量翻译响应

        Args:
            response: AI 响应文本
            expected_count: 期望的翻译数量

        Returns:
            tuple: (翻译结果列表, AI 原始解析出的条目数)
        """
        results = []
        lines = response.strip().split("\n")

        current_idx = None
        current_text = []

        for line in lines:
            # 尝试匹配 [数字] 格式
            stripped = line.strip()
            if stripped.startswith("[") and "]" in stripped:
                bracket_end = stripped.index("]")
                try:
                    idx = int(stripped[1:bracket_end])
                    # 保存之前的内容
                    if current_idx is not None:
                        results.append((current_idx, "\n".join(current_text).strip()))
                    current_idx = idx
                    current_text = [stripped[bracket_end + 1:].strip()]
                except ValueError:
                    if current_idx is not None:
                        current_text.append(line)
            else:
                if current_idx is not None:
                    current_text.append(line)

        # 保存最后一条
        if current_idx is not None:
            results.append((current_idx, "\n".join(current_text).strip()))

        # 按索引排序并提取文本
        results.sort(key=lambda x: x[0])
        translated = [text for _, text in results]
        raw_parsed_count = len(translated)

        # 如果解析结果数量不匹配，尝试简单按行分割
        if len(translated) != expected_count:
            # 回退：按行分割（去除编号）
            translated = []
            for line in lines:
                stripped = line.strip()
                if stripped.startswith("[") and "]" in stripped:
                    bracket_end = stripped.index("]")
                    translated.append(stripped[bracket_end + 1:].strip())
                elif stripped:
                    translated.append(stripped)
            raw_parsed_count = len(translated)

        # 确保返回正确数量
        while len(translated) < expected_count:
            translated.append("")

        return translated[:expected_count], raw_parsed_count

    def _call_ai(self, user_prompt: str) -> str:
        """调用 AI API（使用 LiteLLM）"""
        messages = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.append({"role": "user", "content": user_prompt})

        return self.client.chat(messages)
