from app.services.contracts import TranscriptionResult

class MockASR:
    def transcribe(self, audio, language, offset_ms, duration_ms):
        return TranscriptionResult("[MOCK] English speech" if language == "en" else "[MOCK] T\u00fcrk\u00e7e konu\u015fma", offset_ms, offset_ms + duration_ms)

class MockTranslator:
    def translate(self, text, source_language, target_language):
        return "[MOCK] T\u00fcrk\u00e7e \u00e7eviri" if target_language == "tr" else "[MOCK] English translation"
