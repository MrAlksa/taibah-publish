"""Taibah Publish (نشر طيبة) — Global Publisher Matcher for Taibah University Researchers.

Matches uploaded manuscripts (PDF, DOCX, TXT, MD) or researcher profiles against
34 global & Saudi peer-reviewed journals/publishers accepted by Taibah University
(WoS Q1/Q2, Scopus, Arcif, and Taibah DSR excellence tracks), discovers additional
live global journals via DOAJ & Crossref plus Taibah co-author connections, and
generates prioritized revision recommendations for faster acceptance.
"""

from __future__ import annotations

import concurrent.futures
import io
import json
import os
import re
import sqlite3
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("TAIBAH_PUBLISH_DB", str(BASE_DIR / "data.db")))
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB

DISCIPLINES = (
    "medical",
    "science",
    "cs_eng",
    "education",
    "humanities",
    "law",
    "business",
)
RESEARCH_TYPES = ("empirical", "clinical", "review", "engineering", "theoretical")
LANGUAGES = ("ar", "en", "bilingual")
INDEXINGS = ("wos_q1", "scopus_q1", "scopus_q2", "arcif", "peer_reviewed")
URGENCY_LEVELS = ("fast", "standard", "flexible")

WEIGHTS = {
    "discipline": 0.25,
    "research_type": 0.15,
    "language": 0.15,
    "indexing": 0.15,
    "apc_budget": 0.15,
    "speed": 0.10,
    "readiness": 0.05,
}
SCORE_CAP = 1.0
HIGHLIGHT_AT = 0.55

STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "using", "based",
    "study", "analysis", "research", "paper", "effect", "impact", "among", "saudi",
    "arabia", "taibah", "university", "al", "madinah", "approach", "method", "model",
    "دراسة", "أثر", "تحليل", "تأثير", "في", "من", "على", "إلى", "عن", "جامعة", "طيبة", "المدينة",
}

DISCIPLINE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "medical": (
        "patient", "clinical", "hospital", "medical", "diagnosis", "therapy",
        "disease", "health", "nursing", "pharmacy", "dental", "surgery", "cohort",
        "imaging", "radiology", "diabetes", "cancer", "vaccine", "public health",
        "سريري", "مرضى", "طبي", "صحي", "تمريض", "صيدلة", "تشخيص", "علاج", "مستشفى",
    ),
    "cs_eng": (
        "algorithm", "neural", "machine learning", "deep learning", "software",
        "cloud", "iot", "cybersecurity", "sensor", "circuit", "optimization",
        "dataset", "architecture", "benchmark", "lstm", "transformer", "api",
        "federated", "network", "wireless", "smart grid", "robotics",
        "خوارزمية", "تعلم آلي", "ذكاء اصطناعي", "برمجيات", "أمن سيبراني", "هندسة", "شبكات",
    ),
    "science": (
        "chemistry", "polymer", "catalyst", "physics", "quantum", "biology",
        "genome", "enzyme", "geology", "environmental", "spectroscopy", "nanoparticle",
        "molecular", "optical", "mathematics", "differential", "water", "material",
        "كيمياء", "فيزياء", "أحياء", "بيئة", "جيولوجيا", "نانو", "تحليل طيفي", "رياضيات",
    ),
    "education": (
        "curriculum", "student", "teacher", "pedagogy", "learning", "classroom",
        "university students", "assessment", "e-learning", "educational", "teaching",
        "منهج", "طالب", "طلاب", "معلم", "تربوي", "تعليم", "تعلم", "تدريس", "تحصيل دراسي",
    ),
    "law": (
        "statute", "regulation", "sharia", "jurisprudence", "court", "liability",
        "contract", "arbitration", "governance", "constitutional", "criminal", "legal",
        "فقه", "نظام", "قانون", "تشريع", "محكمة", "عقد", "تحكيم", "مسؤولية", "حوكمة",
    ),
    "business": (
        "finance", "accounting", "marketing", "supply chain", "sme", "entrepreneurship",
        "vision 2030", "investment", "firm performance", "audit", "banking", "management",
        "مالية", "محاسبة", "تسويق", "سلاسل الإمداد", "ريادة أعمال", "استثمار", "بنوك", "إدارة",
    ),
    "humanities": (
        "literature", "linguistics", "history", "sociology", "islamic studies",
        "heritage", "madinah", "discourse", "translation", "philosophy", "arabic",
        "أدب", "لغويات", "تاريخ", "اجتماع", "دراسات إسلامية", "تراث", "المدينة المنورة", "ترجمة",
    ),
}

METHODOLOGY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "clinical": ("randomized", "clinical trial", "patients", "cohort", "irb", "سريري", "تجربة سريرية", "مرضى"),
    "review": ("systematic review", "meta-analysis", "prisma", "scoping review", "literature review", "مراجعة منهجية", "تحليل بعدي", "دراسة مسحية للأدبيات"),
    "engineering": ("prototype", "implementation", "throughput", "latency", "simulation", "matlab", "fpga", "نموذج أولي", "محاكاة", "تصميم نظام"),
    "theoretical": ("theorem", "proof", "hermeneutic", "jurisprudential", "conceptual framework", "إطار نظري", "برهان", "تأصيل"),
    "empirical": ("survey", "questionnaire", "sample", "regression", "anova", "p <", "respondents", "استبانة", "عينة", "انحدار", "دراسة ميدانية"),
}

