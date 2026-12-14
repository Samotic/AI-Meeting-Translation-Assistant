from app.services.contracts import TranscriptionResult

class MockASR:
    def transcribe(self, audio, language, offset_ms, duration_ms):
        text = {"en": "[MOCK] English speech", "fa": "[MOCK] \u06af\u0641\u062a\u0627\u0631 \u0641\u0627\u0631\u0633\u06cc"}.get(language, "[MOCK] T\u00fcrk\u00e7e konu\u015fma")
        return TranscriptionResult(text, offset_ms, offset_ms + duration_ms)

class MockTranslator:
    def translate(self, text, source_language, target_language):
        return {"tr": "[MOCK] T\u00fcrk\u00e7e \u00e7eviri", "fa": "[MOCK] \u062a\u0631\u062c\u0645\u0647 \u0641\u0627\u0631\u0633\u06cc"}.get(target_language, "[MOCK] English translation")
