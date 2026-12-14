"""The meeting report as a PDF (fpdf2, DejaVu Sans).

Contents: title and date; overview (date, duration, languages, topics);
executive summary; key discussion points; decisions (and proposals that were
not agreed); action items with owners, deadlines and status; deadlines and
dates; unresolved questions; optionally the transcript.

Only the given meeting's data is used, and only what the stored summary and
insights contain: a missing owner or deadline is printed as "Not stated",
never filled in. Turkish and Persian text use DejaVu Sans (both alphabets
covered); Persian is shaped and laid out right-to-left with HarfBuzz.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.models.schemas import MeetingSession, MeetingSummary, TranscriptSegment

from .evidence import clock

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
NAVY = (12, 26, 42)
CYAN = (18, 130, 170)
MUTED = (90, 110, 128)
TEXT = (20, 28, 36)
LINE = (205, 216, 226)

LABELS = {
    "en": {
        "report": "Meeting report", "overview": "Meeting overview", "executive": "Executive summary",
        "points": "Key discussion points", "decisions": "Decisions", "suggestions": "Proposals (not agreed)",
        "actions": "Action items and responsibilities", "deadlines": "Deadlines and dates",
        "questions": "Unresolved questions", "transcript": "Transcript", "date": "Date", "duration": "Duration",
        "languages": "Languages", "topics": "Topics", "owner": "Owner", "deadline": "Deadline", "status": "Status",
        "decided_by": "Decided by", "not_stated": "Not stated", "none": "None stated.",
        "no_summary": "No summary has been generated for this meeting.",
        "sources": "Transcript", "translated": "Machine-translated from English by {by}.",
        "generated": "Generated {when} by {provider}.",
        "disclaimer": ("AI-generated from an automatic transcript. Items were checked for supporting words in the "
                       "transcript parts they cite; this does not guarantee they are correct."),
        "status_not_specified": "Not stated", "status_planned": "Planned", "status_in_progress": "In progress",
        "status_done": "Done", "status_blocked": "Blocked", "page": "Page",
        "failed_part": "(translation failed)",
    },
    "tr": {
        "report": "Toplantı raporu", "overview": "Toplantıya genel bakış", "executive": "Yönetici özeti",
        "points": "Önemli tartışma noktaları", "decisions": "Kararlar", "suggestions": "Öneriler (kabul edilmedi)",
        "actions": "Eylem maddeleri ve sorumluluklar", "deadlines": "Son tarihler ve tarihler",
        "questions": "Yanıtlanmamış sorular", "transcript": "Transkript", "date": "Tarih", "duration": "Süre",
        "languages": "Diller", "topics": "Konular", "owner": "Sorumlu", "deadline": "Son tarih", "status": "Durum",
        "decided_by": "Karar veren", "not_stated": "Belirtilmedi", "none": "Belirtilen bir şey yok.",
        "no_summary": "Bu toplantı için henüz özet oluşturulmadı.",
        "sources": "Transkript", "translated": "İngilizceden makine çevirisi ({by}).",
        "generated": "{when} tarihinde {provider} ile oluşturuldu.",
        "disclaimer": ("Otomatik bir transkriptten yapay zekâ ile oluşturuldu. Maddeler, dayandıkları transkript "
                       "bölümlerinde destekleyici kelimeler için kontrol edildi; bu, doğru oldukları anlamına gelmez."),
        "status_not_specified": "Belirtilmedi", "status_planned": "Planlandı", "status_in_progress": "Devam ediyor",
        "status_done": "Tamamlandı", "status_blocked": "Engellendi", "page": "Sayfa",
        "failed_part": "(çeviri başarısız)",
    },
    "fa": {
        "report": "گزارش جلسه", "overview": "مروری بر جلسه", "executive": "خلاصه اجرایی",
        "points": "نکات کلیدی بحث", "decisions": "تصمیم‌ها", "suggestions": "پیشنهادها (تأیید نشده)",
        "actions": "اقدامات و مسئولیت‌ها", "deadlines": "مهلت‌ها و تاریخ‌ها",
        "questions": "پرسش‌های بی‌پاسخ", "transcript": "متن کامل جلسه", "date": "تاریخ", "duration": "مدت",
        "languages": "زبان‌ها", "topics": "موضوع‌ها", "owner": "مسئول", "deadline": "مهلت", "status": "وضعیت",
        "decided_by": "تصمیم‌گیرنده", "not_stated": "ذکر نشده", "none": "موردی ذکر نشده است.",
        "no_summary": "هنوز خلاصه‌ای برای این جلسه تهیه نشده است.",
        "sources": "متن جلسه", "translated": "ترجمه ماشینی از انگلیسی ({by}).",
        "generated": "تهیه‌شده در {when} با {provider}.",
        "disclaimer": ("این گزارش با هوش مصنوعی از یک متن خودکار تهیه شده است. موارد از نظر وجود واژه‌های پشتیبان "
                       "در بخش‌های ارجاع‌شده بررسی شده‌اند؛ این به معنای درستی قطعی آن‌ها نیست."),
        "status_not_specified": "ذکر نشده", "status_planned": "برنامه‌ریزی شده", "status_in_progress": "در حال انجام",
        "status_done": "انجام شد", "status_blocked": "متوقف", "page": "صفحه",
        "failed_part": "(ترجمه ناموفق)",
    },
}
LANGUAGE_NAMES = {"en": "English", "tr": "Türkçe", "fa": "فارسی"}
RTL = {"fa"}


def build_report(session: MeetingSession, summary: MeetingSummary | None, segments: list[TranscriptSegment],
                 language: str = "en", include_transcript: bool = False) -> bytes:
    from fpdf import FPDF

    L = LABELS.get(language, LABELS["en"])
    rtl = language in RTL

    class Report(FPDF):
        def footer(self):
            self.set_y(-12)
            self.set_font("DejaVu", size=7.5)
            self.set_text_color(*MUTED)
            self.cell(0, 5, f"{L['page']} {self.page_no()}/{{nb}}", align="C")

    pdf = Report(format="A4")
    pdf.set_title(session.title or L["report"])
    pdf.set_creator("AI Meeting Translation Assistant")
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    pdf.set_text_shaping(True)  # HarfBuzz: joins Persian letters and applies right-to-left order
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.alias_nb_pages()
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin
    align = "R" if rtl else "L"

    def para(text: str, size: float = 10, color=TEXT, bold: bool = False, gap: float = 1.5, height: float = 5.2,
             text_align: str | None = None):
        pdf.set_font("DejaVu", "B" if bold else "", size)
        pdf.set_text_color(*color)
        a = text_align or align
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(width, height, text, align=a, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(gap)

    def heading(text: str):
        if pdf.get_y() > pdf.h - 45:  # never leave a heading alone at the bottom of a page
            pdf.add_page()
        pdf.ln(3)
        para(text, size=13, color=NAVY, bold=True, gap=0.5, height=6.5)
        y = pdf.get_y()
        pdf.set_draw_color(*CYAN)
        pdf.set_line_width(0.5)
        pdf.line(pdf.l_margin, y, pdf.l_margin + width, y)
        pdf.ln(3)

    def bullet(text: str, meta: str | None = None):
        if pdf.get_y() > pdf.h - 30:
            pdf.add_page()
        para(("• " + text) if not rtl else (text + " •"), gap=0.3 if meta else 1.5)
        if meta:
            para(meta, size=8.5, color=MUTED, gap=1.8, height=4.4)

    def times(sources) -> str:
        return ", ".join(clock(s.start_ms) for s in sources[:4]) if sources else ""

    def meta_line(parts: list[tuple[str, str | None]], sources=None) -> str:
        bits = [f"{k}: {v if v else L['not_stated']}" for k, v in parts]
        if sources:
            bits.append(f"{L['sources']} {times(sources)}")
        return "  ·  ".join(bits)

    # ---- title block
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, pdf.w, 4, "F")
    para(L["report"].upper(), size=8, color=CYAN, bold=True, gap=0.5)
    para(session.title or L["report"], size=20, color=NAVY, bold=True, gap=2, height=9)
    started = session.started_at or session.created_at
    when = started.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    duration = clock(session.duration_ms) if session.duration_ms is not None else L["not_stated"]
    langs = f"{LANGUAGE_NAMES.get(session.source_language, session.source_language)} → " \
            f"{LANGUAGE_NAMES.get(session.target_language, session.target_language)}"

    # ---- 1. overview
    heading(L["overview"])
    para(f"{L['date']}: {when}    {L['duration']}: {duration}    {L['languages']}: {langs}", size=9.5, color=MUTED)
    ins = summary.insights if summary is not None and summary.status == "completed" else None
    topics = [t.description for t in ins.topics] if ins and ins.topics else \
        [k.title for k in (summary.key_points if summary and summary.status == "completed" else []) if k.title != "Topics"]
    if topics:
        para(f"{L['topics']}: " + "; ".join(topics), size=10)

    if summary is None or summary.status != "completed":
        para(L["no_summary"], color=MUTED)
    else:
        # ---- 2. executive summary
        heading(L["executive"])
        para(summary.overview or L["none"])
        # ---- 3. key discussion points
        heading(L["points"])
        if not summary.key_points:
            para(L["none"], color=MUTED)
        for kp in summary.key_points:
            if kp.title and kp.title != "Topics":
                para(kp.title, size=10.5, bold=True, gap=0.8)
            for p in kp.points:
                bullet(p)
        # ---- 4. decisions
        heading(L["decisions"])
        if ins is not None:
            if not ins.decisions:
                para(L["none"], color=MUTED)
            for d in ins.decisions:
                bullet(d.description, meta_line([(L["decided_by"], d.decided_by)], d.sources))
            if ins.suggestions:
                para(L["suggestions"], size=10.5, bold=True, gap=0.8)
                for s in ins.suggestions:
                    bullet(s.description, meta_line([], s.sources))
        else:
            for d in summary.decisions or []:
                bullet(d)
            if not summary.decisions:
                para(L["none"], color=MUTED)
        # ---- 5. action items
        heading(L["actions"])
        if ins is not None:
            if not ins.action_items:
                para(L["none"], color=MUTED)
            for a in ins.action_items:
                bullet(a.task, meta_line([(L["owner"], a.assignee), (L["deadline"], a.deadline),
                                          (L["status"], L[f"status_{a.status}"])], a.sources))
        else:
            for a in summary.action_items or []:
                bullet(a)
            if not summary.action_items:
                para(L["none"], color=MUTED)
        # ---- 6. deadlines and dates
        heading(L["deadlines"])
        rows = []
        if ins is not None:
            rows += [(a.deadline, a.task, a.sources) for a in ins.action_items if a.deadline]
            rows += [(d.date, d.description, d.sources) for d in ins.important_dates]
        if not rows:
            para(L["none"], color=MUTED)
        for date, text, sources in rows:
            bullet(f"{date} — {text}", meta_line([], sources))
        # ---- 7. unresolved questions
        heading(L["questions"])
        questions = [(q.question, q.sources) for q in ins.open_questions] if ins is not None else \
            [(q, None) for q in summary.open_questions]
        if not questions:
            para(L["none"], color=MUTED)
        for q, sources in questions:
            bullet(q, meta_line([], sources) if sources else None)
        # ---- provenance
        pdf.ln(4)
        provider = f"{summary.provider}:{summary.model}" if summary.model else (summary.provider or "")
        made = (summary.updated_at or summary.created_at or datetime.now(timezone.utc))
        para(L["generated"].format(when=made.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                                   provider=provider), size=8, color=MUTED, gap=0.5, height=4.2)
        if summary.translated_by:
            para(L["translated"].format(by=summary.translated_by), size=8, color=MUTED, gap=0.5, height=4.2)
        para(L["disclaimer"], size=8, color=MUTED, height=4.2)

    # ---- 8. transcript appendix
    if include_transcript:
        pdf.add_page()
        heading(L["transcript"])
        for seg in segments:
            if seg.status == "empty" or not seg.original_text.strip():
                continue
            if pdf.get_y() > pdf.h - 30:
                pdf.add_page()
            para(f"[{clock(seg.start_ms)}]", size=8, color=CYAN, bold=True, gap=0.2, height=4.2)
            para(seg.original_text, size=9.5, gap=0.2, height=4.8,
                 text_align="R" if seg.source_language in RTL else "L")
            translation = seg.translated_text or L["failed_part"]
            para(translation, size=9.5, color=MUTED, gap=2, height=4.8,
                 text_align="R" if seg.target_language in RTL else "L")
    return bytes(pdf.output())