TAIBAH_CONNECTIONS = [
    {
        "role": "Deanship of Scientific Research (DSR)",
        "role_ar": "عمادة / إدارة البحث العلمي بجامعة طيبة",
        "purpose": "Excellence Publishing Support (Q1/Q2), APC reimbursement, and research database registration.",
        "purpose_ar": "دعم مبادرة النشر العلمي المتميز (Q1/Q2)، تعويض رسوم النشر، وتوثيق الإنتاج البحثي.",
        "email": "dsr@taibahu.edu.sa",
        "phone": "01484618888 (ext. 1260 / 1266 / 6556)",
        "location": "Building 119, 2nd Floor, Main Campus, Al-Madinah",
        "location_ar": "مبنى (119) — الطابق الثاني، المقر الرئيسي، المدينة المنورة",
        "url": "https://dsr.taibahu.edu.sa",
    },
    {
        "role": "Taibah Scientific Publishing & Journals Dept.",
        "role_ar": "إدارة النشر العلمي والمجلات العلمية",
        "purpose": "Direct submission rules, bilingual templates, and editorial board routing for Taibah's 7 official journals.",
        "purpose_ar": "ضوابط النشر، قوالب المجلات، والتنسيق التحريري لمجلات جامعة طيبة السبع المعتمدة.",
        "email": "dsr@taibahu.edu.sa",
        "phone": "01484618888",
        "location": "Vice Presidency for Graduate Studies & Scientific Research",
        "location_ar": "وكالة الجامعة للدراسات العليا والبحث العلمي",
        "url": "https://www.taibahu.edu.sa",
    },
    {
        "role": "Saudi Digital Library (SDL) Consortium",
        "role_ar": "المكتبة الرقمية السعودية (SDL) ومنصة المجلات العلمية",
        "purpose": "Check national Elsevier, Springer, Wiley, and Taylor & Francis subscription/OA portals and Saudi journal directory.",
        "purpose_ar": "التحقق من اتفاقيات النشر والوصول الحر مع Elsevier وSpringer وWiley وTaylor & Francis ومنصة المجلات السعودية.",
        "email": "",
        "phone": "",
        "location": "Ministry of Education — National Consortium",
        "location_ar": "وزارة التعليم — الائتلاف الأكاديمي الوطني",
        "url": "https://sdl.edu.sa",
    },
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS publishers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                name_ar TEXT NOT NULL,
                publisher_org TEXT NOT NULL,
                disciplines TEXT NOT NULL,
                accepted_types TEXT NOT NULL,
                accepted_languages TEXT NOT NULL,
                indexing_tier TEXT NOT NULL,
                apc_sar INTEGER NOT NULL DEFAULT 0,
                taibah_waiver INTEGER NOT NULL DEFAULT 0,
                taibah_papers_count INTEGER NOT NULL DEFAULT 0,
                median_weeks INTEGER NOT NULL DEFAULT 8,
                min_words INTEGER,
                max_words INTEGER,
                requires_irb INTEGER NOT NULL DEFAULT 0,
                requires_structured_abstract INTEGER NOT NULL DEFAULT 1,
                requires_data_statement INTEGER NOT NULL DEFAULT 0,
                acceptance_notes TEXT NOT NULL DEFAULT '',
                acceptance_notes_ar TEXT NOT NULL DEFAULT '',
                editorial_contact TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL,
                verified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                researcher_name TEXT NOT NULL,
                department TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                discipline TEXT NOT NULL CHECK(discipline IN ('medical','science','cs_eng','education','humanities','law','business')),
                research_type TEXT NOT NULL CHECK(research_type IN ('empirical','clinical','review','engineering','theoretical')),
                language TEXT NOT NULL CHECK(language IN ('ar','en','bilingual')),
                target_indexing TEXT NOT NULL CHECK(target_indexing IN ('wos_q1','scopus_q1','scopus_q2','arcif','peer_reviewed')),
                max_apc_sar INTEGER NOT NULL DEFAULT 0 CHECK(max_apc_sar >= 0),
                urgency TEXT NOT NULL CHECK(urgency IN ('fast','standard','flexible')),
                word_count INTEGER NOT NULL DEFAULT 4500 CHECK(word_count >= 1),
                has_irb INTEGER NOT NULL DEFAULT 0,
                has_taibah_affiliation INTEGER NOT NULL DEFAULT 1,
                has_structured_abstract INTEGER NOT NULL DEFAULT 1,
                has_data_statement INTEGER NOT NULL DEFAULT 0,
                has_orcid INTEGER NOT NULL DEFAULT 0,
                reference_count INTEGER NOT NULL DEFAULT 25,
                source_filename TEXT DEFAULT '',
                extracted_summary TEXT DEFAULT '',
                detected_keywords TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
                publisher_id INTEGER NOT NULL REFERENCES publishers(id) ON DELETE CASCADE,
                score REAL NOT NULL,
                eligible INTEGER NOT NULL,
                blocking_gaps TEXT NOT NULL,
                reasons TEXT NOT NULL,
                gaps TEXT NOT NULL,
                publisher_actions TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        # Lightweight forward migrations for existing local DBs
        pub_cols = {r[1] for r in conn.execute("PRAGMA table_info(publishers)").fetchall()}
        if "taibah_papers_count" not in pub_cols:
            conn.execute("ALTER TABLE publishers ADD COLUMN taibah_papers_count INTEGER NOT NULL DEFAULT 0")
        if "editorial_contact" not in pub_cols:
            conn.execute("ALTER TABLE publishers ADD COLUMN editorial_contact TEXT NOT NULL DEFAULT ''")
        sub_cols = {r[1] for r in conn.execute("PRAGMA table_info(submissions)").fetchall()}
        if "detected_keywords" not in sub_cols:
            conn.execute("ALTER TABLE submissions ADD COLUMN detected_keywords TEXT DEFAULT ''")


SEED_PUBLISHERS: list[dict[str, Any]] = [
    # --- Official Taibah University Journals (7) ---
    {
        "name": "Journal of Taibah University Medical Sciences",
        "name_ar": "مجلة جامعة طيبة للعلوم الطبية",
        "publisher_org": "Taibah University / Elsevier",
        "disciplines": "medical",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 268,
        "median_weeks": 7,
        "min_words": 2000,
        "max_words": 6000,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Official Taibah medical journal hosted by Elsevier (268+ Taibah papers published); requires IRB approval number and STROBE/CONSORT/PRISMA checklist.",
        "acceptance_notes_ar": "مجلة جامعة طيبة الطبية الرسمية بالتعاون مع Elsevier (نشرت 268+ بحثاً لجامعة طيبة)؛ تشترط رقم موافقة IRB وقوائم التحقق السريرية.",
        "editorial_contact": "Elsevier Editorial Manager · dsr@taibahu.edu.sa",
        "url": "https://www.sciencedirect.com/journal/journal-of-taibah-university-medical-sciences",
    },
    {
        "name": "Journal of Taibah University for Science",
        "name_ar": "مجلة جامعة طيبة للعلوم",
        "publisher_org": "Taibah University / Taylor & Francis",
        "disciplines": "science,cs_eng",
        "accepted_types": "empirical,engineering,review,theoretical",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 224,
        "median_weeks": 8,
        "min_words": 2500,
        "max_words": 8000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Flagship Clarivate Q1 journal of Taibah University with Taylor & Francis (224+ Taibah papers); requires Data Availability Statement and ORCID.",
        "acceptance_notes_ar": "المجلة العلمية الرائدة بجامعة طيبة (Q1 في Clarivate) مع Taylor & Francis (224+ بحثاً للجامعة)؛ تتطلب بيان البيانات ومعرف ORCID.",
        "editorial_contact": "Taylor & Francis Submission Portal · dsr@taibahu.edu.sa",
        "url": "https://www.tandfonline.com/journals/tusc20",
    },
    {
        "name": "Taibah University Journal of Educational Sciences",
        "name_ar": "مجلة جامعة طيبة للعلوم التربوية",
        "publisher_org": "Taibah University DSR",
        "disciplines": "education,humanities",
        "accepted_types": "empirical,review,theoretical",
        "accepted_languages": "ar,en,bilingual",
        "indexing_tier": "arcif",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 140,
        "median_weeks": 9,
        "min_words": 3000,
        "max_words": 9000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "Peer-reviewed Arabic/English Taibah University journal indexed in Arcif; requires bilingual title/abstract/keywords and clear statistical validation.",
        "acceptance_notes_ar": "مجلة محكمة صادرة عن جامعة طيبة ومفهرسة في Arcif؛ تقبل العربية والإنجليزية وتشترط ملخصاً وكلمات مفتاحية باللغتين.",
        "editorial_contact": "dsr@taibahu.edu.sa · Bldg 119",
        "url": "https://www.taibahu.edu.sa",
    },
    {
        "name": "Taibah University Journal of Arts & Humanities",
        "name_ar": "مجلة جامعة طيبة للآداب والعلوم الإنسانية",
        "publisher_org": "Taibah University DSR",
        "disciplines": "humanities,education",
        "accepted_types": "theoretical,empirical,review",
        "accepted_languages": "ar,en,bilingual",
        "indexing_tier": "arcif",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 115,
        "median_weeks": 10,
        "min_words": 3500,
        "max_words": 10000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "Official Taibah Humanities journal indexed in Arcif; requires bilingual abstract and consistent APA/Chicago citation.",
        "acceptance_notes_ar": "مجلة جامعة طيبة الرسمية للآداب والعلوم الإنسانية (Arcif)؛ تشترط ملخصاً ثنائي اللغة وتوثيقاً علمياً متسقاً.",
        "editorial_contact": "dsr@taibahu.edu.sa",
        "url": "https://www.taibahu.edu.sa",
    },
    {
        "name": "Taibah University Journal of Law",
        "name_ar": "مجلة جامعة طيبة للحقوق",
        "publisher_org": "Taibah University DSR",
        "disciplines": "law,business",
        "accepted_types": "theoretical,review,empirical",
        "accepted_languages": "ar,en,bilingual",
        "indexing_tier": "peer_reviewed",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 65,
        "median_weeks": 9,
        "min_words": 3500,
        "max_words": 11000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "Dedicated to Saudi statutory, Sharia, and comparative legal research; expects explicit citation of Saudi regulations and judicial precedents.",
        "acceptance_notes_ar": "متخصصة في البحوث النظامية والشرعية والقانونية المقارنة؛ تتطلب توثيق الأنظمة السعودية والسوابق القضائية بوضوح.",
        "editorial_contact": "dsr@taibahu.edu.sa",
        "url": "https://www.taibahu.edu.sa",
    },
    {
        "name": "Saudi Business Journal (Taibah)",
        "name_ar": "المجلة السعودية للأعمال (جامعة طيبة)",
        "publisher_org": "Taibah University DSR",
        "disciplines": "business,education",
        "accepted_types": "empirical,review,theoretical",
        "accepted_languages": "en,ar,bilingual",
        "indexing_tier": "peer_reviewed",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 48,
        "median_weeks": 7,
        "min_words": 3000,
        "max_words": 8000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Publishes empirical management, finance, accounting, and Vision 2030 SME studies with managerial implications.",
        "acceptance_notes_ar": "تنشر الدراسات التطبيقية في الإدارة والمالية والمحاسبة ورؤية 2030 مع توصيات عملية واضحة.",
        "editorial_contact": "dsr@taibahu.edu.sa",
        "url": "https://www.taibahu.edu.sa",
    },
    {
        "name": "Int'l Journal of Computer Science & Modern Engineering",
        "name_ar": "المجلة الدولية لعلوم الحاسب والهندسة الحديثة",
        "publisher_org": "Taibah University DSR",
        "disciplines": "cs_eng",
        "accepted_types": "engineering,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "peer_reviewed",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 42,
        "median_weeks": 6,
        "min_words": 2500,
        "max_words": 7500,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Fast Taibah engineering/CS venue; expects reproducible benchmarks, ablation comparisons, and architecture diagrams.",
        "acceptance_notes_ar": "وعاء نشر متخصص بجامعة طيبة لعلوم الحاسب والهندسة؛ يتطلب مقارنات أداء واضحة وخطوات قابلة لإعادة الإنتاج.",
        "editorial_contact": "dsr@taibahu.edu.sa",
        "url": "https://www.taibahu.edu.sa",
    },
    # --- Top Proven OpenAlex Taibah Publishing Partners & Global Publishers ---
    {
        "name": "Cureus Journal of Medical Science",
        "name_ar": "مجلة Cureus للعلوم الطبية (Springer Nature)",
        "publisher_org": "Springer Nature / Cureus",
        "disciplines": "medical",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 386,
        "median_weeks": 4,
        "min_words": 1500,
        "max_words": 6500,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "#1 most-published venue by Taibah University authors (386 works in OpenAlex); fast 3–5 week review and 0 APC if formatted strictly to template without editing service.",
        "acceptance_notes_ar": "الوعاء الأكثر نشراً لجامعة طيبة (386 بحثاً)؛ تحكيم سريع (3–5 أسابيع) وبدون رسوم عند الالتزام الدقيق بالقالب دون خدمات تحرير إضافية.",
        "editorial_contact": "Cureus Editorial Portal",
        "url": "https://www.cureus.com/",
    },
    {
        "name": "Scientific Reports",
        "name_ar": "Scientific Reports (Nature Portfolio)",
        "publisher_org": "Springer Nature",
        "disciplines": "medical,science,cs_eng",
        "accepted_types": "empirical,clinical,engineering",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 9700,
        "taibah_waiver": 0,
        "taibah_papers_count": 263,
        "median_weeks": 10,
        "min_words": 2500,
        "max_words": 9500,
        "requires_irb": 1,
        "requires_structured_abstract": 0,
        "requires_data_statement": 1,
        "acceptance_notes": "263+ Taibah papers published; evaluates technical soundness rather than perceived novelty. Eligible for Taibah DSR Q1 excellence reimbursement.",
        "acceptance_notes_ar": "نشرت 263+ بحثاً لجامعة طيبة؛ تركز على سلامة المنهجية وتؤهل لدعم النشر المتميز (Q1) في عمادة البحث العلمي.",
        "editorial_contact": "Springer Nature Editorial · DSR Q1 Support",
        "url": "https://www.nature.com/srep/",
    },
    {
        "name": "Saudi Medical Journal",
        "name_ar": "المجلة الطبية السعودية (SMJ)",
        "publisher_org": "Saudi Armed Forces / PubMed",
        "disciplines": "medical",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 138,
        "median_weeks": 8,
        "min_words": 1800,
        "max_words": 4500,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "138+ Taibah medical publications; zero-APC national PubMed/WoS venue for Saudi clinical cohorts and public health studies.",
        "acceptance_notes_ar": "138+ بحثاً لجامعة طيبة؛ مجلة وطنية مفهرسة في PubMed وWoS مجانية النشر للدراسات السريرية والصحية السعودية.",
        "editorial_contact": "smj.org.sa Editorial Office",
        "url": "https://smj.org.sa/",
    },
    {
        "name": "Annals of Saudi Medicine",
        "name_ar": "حوليات الطب السعودي",
        "publisher_org": "KFSH&RC / PubMed",
        "disciplines": "medical",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 58,
        "median_weeks": 9,
        "min_words": 2000,
        "max_words": 5000,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Premier Saudi diamond open-access clinical journal (0 APC); enforces strict ICMJE authorship and IRB documentation.",
        "acceptance_notes_ar": "مجلة سريرية سعودية رائدة مفتوحة الوصول بدون رسوم؛ تشترط التزاماً صارماً بمعايير ICMJE وموافقة IRB.",
        "editorial_contact": "annsaudimed.net Editorial",
        "url": "https://www.annsaudimed.net/",
    },
    {
        "name": "Saudi Pharmaceutical Journal",
        "name_ar": "المجلة الصيدلانية السعودية (Elsevier)",
        "publisher_org": "KSU / Elsevier",
        "disciplines": "medical,science",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 5200,
        "taibah_waiver": 1,
        "taibah_papers_count": 76,
        "median_weeks": 8,
        "min_words": 2500,
        "max_words": 7500,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Q1 Elsevier pharmaceutical & medicinal chemistry journal; high Saudi acceptance rate when experimental validation is complete.",
        "acceptance_notes_ar": "مجلة Q1 عبر Elsevier في الصيدلة والكيمياء الدوائية بمعدل قبول مرتفع للأبحاث المخبرية المكتملة.",
        "editorial_contact": "ScienceDirect / KSU Editorial",
        "url": "https://www.sciencedirect.com/journal/saudi-pharmaceutical-journal",
    },
    {
        "name": "Saudi Journal of Biological Sciences",
        "name_ar": "المجلة السعودية للعلوم البيولوجية",
        "publisher_org": "KSU / Elsevier",
        "disciplines": "science,medical",
        "accepted_types": "empirical,clinical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 4500,
        "taibah_waiver": 1,
        "taibah_papers_count": 72,
        "median_weeks": 8,
        "min_words": 2500,
        "max_words": 7500,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "High-impact Saudi Q1 biosciences journal with Elsevier; aligns strongly with KSA national R&D biotech/environment priorities.",
        "acceptance_notes_ar": "مجلة سعودية مصنفة Q1 في العلوم الحيوية عبر Elsevier؛ متوافقة مع الأولويات الوطنية للتقنية الحيوية والبيئة.",
        "editorial_contact": "ScienceDirect / KSU Editorial",
        "url": "https://www.sciencedirect.com/journal/saudi-journal-of-biological-sciences",
    },
    {
        "name": "Journal of King Saud University — Computer & Info Sciences",
        "name_ar": "مجلة جامعة الملك سعود لعلوم الحاسب والمعلومات",
        "publisher_org": "KSU / Elsevier",
        "disciplines": "cs_eng",
        "accepted_types": "engineering,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 54,
        "median_weeks": 8,
        "min_words": 3000,
        "max_words": 8500,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Top Q1 Saudi computer science journal on ScienceDirect; zero APC for accepted papers and strong fit for AI/security/cloud systems.",
        "acceptance_notes_ar": "أبرز مجلة سعودية Q1 في علوم الحاسب على ScienceDirect؛ مجانية النشر ومناسبة للذكاء الاصطناعي والأمن السيبراني.",
        "editorial_contact": "ScienceDirect Editorial",
        "url": "https://www.sciencedirect.com/journal/journal-of-king-saud-university-computer-and-information-sciences",
    },
    {
        "name": "IEEE Access",
        "name_ar": "IEEE Access (مسار التميز السريع)",
        "publisher_org": "IEEE",
        "disciplines": "cs_eng",
        "accepted_types": "engineering,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 7500,
        "taibah_waiver": 0,
        "taibah_papers_count": 135,
        "median_weeks": 4,
        "min_words": 3000,
        "max_words": 12000,
        "requires_irb": 0,
        "requires_structured_abstract": 0,
        "requires_data_statement": 1,
        "acceptance_notes": "135+ Taibah papers published; rapid ~4-week binary review. Requires IEEE LaTeX/Word double-column template and ORCID.",
        "acceptance_notes_ar": "نشرت 135+ بحثاً لجامعة طيبة؛ تحكيم سريع (~4 أسابيع). تتطلب قالب IEEE ثنائي الأعمدة ومعرف ORCID.",
        "editorial_contact": "IEEE Author Portal",
        "url": "https://ieeeaccess.ieee.org/",
    },
    {
        "name": "Arabian Journal for Science and Engineering (AJSE)",
        "name_ar": "المجلة العربية للعلوم والهندسة (Springer)",
        "publisher_org": "Springer Nature / KFUPM",
        "disciplines": "cs_eng,science",
        "accepted_types": "engineering,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 78,
        "median_weeks": 11,
        "min_words": 3000,
        "max_words": 9000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Q1/Q2 Springer Nature subscription/hybrid journal; 0 APC in subscription mode and aligned with SDL/Taibah agreements.",
        "acceptance_notes_ar": "مجلة Q1/Q2 من Springer Nature؛ 0 رسوم في المسار التقليدي ومتوافقة مع المكتبة الرقمية السعودية.",
        "editorial_contact": "Springer Editorial Manager",
        "url": "https://link.springer.com/journal/13369",
    },
    {
        "name": "Results in Physics",
        "name_ar": "Results in Physics (Elsevier)",
        "publisher_org": "Elsevier",
        "disciplines": "science,cs_eng",
        "accepted_types": "empirical,theoretical,engineering",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 7800,
        "taibah_waiver": 0,
        "taibah_papers_count": 129,
        "median_weeks": 6,
        "min_words": 2000,
        "max_words": 8000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "129+ Taibah physics & applied math papers published; fast Elsevier review (~6 weeks), eligible for DSR Q1 support.",
        "acceptance_notes_ar": "نشرت 129+ بحثاً لجامعة طيبة في الفيزياء والرياضيات التطبيقية؛ تحكيم سريع عبر Elsevier (~6 أسابيع).",
        "editorial_contact": "ScienceDirect Editorial",
        "url": "https://www.sciencedirect.com/journal/results-in-physics",
    },
    {
        "name": "Journal of Molecular Structure",
        "name_ar": "Journal of Molecular Structure (Elsevier)",
        "publisher_org": "Elsevier",
        "disciplines": "science",
        "accepted_types": "empirical,theoretical",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 143,
        "median_weeks": 7,
        "min_words": 2500,
        "max_words": 8000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "143+ Taibah chemistry/spectroscopy works; hybrid subscription option costs 0 APC while maintaining Scopus Q1/WoS indexing.",
        "acceptance_notes_ar": "نشرت 143+ بحثاً لجامعة طيبة في الكيمياء والتركيب الجزيئي؛ توفر مسار نشر تقليدي بدون رسوم (0 ريال).",
        "editorial_contact": "ScienceDirect Editorial",
        "url": "https://www.sciencedirect.com/journal/journal-of-molecular-structure",
    },
    {
        "name": "RSC Advances",
        "name_ar": "RSC Advances (الجمعية الملكية للكيمياء)",
        "publisher_org": "Royal Society of Chemistry",
        "disciplines": "science,medical",
        "accepted_types": "empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 4200,
        "taibah_waiver": 0,
        "taibah_papers_count": 124,
        "median_weeks": 5,
        "min_words": 2000,
        "max_words": 8500,
        "requires_irb": 0,
        "requires_structured_abstract": 0,
        "requires_data_statement": 1,
        "acceptance_notes": "124+ Taibah chemistry/nanomaterials papers; notably lower OA APC than Elsevier/Nature with fast ~5-week review.",
        "acceptance_notes_ar": "124+ بحثاً لجامعة طيبة في الكيمياء والمواد النانوية؛ رسوم نشر أقل نسبياً وقرار تحكيم خلال ~5 أسابيع.",
        "editorial_contact": "RSC ScholarOne",
        "url": "https://pubs.rsc.org/en/journals/journalissues/ra",
    },
    {
        "name": "PLOS ONE",
        "name_ar": "PLOS ONE (متعدد التخصصات)",
        "publisher_org": "PLOS",
        "disciplines": "medical,science,cs_eng,education,humanities,business",
        "accepted_types": "empirical,clinical,review,engineering",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 8600,
        "taibah_waiver": 0,
        "taibah_papers_count": 93,
        "median_weeks": 9,
        "min_words": 2000,
        "max_words": 12000,
        "requires_irb": 1,
        "requires_structured_abstract": 0,
        "requires_data_statement": 1,
        "acceptance_notes": "93+ Taibah papers across medical, science & social fields; requires full public Data Availability (minimal dataset) and strict ethics.",
        "acceptance_notes_ar": "93+ بحثاً لجامعة طيبة في مختلف التخصصات؛ تشترط إتاحة البيانات كاملة عند التقديم والالتزام الأخلاقي الصارم.",
        "editorial_contact": "PLOS Editorial Manager",
        "url": "https://journals.plos.org/plosone/",
    },
    {
        "name": "Heliyon (Elsevier Multi-Disciplinary OA)",
        "name_ar": "Heliyon (Elsevier متعدد التخصصات)",
        "publisher_org": "Elsevier / Cell Press",
        "disciplines": "medical,science,cs_eng,business,education,humanities",
        "accepted_types": "empirical,clinical,engineering,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 8250,
        "taibah_waiver": 0,
        "taibah_papers_count": 62,
        "median_weeks": 6,
        "min_words": 2000,
        "max_words": 10000,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Soundness-focused Q1 Elsevier journal across disciplines; requires strict ethics/IRB declaration for human/survey data.",
        "acceptance_notes_ar": "مجلة Q1 من Elsevier تركز على سلامة المنهجية العلمية في معظم التخصصات مع إفصاح أخلاقي وبيانات متاحة.",
        "editorial_contact": "Elsevier Editorial Manager",
        "url": "https://www.cell.com/heliyon",
    },
    {
        "name": "Molecules / Sustainability (MDPI Fast Track)",
        "name_ar": "Molecules / Sustainability (MDPI السريع)",
        "publisher_org": "MDPI",
        "disciplines": "cs_eng,science,business,education,medical",
        "accepted_types": "empirical,engineering,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 9500,
        "taibah_waiver": 0,
        "taibah_papers_count": 142,
        "median_weeks": 3,
        "min_words": 3500,
        "max_words": 11000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "142+ Taibah papers in Molecules alone; ultra-fast ~21-day first decision. Confirm current Taibah DSR eligible-journal list before paying APC.",
        "acceptance_notes_ar": "142+ بحثاً لجامعة طيبة؛ أسرع قرار أولي (~3 أسابيع). يُنصح بمراجعة قائمة عمادة البحث العلمي المحدثة قبل سداد الرسوم.",
        "editorial_contact": "MDPI Susy Portal",
        "url": "https://www.mdpi.com/",
    },
    {
        "name": "Arab Gulf Journal of Scientific Research (Emerald)",
        "name_ar": "مجلة الخليج العربي للبحث العلمي (Emerald)",
        "publisher_org": "AGU / Emerald Publishing",
        "disciplines": "science,cs_eng,business,education",
        "accepted_types": "empirical,review,engineering",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 28,
        "median_weeks": 7,
        "min_words": 3000,
        "max_words": 8000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "GCC regional Scopus/WoS journal published by Emerald Publishing with 0 APC (sponsored diamond open access).",
        "acceptance_notes_ar": "مجلة خليجية محكّمة ومفهرسة تصدر عبر Emerald Publishing برسوم نشر 0 ريال (وصول مفتوح مدعوم).",
        "editorial_contact": "Emerald ScholarOne",
        "url": "https://www.emeraldgrouppublishing.com/journal/agjsr",
    },
    {
        "name": "Arab Law Quarterly / Arab Journal of Legal Studies",
        "name_ar": "المجلة العربية للقانون / الدراسات النظامية (Brill / Regional)",
        "publisher_org": "Brill / Arab Legal Publishers",
        "disciplines": "law,humanities,business",
        "accepted_types": "theoretical,review,empirical",
        "accepted_languages": "en,ar,bilingual",
        "indexing_tier": "scopus_q2",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 16,
        "median_weeks": 10,
        "min_words": 4000,
        "max_words": 12000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 0,
        "acceptance_notes": "Zero-APC subscription track for Saudi/Gulf statutory, Islamic commercial law, and Vision 2030 regulatory transformation studies.",
        "acceptance_notes_ar": "مسار نشر بدون رسوم لأبحاث الأنظمة السعودية، القانون التجاري الإسلامي، والتحول التشريعي ضمن رؤية 2030.",
        "editorial_contact": "Brill Editorial Manager",
        "url": "https://brill.com/view/journals/alq/alq-overview.xml",
    },
    # --- Additional Global Publishers Accepted by Taibah University (10) ---
    {
        "name": "Humanities and Social Sciences Communications (Nature)",
        "name_ar": "Humanities & Social Sciences Communications (Nature)",
        "publisher_org": "Springer Nature",
        "disciplines": "humanities,education,business,law",
        "accepted_types": "empirical,theoretical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 7500,
        "taibah_waiver": 0,
        "taibah_papers_count": 22,
        "median_weeks": 9,
        "min_words": 3000,
        "max_words": 10000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Flagship Nature Portfolio Q1 SSCI/AHCI journal for humanities, education, law & business—fully eligible for Taibah DSR Q1 excellence support.",
        "acceptance_notes_ar": "مجلة Nature الرائدة المصنفة Q1 (SSCI/AHCI) للإنسانيات والتربية والأعمال والقانون—مقبولة ومؤهلة لدعم التميز بجامعة طيبة.",
        "editorial_contact": "Nature Portfolio Submission",
        "url": "https://www.nature.com/palcomms/",
    },
    {
        "name": "ACS Omega (American Chemical Society)",
        "name_ar": "ACS Omega (الجمعية الكيميائية الأمريكية)",
        "publisher_org": "American Chemical Society (ACS)",
        "disciplines": "science,medical,cs_eng",
        "accepted_types": "empirical,engineering,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 6300,
        "taibah_waiver": 0,
        "taibah_papers_count": 68,
        "median_weeks": 6,
        "min_words": 2000,
        "max_words": 9000,
        "requires_irb": 0,
        "requires_structured_abstract": 0,
        "requires_data_statement": 1,
        "acceptance_notes": "Global Q1/Q2 ACS open-access chemistry & materials venue (~6-week decision); widely published by Taibah science faculty and accepted by DSR.",
        "acceptance_notes_ar": "مجلة عالمية من ACS (الجمعية الكيميائية الأمريكية) بقرار سريع (~6 أسابيع)؛ مقبولة ومعتمدة لدى جامعة طيبة.",
        "editorial_contact": "ACS Paragon Plus",
        "url": "https://pubs.acs.org/journal/acsodf",
    },
    {
        "name": "BMJ Open",
        "name_ar": "BMJ Open (المجلة الطبية البريطانية المفتوحة)",
        "publisher_org": "BMJ Publishing Group",
        "disciplines": "medical",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 9400,
        "taibah_waiver": 0,
        "taibah_papers_count": 34,
        "median_weeks": 9,
        "min_words": 2000,
        "max_words": 6000,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Leading global Q1 clinical/health methodology-driven journal; accepts study protocols & Saudi clinical cohorts with IRB + STROBE/CONSORT.",
        "acceptance_notes_ar": "مجلة طبية عالمية Q1 تركز على سلامة المنهجية؛ تقبل البروتوكولات والدراسات السريرية السعودية مع موافقة IRB.",
        "editorial_contact": "BMJ ScholarOne",
        "url": "https://bmjopen.bmj.com/",
    },
    {
        "name": "Frontiers in Public Health / Artificial Intelligence",
        "name_ar": "Frontiers (الصحة العامة / الذكاء الاصطناعي)",
        "publisher_org": "Frontiers Media",
        "disciplines": "medical,cs_eng,science,education",
        "accepted_types": "empirical,clinical,engineering,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 9800,
        "taibah_waiver": 0,
        "taibah_papers_count": 84,
        "median_weeks": 6,
        "min_words": 2500,
        "max_words": 12000,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Global collaborative interactive-review Q1 publisher (84+ Taibah papers); fast interactive review (~6 weeks) and recognized by Taibah DSR.",
        "acceptance_notes_ar": "ناشر عالمي Q1 بنظام تحكيم تفاعلي سريع (~6 أسابيع) مع 84+ بحثاً لجامعة طيبة ومعتمد لدى عمادة البحث العلمي.",
        "editorial_contact": "Frontiers Loop Editorial",
        "url": "https://www.frontiersin.org/journals",
    },
    {
        "name": "Health Science Reports (Wiley)",
        "name_ar": "Health Science Reports (Wiley)",
        "publisher_org": "Wiley",
        "disciplines": "medical,education",
        "accepted_types": "clinical,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 6800,
        "taibah_waiver": 0,
        "taibah_papers_count": 31,
        "median_weeks": 6,
        "min_words": 1500,
        "max_words": 7500,
        "requires_irb": 1,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Sound-science Wiley medical & health sciences venue (PubMed/Scopus/ESCI); streamlined transfer and fast acceptance.",
        "acceptance_notes_ar": "مجلة عالمية من Wiley مفهرسة في PubMed وScopus وESCI بقرار تحكيم سريع؛ معتمدة للنشر الطبي والصحي.",
        "editorial_contact": "Wiley Research Exchange",
        "url": "https://onlinelibrary.wiley.com/journal/23988835",
    },
    {
        "name": "Alexandria Engineering Journal (Elsevier)",
        "name_ar": "Alexandria Engineering Journal (Elsevier)",
        "publisher_org": "Elsevier",
        "disciplines": "cs_eng,science",
        "accepted_types": "engineering,empirical,review",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 7500,
        "taibah_waiver": 0,
        "taibah_papers_count": 64,
        "median_weeks": 7,
        "min_words": 2500,
        "max_words": 9500,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Top Q1 Elsevier engineering & applied AI journal in the Arab region (64+ Taibah papers); strong acceptance for optimization, IoT & energy.",
        "acceptance_notes_ar": "من أقوى مجلات Elsevier المصنفة Q1 في الهندسة والذكاء الاصطناعي بالمنطقة (64+ بحثاً لطيبة) ومؤهلة لدعم التميز.",
        "editorial_contact": "Elsevier Editorial Manager",
        "url": "https://www.sciencedirect.com/journal/alexandria-engineering-journal",
    },
    {
        "name": "Computers & Education / Education and Information Technologies",
        "name_ar": "Education & Information Technologies (Springer)",
        "publisher_org": "Springer Nature",
        "disciplines": "education,cs_eng",
        "accepted_types": "empirical,review,engineering",
        "accepted_languages": "en",
        "indexing_tier": "wos_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 29,
        "median_weeks": 10,
        "min_words": 3500,
        "max_words": 9500,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Global Q1 SSCI/Scopus EdTech & e-learning journal from Springer; 0 APC in hybrid subscription mode and accepted for Taibah academic promotion.",
        "acceptance_notes_ar": "مجلة عالمية Q1 من Springer في تقنيات التعليم؛ 0 رسوم في المسار التقليدي ومعتمدة للترقيات العلمية بجامعة طيبة.",
        "editorial_contact": "Springer Editorial Manager",
        "url": "https://link.springer.com/journal/10639",
    },
    {
        "name": "SAGE Open",
        "name_ar": "SAGE Open (متعدد التخصصات الإنسانية والتربوية)",
        "publisher_org": "SAGE Publications",
        "disciplines": "humanities,education,business,law",
        "accepted_types": "empirical,theoretical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 4500,
        "taibah_waiver": 0,
        "taibah_papers_count": 37,
        "median_weeks": 9,
        "min_words": 3000,
        "max_words": 10000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Global Clarivate SSCI / Scopus Q1 mega-journal for social sciences, humanities, education, and business; lower APC than STEM journals.",
        "acceptance_notes_ar": "مجلة عالمية كبرى من SAGE مفهرسة في SSCI وScopus Q1 للعلوم الإنسانية والتربوية والإدارية، ومعتمدة في جامعة طيبة.",
        "editorial_contact": "SAGE Track ScholarOne",
        "url": "https://journals.sagepub.com/home/sgo",
    },
    {
        "name": "Journal of Islamic Accounting and Business Research (Emerald)",
        "name_ar": "Journal of Islamic Accounting & Business Research (Emerald)",
        "publisher_org": "Emerald Publishing",
        "disciplines": "business,law",
        "accepted_types": "empirical,theoretical,review",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q1",
        "apc_sar": 0,
        "taibah_waiver": 1,
        "taibah_papers_count": 19,
        "median_weeks": 10,
        "min_words": 4000,
        "max_words": 9000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Global Scopus Q1 / WoS ESCI Emerald journal specializing in Islamic finance, Saudi banking, and Sharia governance; 0 APC subscription track.",
        "acceptance_notes_ar": "مجلة عالمية Q1 من Emerald متخصصة في التمويل الإسلامي والمحاسبة والحوكمة الشرعية؛ مسار تقليدي بدون رسوم.",
        "editorial_contact": "Emerald ScholarOne",
        "url": "https://www.emeraldgrouppublishing.com/journal/jiabr",
    },
    {
        "name": "Cogent Education / Cogent Business & Management (Taylor & Francis)",
        "name_ar": "Cogent Series (Taylor & Francis)",
        "publisher_org": "Taylor & Francis",
        "disciplines": "education,business,humanities",
        "accepted_types": "empirical,review,theoretical",
        "accepted_languages": "en",
        "indexing_tier": "scopus_q2",
        "apc_sar": 4700,
        "taibah_waiver": 0,
        "taibah_papers_count": 41,
        "median_weeks": 7,
        "min_words": 3000,
        "max_words": 10000,
        "requires_irb": 0,
        "requires_structured_abstract": 1,
        "requires_data_statement": 1,
        "acceptance_notes": "Global Scopus Q2 / WoS ESCI Taylor & Francis journals with broad Saudi higher-education and management acceptance (~7-week decision).",
        "acceptance_notes_ar": "سلسلة عالمية من Taylor & Francis مفهرسة في Scopus Q2 وESCI بمعدل قبول وتجاوب سريع (~7 أسابيع) ومعتمدة بجامعة طيبة.",
        "editorial_contact": "Taylor & Francis Submission",
        "url": "https://www.tandfonline.com/journals/oaed20",
    },
]


def seed_publishers(force: bool = False) -> int:
    with get_conn() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM publishers").fetchone()[0]
        if existing > 0 and not force:
            return 0
        if force:
            conn.execute("DELETE FROM publishers")
        now = utc_now()
        for p in SEED_PUBLISHERS:
            conn.execute(
                """
                INSERT INTO publishers (
                    name, name_ar, publisher_org, disciplines, accepted_types,
                    accepted_languages, indexing_tier, apc_sar, taibah_waiver,
                    taibah_papers_count, median_weeks, min_words, max_words,
                    requires_irb, requires_structured_abstract, requires_data_statement,
                    acceptance_notes, acceptance_notes_ar, editorial_contact, url, verified, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    p["name"], p["name_ar"], p["publisher_org"], p["disciplines"],
                    p["accepted_types"], p["accepted_languages"], p["indexing_tier"],
                    p["apc_sar"], p["taibah_waiver"], p.get("taibah_papers_count", 0),
                    p["median_weeks"], p["min_words"], p["max_words"], p["requires_irb"],
                    p["requires_structured_abstract"], p["requires_data_statement"],
                    p["acceptance_notes"], p["acceptance_notes_ar"],
                    p.get("editorial_contact", ""), p["url"], now,
                ),
            )
        return len(SEED_PUBLISHERS)


def _split_tags(raw: str) -> list[str]:
    return [t.strip().lower() for t in (raw or "").split(",") if t.strip()]


def _indexing_rank(tier: str) -> int:
    order = {"peer_reviewed": 1, "arcif": 2, "scopus_q2": 3, "scopus_q1": 4, "wos_q1": 5}
    return order.get(tier, 1)


def _urgency_limit_weeks(urgency: str) -> int:
    return {"fast": 6, "standard": 10, "flexible": 52}.get(urgency, 10)


def extract_text_from_upload(filename: str, content: bytes) -> str:
    """Extract plain text from PDF, DOCX, TXT, or MD uploads safely."""
    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(io.BytesIO(content))
            pages = [page.extract_text() or "" for page in reader.pages[:40]]
            text = "\n".join(pages).strip()
            if text:
                return text
        except Exception:
            pass
        try:
            import pymupdf
            doc = pymupdf.open(stream=content, filetype="pdf")
            text = "\n".join(doc[i].get_text() for i in range(min(len(doc), 40))).strip()
            if text:
                return text
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not parse PDF: {exc}") from exc
        raise HTTPException(status_code=400, detail="PDF contains no extractable text (scanned image PDF).")

    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            paragraphs = []
            for p in root.iter():
                if p.tag.endswith("}p"):
                    runs = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                    if runs:
                        paragraphs.append("".join(runs))
            text = "\n".join(paragraphs).strip()
            if not text:
                raise HTTPException(status_code=400, detail="DOCX file has no readable text.")
            return text
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not parse DOCX: {exc}") from exc

    if ext in (".txt", ".md"):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="replace")
        text = text.strip()
        if not text:
            raise HTTPException(status_code=400, detail="Uploaded text file is empty.")
        return text

    raise HTTPException(
        status_code=400,
        detail="Unsupported file format. Please upload .pdf, .docx, .txt, or .md.",
    )


def extract_topic_keywords(title: str, text: str = "", limit: int = 5) -> list[str]:
    """Pull clean topic keywords for live OpenAlex, DOAJ & Crossref discovery."""
    source = f"{title} {text[:1200]}".lower()
    tokens = re.findall(r"[a-z]{4,}|[\u0621-\u064A]{3,}", source)
    counts: dict[str, int] = {}
    for tok in tokens:
        if tok in STOPWORDS:
            continue
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda x: x[1], reverse=True)
    return [k for k, _ in ranked[:limit]]


def analyze_manuscript_text(text: str, filename: str = "") -> dict[str, Any]:
    """Infer discipline, methodology, language, word count, keywords, and structural signals."""
    clean = re.sub(r"\s+", " ", text).strip()
    words = re.findall(r"[\w\u0600-\u06FF-]+", clean)
    word_count = len(words)

    arabic_chars = len(re.findall(r"[\u0600-\u06FF]", clean))
    latin_chars = len(re.findall(r"[A-Za-z]", clean))
    if arabic_chars > 80 and latin_chars > 120:
        language = "bilingual" if arabic_chars >= latin_chars * 0.25 else "en"
    elif arabic_chars > latin_chars:
        language = "ar"
    else:
        language = "en"

    lines = [re.sub(r"^#+\s*", "", ln).strip() for ln in text.splitlines() if ln.strip()]
    title = Path(filename).stem.replace("_", " ").replace("-", " ") if filename else "Untitled Research"
    for ln in lines[:12]:
        if 12 <= len(ln) <= 220 and not ln.lower().startswith(("abstract", "keywords", "ملخص", "الكلمات")):
            title = ln[:180]
            break

    lower = text.lower()
    disc_scores = {d: sum(lower.count(kw.lower()) for kw in kws) for d, kws in DISCIPLINE_KEYWORDS.items()}
    best_disc = max(disc_scores, key=lambda k: disc_scores[k])
    if disc_scores[best_disc] == 0:
        best_disc = "cs_eng" if language == "en" else "education"

    meth_scores = {m: sum(lower.count(kw.lower()) for kw in kws) for m, kws in METHODOLOGY_KEYWORDS.items()}
    best_meth = max(meth_scores, key=lambda k: meth_scores[k])
    if meth_scores[best_meth] == 0:
        best_meth = "empirical"

    has_abstract = bool(re.search(r"\b(abstract|summary)\b|ملخص|المستخلص", lower))
    has_keywords = bool(re.search(r"\bkeywords?\b|الكلمات المفتاحية|كلمات مفتاحية", lower))
    has_methods = bool(re.search(r"\b(methodology|methods|materials and methods)\b|المنهجية|منهج البحث|إجراءات الدراسة", lower))
    has_results = bool(re.search(r"\b(results|findings|discussion)\b|النتائج|المناقشة", lower))
    has_irb = bool(re.search(r"\b(irb|ethics committee|ethical approval|informed consent|helsinki)\b|لجنة الأخلاقيات|الموافقة الأخلاقية|أخلاقيات البحث", lower))
    has_taibah = bool(re.search(r"taibah university|جامعة طيبة|al-madinah|المدينة المنورة", lower))
    has_data_stmt = bool(re.search(r"data availability|github\.com|zenodo|available upon request|إتاحة البيانات", lower))
    has_orcid = bool(re.search(r"orcid\.org|\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b", text))

    ref_matches = re.findall(r"(?:^|\n)\s*(?:\[\d+\]|\d+\.\s+[A-Z\u0600-\u06FF])", text)
    doi_matches = re.findall(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", text)
    ref_count = max(len(ref_matches), len(doi_matches))
    if ref_count == 0 and re.search(r"\b(references|bibliography)\b|المراجع", lower):
        ref_count = 12

    detected_keywords = extract_topic_keywords(title, text)

    return {
        "title": title,
        "language": language,
        "discipline": best_disc,
        "research_type": best_meth,
        "word_count": word_count,
        "has_irb": has_irb,
        "has_taibah_affiliation": has_taibah,
        "has_structured_abstract": has_abstract and has_keywords and has_methods and has_results,
        "has_data_statement": has_data_stmt,
        "has_orcid": has_orcid,
        "reference_count": ref_count,
        "detected_keywords": detected_keywords,
        "sections_detected": {
            "abstract": has_abstract,
            "keywords": has_keywords,
            "methodology": has_methods,
            "results": has_results,
        },
        "preview": clean[:320],
    }


TAIBAH_OPENALEX_ID = "I23075662"  # https://openalex.org/I23075662 (ROR 01xv1nn60)


def _http_json(url: str, timeout: float = 5.5) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "TaibahPublish/1.2 (mailto:dsr@taibahu.edu.sa)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _discipline_query_hint(discipline: str) -> str:
    return {
        "medical": "medical clinical health",
        "science": "chemistry physics biology science",
        "cs_eng": "computer science engineering artificial intelligence",
        "education": "education learning pedagogy",
        "humanities": "humanities linguistics literature",
        "law": "law legal sharia governance",
        "business": "business finance management economics",
    }.get(discipline, "science")


def _tail_id(value: Any) -> str:
    return str(value or "").rstrip("/").split("/")[-1]


def _venue_key(name: str) -> str:
    return re.sub(r"[^a-z0-9ء-ي]+", "", (name or "").lower())


def discover_live_venues_and_connections(
    title: str,
    discipline: str,
    keywords_csv: str = "",
    openalex_key: str | None = None,
) -> dict[str, Any]:
    """Query OpenAlex, DOAJ & Crossref concurrently for live journals and Taibah University connections.

    Mirrors discoverLiveVenuesAndConnections in src/worker.ts.
    """
    if openalex_key is None:
        openalex_key = os.environ.get("OPENALEX_API_KEY", "")

    def ascii_only(terms: list[str]) -> list[str]:
        # Upstream indexes are English-first: Arabic-only terms return nothing, so fall back to the discipline hint.
        return [t for t in terms if re.fullmatch(r"[\x20-\x7e]+", t)]

    kws = [k.strip() for k in keywords_csv.split(",") if k.strip()]
    terms = ascii_only(kws)[:4] or ascii_only(extract_topic_keywords(title, "", limit=4))
    disc_hint_text = _discipline_query_hint(discipline)
    topic_query = " ".join(terms) if terms else disc_hint_text
    encoded_topic = urllib.parse.quote(topic_query)
    disc_hint = urllib.parse.quote(disc_hint_text)
    oa_key = f"&api_key={urllib.parse.quote(openalex_key)}" if openalex_key else ""
    since = f"{datetime.now(timezone.utc).year - 5}-01-01"

    def doaj_or(q: str) -> str:
        # DOAJ treats spaces as AND across journal metadata, which matched 0 journals on every test topic; OR restores recall.
        return urllib.parse.quote(" OR ".join(q.split()))

    taibah_venue_ids: set[str] = set()
    errors: list[str] = []

    def fetch_openalex() -> list[dict[str, Any]]:
        # Rank journals by how many recent articles on this topic they published.
        grp = _http_json(
            f"https://api.openalex.org/works?search={encoded_topic}&filter=from_publication_date:{since},type:article"
            f"&group_by=primary_location.source.id{oa_key}",
            timeout=6.5,
        )
        hits: dict[str, int] = {}
        for g in grp.get("group_by") or []:
            sid = _tail_id(g.get("key"))
            if not sid or sid == "unknown":
                continue
            hits[sid] = int(g.get("count") or 0)
            if len(hits) >= 20:
                break
        if not hits:
            return []
        src = _http_json(
            f"https://api.openalex.org/sources?filter=openalex:{'|'.join(hits)},type:journal&per_page=25"
            f"&select=id,display_name,host_organization_name,country_code,is_oa,is_in_doaj,apc_usd,summary_stats,homepage_url,issn_l{oa_key}",
            timeout=6.0,
        )
        out: list[dict[str, Any]] = []
        for s in src.get("results") or []:
            sid = _tail_id(s.get("id"))
            apc = s.get("apc_usd")
            is_oa = bool(s.get("is_oa"))
            if apc is not None and apc > 0:
                apc_display = f"{apc} USD"
            elif is_oa and apc == 0:
                apc_display = "0 (Free OA)"
            elif is_oa:
                apc_display = "Check portal"
            else:
                apc_display = "Subscription"
            issn_l = s.get("issn_l")
            out.append({
                "source": "OpenAlex",
                "openalex_id": sid,
                "journal": s.get("display_name") or "",
                "publisher": s.get("host_organization_name") or "",
                "country": s.get("country_code") or "",
                "has_apc": None if apc is None else apc > 0,
                "apc_display": apc_display,
                "weeks": None,
                "languages": [],
                "is_oa": is_oa,
                "in_doaj": bool(s.get("is_in_doaj")),
                "h_index": (s.get("summary_stats") or {}).get("h_index"),
                "topic_hits": hits.get(sid, 0),
                "url": s.get("homepage_url")
                or (f"https://portal.issn.org/resource/ISSN/{issn_l}" if issn_l else f"https://openalex.org/{sid}"),
            })
        out.sort(key=lambda j: j["topic_hits"], reverse=True)
        return out

    def fetch_doaj() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        data = _http_json(f"https://doaj.org/api/search/journals/{doaj_or(topic_query)}?pageSize=8")
        if not data.get("results"):
            data = _http_json(f"https://doaj.org/api/search/journals/{doaj_or(disc_hint_text)}?pageSize=8")
        for item in data.get("results", []):
            b = item.get("bibjson", {})
            apc = b.get("apc", {}) or {}
            apc_max = (apc.get("max") or [{}])[0] if apc.get("max") else {}
            links = b.get("ref", {}) or {}
            out.append({
                "source": "DOAJ",
                "journal": b.get("title") or "",
                "publisher": (b.get("publisher") or {}).get("name") or "Independent / University Press",
                "country": (b.get("publisher") or {}).get("country") or "",
                "has_apc": bool(apc.get("has_apc")),
                "apc_display": f"{apc_max.get('price', '')} {apc_max.get('currency', '')}".strip() if apc.get("has_apc") else "0 (Free OA)",
                "weeks": b.get("publication_time_weeks"),
                "languages": b.get("language") or [],
                "in_doaj": True,
                "url": links.get("journal") or links.get("aims_scope") or "https://doaj.org/",
            })
        return out

    def fetch_crossref_journals() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        data = _http_json(
            f"https://api.crossref.org/works?query={encoded_topic}&rows=12&filter=type:journal-article&select=DOI,container-title,publisher,ISSN",
        )
        seen: set[str] = set()
        for item in (data.get("message") or {}).get("items", []):
            j = (item.get("container-title") or [""])[0]
            if not j or j.lower() in seen:
                continue
            seen.add(j.lower())
            doi = item.get("DOI") or ""
            out.append({
                "source": "Crossref",
                "journal": j,
                "publisher": item.get("publisher") or "",
                "country": "",
                "has_apc": None,
                "apc_display": (item.get("ISSN") or [""])[0] or "Check portal",
                "weeks": None,
                "languages": [],
                "url": f"https://doi.org/{doi}" if doi else "https://search.crossref.org/",
            })
            if len(out) >= 6:
                break
        return out

    def taibah_from_openalex(q: str) -> list[dict[str, Any]]:
        data = _http_json(
            f"https://api.openalex.org/works?search={q}&filter=authorships.institutions.id:{TAIBAH_OPENALEX_ID}"
            f"&per_page=10&select=doi,title,publication_year,primary_location,authorships{oa_key}",
            timeout=6.5,
        )
        out: list[dict[str, Any]] = []
        for w in data.get("results") or []:
            names = [
                (a.get("author") or {}).get("display_name") or a.get("raw_author_name") or ""
                for a in w.get("authorships") or []
                if any(_tail_id(i.get("id")) == TAIBAH_OPENALEX_ID for i in a.get("institutions") or [])
            ]
            names = [n for n in names if n]
            if not names:
                continue
            src_obj = (w.get("primary_location") or {}).get("source") or {}
            if src_obj.get("id"):
                taibah_venue_ids.add(_tail_id(src_obj["id"]))
            doi = re.sub(r"^https?://doi\.org/", "", str(w.get("doi") or ""), flags=re.I)
            out.append({
                "researchers": names[:4],
                "title": str(w.get("title") or "")[:160],
                "journal": src_obj.get("display_name") or "",
                "publisher": src_obj.get("host_organization_name") or "",
                "year": w.get("publication_year") or "",
                "doi": doi,
                "url": f"https://doi.org/{doi}" if doi else "",
            })
            if len(out) >= 8:
                break
        return out

    def taibah_from_crossref(q: str) -> list[dict[str, Any]]:
        data = _http_json(
            f"https://api.crossref.org/works?query.affiliation=Taibah+University&query.bibliographic={q}"
            "&rows=15&select=DOI,title,container-title,publisher,author,published",
            timeout=6.0,
        )
        out: list[dict[str, Any]] = []
        for item in (data.get("message") or {}).get("items", []):
            taibah_authors = []
            for a in item.get("author") or []:
                full = f"{a.get('given', '')} {a.get('family', '')}".strip()
                if not full:
                    continue
                affs = " ".join((af.get("name") or "") for af in (a.get("affiliation") or [])).lower()
                if "taibah" in affs or "madinah" in affs:
                    taibah_authors.append(full)
            if not taibah_authors:
                continue
            pub_parts = ((item.get("published") or {}).get("date-parts") or [[None]])[0]
            out.append({
                "researchers": taibah_authors[:4],
                "title": ((item.get("title") or [""])[0])[:160],
                "journal": (item.get("container-title") or [""])[0],
                "publisher": item.get("publisher") or "",
                "year": (pub_parts[0] if pub_parts else "") or "",
                "doi": item.get("DOI") or "",
                "url": f"https://doi.org/{item.get('DOI')}" if item.get("DOI") else "",
            })
            if len(out) >= 6:
                break
        return out

    def fetch_taibah_researchers() -> list[dict[str, Any]]:
        # OpenAlex institution-ID filter first (Crossref affiliation strings confirmed ~1 in 15).
        try:
            found = taibah_from_openalex(encoded_topic) or taibah_from_openalex(disc_hint)
        except Exception as exc:
            errors.append(f"Taibah-OpenAlex: {_err_label(exc)}")
            found = []
        if found:
            return found
        try:
            return taibah_from_crossref(encoded_topic) or taibah_from_crossref(disc_hint)
        except Exception as exc:
            errors.append(f"Taibah-Crossref: {_err_label(exc)}")
            return []

    results: dict[str, list[dict[str, Any]]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futures = {
            "OpenAlex": ex.submit(fetch_openalex),
            "DOAJ": ex.submit(fetch_doaj),
            "Crossref": ex.submit(fetch_crossref_journals),
            "Taibah": ex.submit(fetch_taibah_researchers),
        }
        for label, fut in futures.items():
            try:
                results[label] = fut.result(timeout=14)
            except Exception as exc:
                errors.append(f"{label}: {_err_label(exc)}")
                results[label] = []

    # Topic-ranked OpenAlex venues first (capped so DOAJ's APC/review-time data keeps slots), then DOAJ, then Crossref.
    deduped: list[dict[str, Any]] = []
    seen_j: set[str] = set()
    for j in results["OpenAlex"][:12] + results["DOAJ"] + results["Crossref"]:
        key = _venue_key(j.get("journal", ""))
        if not key or key in seen_j:
            continue
        seen_j.add(key)
        if j.get("openalex_id") and j["openalex_id"] in taibah_venue_ids:
            j["taibah_published"] = True
        deduped.append(j)

    return {
        "query_used": topic_query,
        "live_journals": deduped[:18],
        "taibah_researchers": results["Taibah"],
        "official_connections": TAIBAH_CONNECTIONS,
        "live_errors": errors,
    }


def _err_label(exc: Exception) -> str:
    code = getattr(exc, "code", None)
    return f"HTTP {code}" if isinstance(code, int) else type(exc).__name__


def score_publisher(sub: dict[str, Any], pub: dict[str, Any]) -> tuple[float, bool, list[str], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Pure scoring + eligibility gate + tailored publisher actions."""
    score = 0.0
    reasons: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    blocking_gaps: list[str] = []
    actions: list[dict[str, Any]] = []

    disciplines = _split_tags(pub["disciplines"])
    types = _split_tags(pub["accepted_types"])
    langs = _split_tags(pub["accepted_languages"])

    if "all" in disciplines or sub["discipline"] in disciplines:
        score += WEIGHTS["discipline"]
        reasons.append({"code": "discipline_match", "params": {"discipline": sub["discipline"]}})
    else:
        gaps.append({"code": "discipline_mismatch", "params": {"discipline": sub["discipline"], "accepted": disciplines}})
        blocking_gaps.append("discipline_mismatch")

    if "all" in types or sub["research_type"] in types:
        score += WEIGHTS["research_type"]
        reasons.append({"code": "type_match", "params": {"type": sub["research_type"]}})
    else:
        gaps.append({"code": "type_mismatch", "params": {"type": sub["research_type"], "accepted": types}})

    lang_ok = (
        "all" in langs
        or sub["language"] in langs
        or (sub["language"] == "bilingual" and ("ar" in langs or "en" in langs))
    )
    if lang_ok:
        score += WEIGHTS["language"]
        reasons.append({"code": "language_match", "params": {"language": sub["language"]}})
    else:
        gaps.append({"code": "language_unsupported", "params": {"language": sub["language"], "accepted": langs}})
        blocking_gaps.append("language_unsupported")
        actions.append({"code": "act_translate", "severity": "blocker", "params": {"accepted": langs}})

    if _indexing_rank(pub["indexing_tier"]) >= _indexing_rank(sub["target_indexing"]):
        score += WEIGHTS["indexing"]
        reasons.append({"code": "indexing_match", "params": {"tier": pub["indexing_tier"]}})
    else:
        gaps.append({"code": "indexing_below_target", "params": {"have": pub["indexing_tier"], "target": sub["target_indexing"]}})

    effective_apc = 0 if (pub["taibah_waiver"] and sub.get("has_taibah_affiliation", 1)) else int(pub["apc_sar"])
    if effective_apc <= int(sub["max_apc_sar"]):
        score += WEIGHTS["apc_budget"]
        reasons.append({
            "code": "apc_within_budget" if not (pub["taibah_waiver"] and pub["apc_sar"] > 0) else "apc_waived_taibah",
            "params": {"apc": effective_apc, "budget": int(sub["max_apc_sar"])},
        })
    else:
        gaps.append({"code": "apc_over_budget", "params": {"apc": effective_apc, "budget": int(sub["max_apc_sar"])}})
        blocking_gaps.append("apc_over_budget")
        actions.append({"code": "act_dsr_grant", "severity": "high", "params": {"apc": effective_apc}})

    max_weeks = _urgency_limit_weeks(sub["urgency"])
    if int(pub["median_weeks"]) <= max_weeks:
        score += WEIGHTS["speed"]
        reasons.append({"code": "speed_match", "params": {"weeks": int(pub["median_weeks"])}})
    else:
        gaps.append({"code": "speed_slower", "params": {"weeks": int(pub["median_weeks"]), "target": max_weeks}})

    wc = int(sub["word_count"])
    min_w = pub["min_words"]
    max_w = pub["max_words"]
    wc_ok = (min_w is None or wc >= int(min_w)) and (max_w is None or wc <= int(max_w))
    irb_ok = (not pub["requires_irb"]) or bool(sub["has_irb"])

    if wc_ok and irb_ok:
        score += WEIGHTS["readiness"]
        reasons.append({"code": "readiness_ok", "params": {"words": wc}})
    else:
        if not wc_ok:
            gaps.append({"code": "word_count_out", "params": {"words": wc, "min": min_w, "max": max_w}})
            actions.append({"code": "act_word_count", "severity": "high", "params": {"words": wc, "min": min_w, "max": max_w}})
        if not irb_ok:
            gaps.append({"code": "needs_irb_approval", "params": {}})
            blocking_gaps.append("needs_irb_approval")
            actions.append({"code": "act_irb", "severity": "blocker", "params": {}})

    if pub["requires_structured_abstract"] and not sub.get("has_structured_abstract", 1):
        actions.append({"code": "act_structured_abstract", "severity": "high", "params": {}})
    if pub["requires_data_statement"] and not sub.get("has_data_statement", 0):
        actions.append({"code": "act_data_statement", "severity": "quick_win", "params": {}})
    if not sub.get("has_taibah_affiliation", 1):
        actions.append({"code": "act_taibah_affil", "severity": "blocker", "params": {}})

    eligible = len(blocking_gaps) == 0
    return round(min(score, SCORE_CAP), 4), eligible, blocking_gaps, reasons, gaps, actions


def recommend_global_changes(sub: dict[str, Any], ranked_matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []

    if not sub.get("has_taibah_affiliation", 1):
        recs.append({"code": "rec_taibah_affiliation", "severity": "blocker", "impact": "unlocks_waivers", "params": {}})

    if not sub.get("has_structured_abstract", 1):
        recs.append({"code": "rec_structured_abstract", "severity": "blocker", "impact": "prevents_desk_reject", "params": {}})

    if not sub.get("has_irb", 0) and sub["discipline"] in ("medical", "education", "business"):
        recs.append({
            "code": "rec_irb_statement",
            "severity": "high" if sub["discipline"] == "medical" else "quick_win",
            "impact": "compliance",
            "params": {},
        })

    wc = int(sub["word_count"])
    if wc < 2500:
        recs.append({"code": "rec_expand_manuscript", "severity": "high", "impact": "depth", "params": {"words": wc}})
    elif wc > 8500:
        recs.append({"code": "rec_trim_manuscript", "severity": "high", "impact": "speed", "params": {"words": wc}})

    if int(sub.get("reference_count", 0)) < 20:
        recs.append({
            "code": "rec_strengthen_refs",
            "severity": "high",
            "impact": "reviewer_confidence",
            "params": {"count": int(sub.get("reference_count", 0))},
        })

    if not sub.get("has_data_statement", 0):
        recs.append({"code": "rec_data_availability", "severity": "quick_win", "impact": "speed", "params": {}})

    if not sub.get("has_orcid", 0):
        recs.append({"code": "rec_add_orcid", "severity": "quick_win", "impact": "speed", "params": {}})

    eligible_top = [m for m in ranked_matches if m["eligible"]]
    if not eligible_top:
        recs.append({"code": "rec_no_eligible_matches", "severity": "blocker", "impact": "fit", "params": {}})
    elif eligible_top[0]["publisher"].get("taibah_waiver"):
        recs.append({
            "code": "rec_taibah_fast_path",
            "severity": "quick_win",
            "impact": "apc_saved",
            "params": {"journal": eligible_top[0]["publisher"]["name"]},
        })

    return recs


def rank_matches(submission_id: int) -> list[dict[str, Any]]:
    with get_conn() as conn:
        sub_row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        if not sub_row:
            raise HTTPException(status_code=404, detail="Submission not found")
        sub = dict(sub_row)
        pubs = [dict(r) for r in conn.execute("SELECT * FROM publishers").fetchall()]
        conn.execute("DELETE FROM matches WHERE submission_id = ?", (submission_id,))

        computed = []
        now = utc_now()
        for pub in pubs:
            score, eligible, blocking, reasons, gaps, actions = score_publisher(sub, pub)
            computed.append((pub, score, eligible, blocking, reasons, gaps, actions))

        computed.sort(
            key=lambda x: (1 if x[2] else 0, x[1], int(x[0].get("taibah_papers_count", 0)), -int(x[0]["median_weeks"])),
            reverse=True,
        )

        results = []
        for pub, score, eligible, blocking, reasons, gaps, actions in computed:
            conn.execute(
                """
                INSERT INTO matches (
                    submission_id, publisher_id, score, eligible,
                    blocking_gaps, reasons, gaps, publisher_actions, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    submission_id, pub["id"], score, 1 if eligible else 0,
                    json.dumps(blocking), json.dumps(reasons), json.dumps(gaps),
                    json.dumps(actions), now,
                ),
            )
            results.append({
                "publisher": pub,
                "score": score,
                "eligible": eligible,
                "highlighted": eligible and score >= HIGHLIGHT_AT,
                "blocking_gaps": blocking,
                "reasons": reasons,
                "gaps": gaps,
                "publisher_actions": actions,
            })
        return results


class SubmissionIn(BaseModel):
    researcher_name: str = Field(..., min_length=1, max_length=160)
    department: str = Field("", max_length=160)
    title: str = Field(..., min_length=1, max_length=240)
    discipline: str
    research_type: str
    language: str
    target_indexing: str
    max_apc_sar: int = Field(0, ge=0, le=100000)
    urgency: str = "standard"
    word_count: int = Field(4500, ge=1, le=200000)
    has_irb: bool = False
    has_taibah_affiliation: bool = True
    has_structured_abstract: bool = True
    has_data_statement: bool = False
    has_orcid: bool = False
    reference_count: int = Field(25, ge=0, le=1000)
    source_filename: str = ""
    extracted_summary: str = ""
    detected_keywords: str = ""
    include_live_discovery: bool = True


class DiscoverIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=240)
    discipline: str = "cs_eng"
    detected_keywords: str = ""


def _validate_submission(data: SubmissionIn) -> dict[str, Any]:
    if not data.researcher_name.strip():
        raise HTTPException(status_code=400, detail="researcher_name cannot be blank")
    if not data.title.strip():
        raise HTTPException(status_code=400, detail="title cannot be blank")
    if data.discipline not in DISCIPLINES:
        raise HTTPException(status_code=400, detail=f"Invalid discipline: {data.discipline}")
    if data.research_type not in RESEARCH_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid research_type: {data.research_type}")
    if data.language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Invalid language: {data.language}")
    if data.target_indexing not in INDEXINGS:
        raise HTTPException(status_code=400, detail=f"Invalid target_indexing: {data.target_indexing}")
    if data.urgency not in URGENCY_LEVELS:
        raise HTTPException(status_code=400, detail=f"Invalid urgency: {data.urgency}")
    return {
        "researcher_name": data.researcher_name.strip(),
        "department": data.department.strip(),
        "title": data.title.strip(),
        "discipline": data.discipline,
        "research_type": data.research_type,
        "language": data.language,
        "target_indexing": data.target_indexing,
        "max_apc_sar": data.max_apc_sar,
        "urgency": data.urgency,
        "word_count": data.word_count,
        "has_irb": 1 if data.has_irb else 0,
        "has_taibah_affiliation": 1 if data.has_taibah_affiliation else 0,
        "has_structured_abstract": 1 if data.has_structured_abstract else 0,
        "has_data_statement": 1 if data.has_data_statement else 0,
        "has_orcid": 1 if data.has_orcid else 0,
        "reference_count": data.reference_count,
        "source_filename": data.source_filename[:180],
        "extracted_summary": data.extracted_summary[:400],
        "detected_keywords": data.detected_keywords[:240],
    }


init_db()
# Keep seeded catalog updated when new venues are added cleanly
with get_conn() as _c:
    if _c.execute("SELECT COUNT(*) FROM publishers").fetchone()[0] < len(SEED_PUBLISHERS):
        seed_publishers(force=True)

app = FastAPI(title="Taibah Publish — Research-to-Publisher Matcher")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    return {
        "brand": "Taibah Publish",
        "university": "Taibah University",
        "catalog_count": len(SEED_PUBLISHERS),
        "catalog_verified": False,
        "catalog_disclaimer": "Publisher terms combine real Taibah University, Saudi & global academic venues (plus live OpenAlex/DOAJ/Crossref discovery & Taibah OpenAlex counts), while word/turnaround thresholds are illustrative. Always confirm Author Guidelines and DSR approved lists.",
        "weights": WEIGHTS,
        "score_capped_at": SCORE_CAP,
        "highlight_at": HIGHLIGHT_AT,
        "hard_gates": ["discipline_mismatch", "language_unsupported", "apc_over_budget", "needs_irb_approval"],
        "official_connections": TAIBAH_CONNECTIONS,
        "vocabularies": {
            "disciplines": list(DISCIPLINES),
            "research_types": list(RESEARCH_TYPES),
            "languages": list(LANGUAGES),
            "indexing_tiers": list(INDEXINGS),
            "urgency": list(URGENCY_LEVELS),
        },
    }


@app.get("/api/publishers")
def list_publishers() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM publishers ORDER BY taibah_waiver DESC, taibah_papers_count DESC, median_weeks ASC"
        ).fetchall()
        return [dict(r) for r in rows]


@app.get("/api/publishers/{publisher_id}")
def get_publisher(publisher_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM publishers WHERE id = ?", (publisher_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Publisher not found")
        return dict(row)


@app.post("/api/publishers/seed")
def trigger_seed(force: bool = Query(False)) -> dict[str, Any]:
    inserted = seed_publishers(force=force)
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM publishers").fetchone()[0]
    return {"inserted": inserted, "total": total}


@app.post("/api/manuscripts/analyze")
async def analyze_manuscript(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 15 MB limit")
    raw_name = Path(file.filename or "manuscript.txt").name
    text = extract_text_from_upload(raw_name, content)
    analysis = analyze_manuscript_text(text, raw_name)
    analysis["filename"] = raw_name
    return analysis


@app.post("/api/discover")
def discover_venues(payload: DiscoverIn) -> dict[str, Any]:
    if payload.discipline not in DISCIPLINES:
        raise HTTPException(status_code=400, detail="Invalid discipline")
    return discover_live_venues_and_connections(
        payload.title.strip(),
        payload.discipline,
        payload.detected_keywords.strip(),
    )


@app.get("/api/submissions")
def list_submissions() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM submissions ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


@app.post("/api/submissions", status_code=201)
def create_submission(payload: SubmissionIn) -> dict[str, Any]:
    clean = _validate_submission(payload)
    now = utc_now()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO submissions (
                researcher_name, department, title, discipline, research_type,
                language, target_indexing, max_apc_sar, urgency, word_count,
                has_irb, has_taibah_affiliation, has_structured_abstract,
                has_data_statement, has_orcid, reference_count,
                source_filename, extracted_summary, detected_keywords, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean["researcher_name"], clean["department"], clean["title"],
                clean["discipline"], clean["research_type"], clean["language"],
                clean["target_indexing"], clean["max_apc_sar"], clean["urgency"],
                clean["word_count"], clean["has_irb"], clean["has_taibah_affiliation"],
                clean["has_structured_abstract"], clean["has_data_statement"],
                clean["has_orcid"], clean["reference_count"],
                clean["source_filename"], clean["extracted_summary"],
                clean["detected_keywords"], now,
            ),
        )
        sub_id = cur.lastrowid
        sub = dict(conn.execute("SELECT * FROM submissions WHERE id = ?", (sub_id,)).fetchone())

    matches = rank_matches(sub_id)
    recommendations = recommend_global_changes(sub, matches)
    discovery = (
        discover_live_venues_and_connections(clean["title"], clean["discipline"], clean["detected_keywords"])
        if payload.include_live_discovery
        else {"query_used": "", "live_journals": [], "taibah_researchers": [], "official_connections": TAIBAH_CONNECTIONS, "live_errors": []}
    )
    return {
        "submission": sub,
        "matches": matches,
        "recommendations": recommendations,
        "discovery": discovery,
    }


@app.get("/api/submissions/{submission_id}")
def get_submission(submission_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Submission not found")
        return dict(row)


@app.get("/api/submissions/{submission_id}/matches")
def get_submission_matches(submission_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        sub_row = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
        if not sub_row:
            raise HTTPException(status_code=404, detail="Submission not found")
        sub = dict(sub_row)
        rows = conn.execute(
            """
            SELECT m.*, p.name, p.name_ar, p.publisher_org, p.disciplines, p.accepted_types,
                   p.accepted_languages, p.indexing_tier, p.apc_sar, p.taibah_waiver,
                   p.taibah_papers_count, p.median_weeks, p.min_words, p.max_words, p.requires_irb,
                   p.requires_structured_abstract, p.requires_data_statement,
                   p.acceptance_notes, p.acceptance_notes_ar, p.editorial_contact, p.url, p.verified
            FROM matches m
            JOIN publishers p ON p.id = m.publisher_id
            WHERE m.submission_id = ?
            ORDER BY m.eligible DESC, m.score DESC, p.taibah_papers_count DESC, p.median_weeks ASC
            """,
            (submission_id,),
        ).fetchall()

        matches = []
        for r in rows:
            d = dict(r)
            pub = {
                "id": d["publisher_id"], "name": d["name"], "name_ar": d["name_ar"],
                "publisher_org": d["publisher_org"], "disciplines": d["disciplines"],
                "accepted_types": d["accepted_types"], "accepted_languages": d["accepted_languages"],
                "indexing_tier": d["indexing_tier"], "apc_sar": d["apc_sar"],
                "taibah_waiver": d["taibah_waiver"], "taibah_papers_count": d["taibah_papers_count"],
                "median_weeks": d["median_weeks"], "min_words": d["min_words"],
                "max_words": d["max_words"], "requires_irb": d["requires_irb"],
                "requires_structured_abstract": d["requires_structured_abstract"],
                "requires_data_statement": d["requires_data_statement"],
                "acceptance_notes": d["acceptance_notes"], "acceptance_notes_ar": d["acceptance_notes_ar"],
                "editorial_contact": d["editorial_contact"], "url": d["url"], "verified": d["verified"],
            }
            matches.append({
                "publisher": pub,
                "score": d["score"],
                "eligible": bool(d["eligible"]),
                "highlighted": bool(d["eligible"]) and d["score"] >= HIGHLIGHT_AT,
                "blocking_gaps": json.loads(d["blocking_gaps"]),
                "reasons": json.loads(d["reasons"]),
                "gaps": json.loads(d["gaps"]),
                "publisher_actions": json.loads(d["publisher_actions"]),
            })
    recommendations = recommend_global_changes(sub, matches)
    return {"submission": sub, "matches": matches, "recommendations": recommendations}


@app.delete("/api/submissions/{submission_id}")
def delete_submission(submission_id: int) -> dict[str, Any]:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM submissions WHERE id = ?", (submission_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Submission not found")
        return {"deleted": submission_id}


ALLOWED_STATIC = {
    "index.html": ("text/html; charset=utf-8", BASE_DIR / "public" / "index.html"),
    "styles.css": ("text/css; charset=utf-8", BASE_DIR / "public" / "styles.css"),
    "app.js": ("application/javascript; charset=utf-8", BASE_DIR / "public" / "app.js"),
}


@app.get("/")
def serve_index() -> FileResponse:
    media_type, path = ALLOWED_STATIC["index.html"]
    return FileResponse(path, media_type=media_type)


@app.get("/{filename}")
def serve_static_asset(filename: str) -> FileResponse:
    safe_name = os.path.basename(urllib.parse.unquote(filename))
    if safe_name in ALLOWED_STATIC and safe_name == filename:
        media_type, path = ALLOWED_STATIC[safe_name]
        return FileResponse(path, media_type=media_type)
    raise HTTPException(status_code=404, detail="Not found")
