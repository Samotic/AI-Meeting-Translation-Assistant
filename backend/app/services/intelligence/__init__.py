"""Meeting intelligence built on the finished transcript.

    llm.py         one small chat interface over the summary providers (Groq, offline Qwen)
    evidence.py    transcript lines with ids ([S12 03:41]) that answers cite, and checks against them
    extraction.py  decisions, action items, dates, questions... as validated JSON with sources
    qa.py          questions about one meeting, answered only from its transcript
    localize.py    the summary shown in the meeting's other language
    report.py      the PDF report
"""
