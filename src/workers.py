import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from difflib import SequenceMatcher
from PyQt6.QtCore import QThread, pyqtSignal
import api_request


DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAY = 1.0
MAX_RETRY_DELAY = 10.0


class TranslationInterrupted(Exception):
    """Raised internally when the user stops an AI translation run."""


class TranslatorWorker(QThread):
    finished = pyqtSignal(int, str, dict, bool)
    process_finished = pyqtSignal()
    log_signal = pyqtSignal(str)

    def __init__(self, data_rows, ai_settings):
        super().__init__()
        self.data_rows = data_rows
        self.ai_settings = ai_settings
        self.context_cache = {}
        self.failed_indices = []

    def get_int_setting(self, key, default, minimum, maximum):
        try:
            value = int(self.ai_settings.get(key, default))
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    def get_float_setting(self, key, default, minimum, maximum):
        try:
            value = float(self.ai_settings.get(key, default))
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(maximum, value))

    def get_retry_settings(self):
        max_retries = self.get_int_setting("max_retries", DEFAULT_MAX_RETRIES, 0, 20)
        retry_delay = self.get_float_setting("retry_delay", DEFAULT_RETRY_DELAY, 0.0, 60.0)
        return max_retries, retry_delay

    def wait_with_interruption(self, seconds):
        if seconds <= 0:
            return
        deadline = time.monotonic() + seconds
        while True:
            if self.isInterruptionRequested():
                raise TranslationInterrupted()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.1, remaining))

    def clean_cached_translation(self, text):
        text = str(text or "").strip()
        return re.sub(r'(?m)^[ \t]*\[AI\][ \t]*', '', text).strip()

    def get_row_translation(self, row):
        if row.get('is_plural'):
            values = row.get('translated_plural', {}).values()
            for value in values:
                cleaned = self.clean_cached_translation(value)
                if cleaned:
                    return cleaned
            return ""
        return self.clean_cached_translation(row.get('translated_text', ''))

    def get_cache_source(self, row):
        if row.get('status') == 'Modified' and row.get('old_ru_text'):
            return row.get('old_ru_text', '')
        return row.get('new_ru_text', '') or row.get('msgid', '')

    def build_context_cache(self):
        if not self.ai_settings.get("use_context_cache", False):
            return {}

        cache = {}
        for row in self.data_rows:
            source = str(self.get_cache_source(row)).strip()
            translation = self.get_row_translation(row)
            if source and translation and source not in cache:
                cache[source] = translation
        return cache

    def pick_context_examples(self, source_text):
        limit = int(self.ai_settings.get("context_cache_limit", 20))
        if limit <= 0 or not self.context_cache:
            return []

        ranked = []
        source_text = str(source_text or "")
        source_len = len(source_text)
        for source, translation in self.context_cache.items():
            if source == source_text:
                continue
            if source_len:
                length_ratio = min(source_len, len(source)) / max(source_len, len(source), 1)
                if length_ratio < 0.35:
                    continue
            quick_score = SequenceMatcher(None, source_text, source).quick_ratio()
            if quick_score < 0.25:
                continue
            score = SequenceMatcher(None, source_text, source).ratio()
            ranked.append((score, source, translation))

        ranked.sort(key=lambda item: item[0], reverse=True)
        return [
            {"source": source, "translation": translation}
            for _, source, translation in ranked[:limit]
        ]

    def add_context_cache_entry(self, source_text, translation):
        if not self.ai_settings.get("use_context_cache", False):
            return
        source = str(source_text or "").strip()
        cleaned = self.clean_cached_translation(translation)
        if source and cleaned and source not in self.context_cache:
            self.context_cache[source] = cleaned

    def should_translate_row(self, row):
        current_trans_str = row['translated_text']
        current_trans_dict = row['translated_plural']
        has_trans = current_trans_str or current_trans_dict
        return (row['status'] == 'New' and not has_trans) or (row['status'] == 'Modified')

    def build_ai_result(self, row, raw_result, blank_source=False):
        if blank_source:
            # Nothing to translate: keep the source whitespace exactly as it
            # is and do not add the [AI] marker, so the entry is exported with
            # the same formatting as the source.
            if row['is_plural']:
                log_message = f"Blank source copied (Plural) [{row['entry_id']}]: {raw_result!r}"
                return "", {0: raw_result}, log_message
            log_message = f"Blank source copied (Singular) [{row['entry_id']}]: {raw_result!r}"
            return raw_result, {}, log_message

        ai_result = f"[AI] {raw_result}"
        trans_str = ""
        trans_dict = {}

        if row['is_plural']:
            old_text = row['translated_plural'].get(0, "")
            if row['status'] == 'Modified' and old_text:
                final_text = f"{old_text}\n{ai_result}" if ai_result not in old_text else old_text
            else:
                final_text = ai_result
            trans_dict = {0: final_text}
            log_message = f"Translation (Plural) [{row['entry_id']}]: Append/Set -> {final_text}"
        else:
            old_text = row['translated_text']
            if row['status'] == 'Modified' and old_text:
                final_text = f"{old_text}\n{ai_result}" if ai_result not in old_text else old_text
            else:
                final_text = ai_result
            trans_str = final_text
            log_message = f"Translation (Singular) [{row['entry_id']}]: Append/Set -> {trans_str}"

        return trans_str, trans_dict, log_message

    def translate_with_retry(self, entry_id, original_text, context_examples):
        max_retries, retry_delay = self.get_retry_settings()
        attempts = max_retries + 1

        for attempt in range(1, attempts + 1):
            if self.isInterruptionRequested():
                raise TranslationInterrupted()
            try:
                raw_result = api_request.translate_text(
                    original_text,
                    self.ai_settings,
                    context_examples,
                )
                if raw_result is None or (
                    not str(raw_result).strip() and not api_request.is_blank_text(original_text)
                ):
                    raise api_request.TranslationError("API Error: Empty response")
                return raw_result
            except Exception as e:
                retryable = getattr(e, "retryable", True)
                if not retryable or attempt >= attempts:
                    raise
                delay = min(retry_delay * (2 ** (attempt - 1)), MAX_RETRY_DELAY)
                self.log_signal.emit(
                    f"AI Error [{entry_id}] attempt {attempt}/{attempts}: {e}. "
                    f"Retrying in {delay:.1f}s..."
                )
                self.wait_with_interruption(delay)

        raise api_request.TranslationError("Retries exhausted")

    def translate_row(self, index, row, original_text, context_examples):
        try:
            raw_result = self.translate_with_retry(
                row['entry_id'],
                original_text,
                context_examples,
            )
            request_delay = self.get_float_setting("request_delay", 0.0, 0.0, 60.0)
            if request_delay:
                self.wait_with_interruption(request_delay)
            trans_str, trans_dict, log_message = self.build_ai_result(row, raw_result)
            return index, original_text, trans_str, trans_dict, log_message
        except TranslationInterrupted:
            raise
        except Exception as e:
            return (
                index,
                original_text,
                None,
                None,
                f"AI translation failed [{row['entry_id']}]: {e}",
            )

    def emit_result(self, index, original_text, trans_str, trans_dict, log_message, blank_source=False):
        self.add_context_cache_entry(original_text, trans_str or next(iter(trans_dict.values()), ""))
        self.log_signal.emit(log_message)
        self.finished.emit(index, trans_str, trans_dict, blank_source)

    def run(self):
        self.failed_indices = []
        self.log_signal.emit(">>> Translation Started...")
        self.context_cache = self.build_context_cache()
        if self.ai_settings.get("use_context_cache", False):
            self.log_signal.emit(f">>> Context cache loaded: {len(self.context_cache)} entries.")

        max_workers = self.get_int_setting("max_concurrent_requests", 3, 1, 10)
        max_pending = max_workers * 2
        executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ai-translate")
        pending = {}

        try:
            for i, row in enumerate(self.data_rows):
                if self.isInterruptionRequested():
                    break
                if not self.should_translate_row(row):
                    continue

                original_text = row.get('new_ru_text', '') or row['msgid']
                if api_request.is_blank_text(original_text):
                    trans_str, trans_dict, log_message = self.build_ai_result(
                        row, original_text, blank_source=True
                    )
                    self.emit_result(
                        i, original_text, trans_str, trans_dict, log_message, blank_source=True
                    )
                    continue

                cached_translation = self.context_cache.get(str(original_text).strip())
                if self.ai_settings.get("use_context_cache", False) and cached_translation:
                    trans_str, trans_dict, log_message = self.build_ai_result(row, cached_translation)
                    self.log_signal.emit(f"Context cache hit [{row['entry_id']}].")
                    self.emit_result(i, original_text, trans_str, trans_dict, log_message)
                    continue

                while len(pending) >= max_pending and not self.isInterruptionRequested():
                    self.collect_finished_tasks(pending)

                if self.isInterruptionRequested():
                    break

                context_examples = self.pick_context_examples(original_text)
                future = executor.submit(self.translate_row, i, row.copy(), original_text, context_examples)
                pending[future] = i

            while pending and not self.isInterruptionRequested():
                self.collect_finished_tasks(pending)
        finally:
            cancel_pending = self.isInterruptionRequested()
            for future in pending:
                future.cancel()
            executor.shutdown(wait=not cancel_pending, cancel_futures=True)
            api_request.close_clients()

        if self.failed_indices:
            self.log_signal.emit(
                f">>> {len(self.failed_indices)} entry(ies) could not be translated "
                "after all retries. No error text was stored; run AI Translate again "
                "to retry them."
            )
        self.process_finished.emit()
        self.log_signal.emit(">>> Translation Process Finished.")

    def collect_finished_tasks(self, pending):
        done, _ = wait(pending.keys(), timeout=0.2, return_when=FIRST_COMPLETED)
        for future in done:
            pending.pop(future, None)
            try:
                result = future.result()
            except TranslationInterrupted:
                continue
            except Exception as e:
                self.log_signal.emit(f"AI Error: {str(e)}")
                continue

            index, original_text, trans_str, trans_dict, log_message = result
            if trans_str is None:
                self.failed_indices.append(index)
                self.log_signal.emit(log_message)
            else:
                self.emit_result(index, original_text, trans_str, trans_dict, log_message)
