/* Taibah Publish — RTL-first bilingual client (Arabic default, English toggle).
   Uses createElement + textContent exclusively (never innerHTML) so uploaded
   manuscript titles and metadata cannot execute script. */
(function () {
  "use strict";

  const LANG_KEY = "taibah_publish.lang";
  const SVG_NS = "http://www.w3.org/2000/svg";
  const RING_R = 32;
  const RING_C = 2 * Math.PI * RING_R;

  const CRITERIA = [
    "discipline",
    "research_type",
    "language",
    "indexing",
    "apc_budget",
    "speed",
    "readiness",
  ];

  const CODE_CRITERION = {
    discipline_match: "discipline",
    discipline_mismatch: "discipline",
    type_match: "research_type",
    type_mismatch: "research_type",
    language_match: "language",
    language_unsupported: "language",
    indexing_match: "indexing",
    indexing_below_target: "indexing",
    apc_within_budget: "apc_budget",
    apc_waived_taibah: "apc_budget",
    apc_over_budget: "apc_budget",
    speed_match: "speed",
    speed_slower: "speed",
    readiness_ok: "readiness",
    word_count_out: "readiness",
    needs_irb_approval: "readiness",
  };

  const TERMS = {
    discipline: {
      medical: ["العلوم الطبية والصحية", "Medical & Health Sciences"],
      science: ["العلوم الأساسية والبيئية", "Basic & Life Sciences"],
      cs_eng: ["الحاسب والهندسة", "CS & Engineering"],
      education: ["العلوم التربوية والنفسية", "Education & Psychology"],
      humanities: ["الآداب والعلوم الإنسانية", "Arts & Humanities"],
      law: ["الحقوق والشريعة والأنظمة", "Law & Shariah"],
      business: ["الأعمال والاقتصاد", "Business & Economics"],
      all: ["جميع التخصصات", "All disciplines"],
    },
    research_type: {
      empirical: ["دراسة ميدانية / تطبيقية", "Empirical study"],
      clinical: ["دراسة سريرية", "Clinical study"],
      review: ["مراجعة منهجية / أدبية", "Systematic / literature review"],
      engineering: ["تصميم هندسي / برمجي", "Engineering / prototype"],
      theoretical: ["بحث نظري / تأصيلي", "Theoretical / doctrinal"],
      all: ["جميع الأنواع", "All types"],
    },
    language: {
      ar: ["العربية", "Arabic"],
      en: ["الإنجليزية", "English"],
      bilingual: ["ثنائي اللغة (عربي/إنجليزي)", "Bilingual (AR/EN)"],
      all: ["جميع اللغات", "All languages"],
    },
    indexing: {
      wos_q1: ["Clarivate WoS (Q1)", "Clarivate WoS (Q1)"],
      scopus_q1: ["Scopus Q1", "Scopus Q1"],
      scopus_q2: ["Scopus Q2", "Scopus Q2"],
      arcif: ["Arcif (عربي محكّم)", "Arcif (Arabic Indexed)"],
      peer_reviewed: ["مجلة محكّمة معتمدة", "Peer-reviewed journal"],
    },
    urgency: {
      fast: ["سريع (≤ 6 أسابيع)", "Fast-track (≤ 6 weeks)"],
      standard: ["قياسي (≤ 10 أسابيع)", "Standard (≤ 10 weeks)"],
      flexible: ["مرن (أي مدة)", "Flexible (any timeline)"],
    },
    weight: {
      discipline: ["تطابق التخصص العلمي", "Discipline fit"],
      research_type: ["نوع البحث والمنهجية", "Methodology & type"],
      language: ["لغة النشر", "Language acceptance"],
      indexing: ["مستوى التصنيف والفهرسة", "Indexing tier"],
      apc_budget: ["رسوم النشر / إعفاء جامعة طيبة", "APC budget / Taibah waiver"],
      speed: ["سرعة التحكيم والقرار", "Review turnaround"],
      readiness: ["عدد الكلمات والأخلاقيات", "Word count & IRB readiness"],
    },
  };

  const I18N = {
    ar: {
      hero_title: "بحثك يستحق المجلة الصحيحة",
      hero_cta: "ابدأ التحليل",
      stat_pubs: "ناشراً ووعاءً معتمداً",
      stat_factors: "معايير لقياس الملاءمة",
      stat_live: "رصد حي عبر DOAJ و Crossref",
      doc_title: "نشر طيبة | مطابقة الأبحاث بالناشرين العالميين المعتمدين بجامعة طيبة",
      brand: "نشر طيبة",
      tagline: "ربط باحثي جامعة طيبة بالناشرين العالميين والإقليميين المعتمدين وتسريع القبول العلمي",
      upload_title: "1. ارفع مسودة البحث للتحليل التلقائي",
      upload_lede: "ارفع ملف البحث ليقوم الوكيل باستخراج التخصص واللغة وعدد الكلمات واكتشاف نواقص القبول السريع.",
      drop_cta: "اسحب ملف البحث هنا أو اضغط للاختيار",
      drop_formats: "PDF · DOCX · TXT · MD (حتى 15 ميجابايت)",
      profile: "2. بيانات البحث والتفضيلات",
      profile_lede: "راجع الحقول المستخرجة أو عدّلها يدوياً ثم اطلب مطابقة الناشرين وتوصيات التعديل.",
      f_researcher: "اسم الباحث الرئيسي",
      ph_researcher: "مثال: د. سارة الحربي",
      f_department: "الكلية / القسم في جامعة طيبة",
      ph_department: "مثال: كلية علوم وهندسة الحاسب",
      f_title: "عنوان البحث",
      ph_title: "أدخل عنوان الورقة العلمية",
      f_discipline: "التخصص العلمي",
      f_type: "نوع المنهجية",
      f_language: "لغة البحث",
      f_indexing: "التصنيف المستهدف",
      f_apc: "أقصى ميزانية رسوم نشر (ريال)",
      f_urgency: "سرعة النشر المطلوبة",
      f_words: "عدد الكلمات",
      f_refs: "عدد المراجع",
      f_taibah: "انتساب جامعة طيبة مذكور بصيغته الرسمية",
      f_abstract: "يتضمن ملخصاً مهيكلاً وكلمات مفتاحية ومنهجية ونتائج",
      f_irb: "تتوفر موافقة أخلاقيات البحث (IRB)",
      f_data: "يتضمن بيان إتاحة البيانات (Data Availability)",
      f_orcid: "يتضمن معرف ORCID للباحثين",
      find_matches: "طابق مع الناشرين واقترح التعديلات",
      how_scored: "كيف يقيّم الوكيل الملاءمة",
      weights_note: "الحد الأعلى {cap}. التخصص واللغة والميزانية وشرط IRB بوابات أهلية إلزامية لا يعلو فيها ناشر غير مؤهل.",
      empty_results: "ارفع مسودة بحثك أو أدخل بياناته في اليمين لتحصل على الناشرين المناسبين وخطة التعديلات السريعة.",
      recs_title: "توصيات الوكيل لتسريع القبول وتجنب الرفض المكتبي",
      recs_lede: "تعديلات عملية مرتبة حسب الأولوية قبل الإرسال للناشر.",
      recs_badge: "{n} توصية",
      recs_ready: "جاهز للرفع",
      results_title: "الناشرون والمجلات المرتبة لبحث: {title}",
      results_sub: "مؤهل لـ {eligible} من {total} ناشر · {top} تطابقات قوية (≥ {at})",
      top_flag: "أفضل تطابق",
      blocked_flag: "غير مؤهل",
      waiver_flag: "بدون رسوم / إعفاء طيبة",
      sample_flag: "شروط استرشادية",
      official_link: "بوابة المجلة الرسمية ↗",
      cover_btn: "مسودة خطاب التقديم (Cover Letter)",
      hide_cover: "إخفاء الخطاب",
      weeks_est: "متوسط القرار: ~{w} أسابيع",
      apc_free: "الرسوم: 0 ريال",
      apc_paid: "الرسوم التقديرية: {apc} ريال",
      words_range: "نطاق الكلمات: {min}-{max}",
      list_sep: "، ",
      score_label: "الملاءمة {pct}",
      msg_uploading: "جارٍ قراءة البحث وتحليل بنيته…",
      msg_uploaded: "تم تحليل «{name}»: {words} كلمة · تم رصد {secs} أقسام أساسية.",
      msg_matching: "جارٍ المطابقة وإعداد خطة التسريع…",
      msg_done: "تمت مطابقة {n} ناشراً وإعداد {r} توصيات.",
      msg_err: "تعذّر التنفيذ: {detail}",
      disclaimer: "تنبيه معرفي: تشمل القائمة ناشرين عالميين معتمدين لدى جامعة طيبة (Elsevier, Springer Nature, Nature, Wiley, Taylor & Francis, IEEE, ACS, SAGE, Emerald, BMJ, Frontiers, PLOS, MDPI) إلى جانب مجلات الجامعة؛ تحقّق دائماً من استمرار فهرسة المجلة في Scopus/WoS ومن قوائم عمادة البحث العلمي قبل التقديم.",
      footnote: "نشر طيبة: أداة مساعدة لباحثي جامعة طيبة لاختيار المجلات العالمية والإقليمية المعتمدة. بوابة الناشر وعمادة البحث العلمي هما المرجع الرسمي.",
      sev_blocker: "عائق قبول",
      sev_high: "أثر مرتفع",
      sev_quick_win: "تحسين سريع",
      badge_abs: "الملخص",
      badge_kw: "الكلمات المفتاحية",
      badge_meth: "المنهجية",
      badge_res: "النتائج",
      badge_taibah: "انتساب طيبة",
      badge_irb: "IRB",
      badge_orcid: "ORCID",
      pub_actions_title: "تعديلات مخصصة للقبول السريع في هذا الوعاء:",
      flt_all: "الكل",
      flt_eligible: "المؤهلة فقط",
      flt_free: "0 رسوم / إعفاء طيبة",
      flt_fast: "سريع (≤ 6 أسابيع)",
      flt_q1: "Q1 / WoS",
      taibah_count_badge: "{c} بحثاً من طيبة",
      disc_title: "اكتشاف عميق: مجلات إضافية وروابط باحثي جامعة طيبة",
      disc_sub: "استعلام حي من OpenAlex وDOAJ وCrossref لبحثك ({q})",
      disc_hits: "{n} بحثاً في موضوعك (5 سنوات)",
      disc_taibah_here: "نشر فيها باحثو طيبة",
      disc_badge: "{j} مجلة · {t} صلة بطيبة",
      disc_journals_title: "مجلات علمية حية مطابقة لموضوعك (DOAJ / Crossref)",
      disc_taibah_title: "أبحاث وباحثون من جامعة طيبة في نفس المجال",
      disc_official_title: "جهات التواصل الرسمية بجامعة طيبة والمكتبة الرقمية",
      disc_empty_j: "لم تُرصد نتائج حية إضافية حالياً، اعتمد على القائمة المصنفة أعلاه.",
      disc_empty_t: "لم تُرصد أبحاث مطابقة بالاسم الدقيق؛ راسل dsr@taibahu.edu.sa لربطك بمجموعات القسم البحثية.",
      no_filter_matches: "لا توجد مجلات مطابقة لهذا الفلتر، اختر «الكل» لعرض جميع الـ 34 وعاءً عالمياً وإقليمياً.",
      // Checklist phrases
      discipline_match: "التخصص: {discipline} ضمن نطاق المجلة",
      discipline_mismatch: "التخصص: تقبل {accepted} وليس {discipline}",
      type_match: "المنهجية: تقبل {type}",
      type_mismatch: "المنهجية: تفضل {accepted} وليس {type}",
      language_match: "اللغة: تقبل {language}",
      language_unsupported: "اللغة: تشترط {accepted} (بحثك {language})",
      indexing_match: "الفهرسة: تحقق هدفك ({tier})",
      indexing_below_target: "الفهرسة: {have} أقل من الهدف ({target})",
      apc_within_budget: "الرسوم: {apc} ريال ضمن ميزانيتك ({budget} ريال)",
      apc_waived_taibah: "الرسوم: 0 ريال (مشمول بإعفاء/مسار جامعة طيبة)",
      apc_over_budget: "الرسوم: {apc} ريال تتجاوز ميزانيتك ({budget} ريال)",
      speed_match: "السرعة: متوسط التحكيم ~{weeks} أسابيع ضمن هدفك",
      speed_slower: "السرعة: ~{weeks} أسابيع أبطأ من هدفك (≤ {target})",
      readiness_ok: "الجاهزية: عدد الكلمات ({words}) ومتطلبات الأخلاقيات مستوفاة",
      word_count_out: "عدد الكلمات: {words} خارج النطاق ({min}-{max})",
      needs_irb_approval: "تشترط موافقة أخلاقيات البحث (IRB)",
      // Global recommendation phrases
      rec_taibah_affiliation: "أضف الصيغة الرسمية للانتساب في الصفحة الأولى: «Taibah University, Al-Madinah Al-Munawwarah, Saudi Arabia» لضمان احتساب النشر وأهلية دعم العمادة.",
      rec_structured_abstract: "قسّم الملخص إلى بنية واضحة (الهدف، المنهجية، النتائج، الخلاصة) مع 4-6 كلمات مفتاحية؛ غيابها سبب شائع للرفض المكتبي السريع.",
      rec_irb_statement: "أضف فقرة صريحة لموافقة لجنة أخلاقيات البحث (IRB) وموافقة المشاركين في قسم المنهجية قبل الرفع.",
      rec_expand_manuscript: "عدد الكلمات ({words}) قصير نسبياً لمعظم المجلات؛ وسّع قسم المناقشة ومقارنة الدراسات السابقة إلى 3,000+ كلمة.",
      rec_trim_manuscript: "عدد الكلمات ({words}) مرتفع؛ اختصر المقدمة والجداول المكررة دون 8,000 كلمة لتفادي رفض الحدود الشكلية.",
      rec_strengthen_refs: "عدد المراجع المرصود ({count}) منخفض؛ عزّز المراجعة بمراجع حديثة (آخر 5 سنوات) بأرقام DOI لرفع ثقة المحكمين.",
      rec_data_availability: "أضف فقرة «Data Availability Statement» و«Author Contributions (CRediT)» في نهاية الورقة؛ المجلات العالمية تطلبهما عند الإرسال.",
      rec_add_orcid: "اربط معرف ORCID لجميع المؤلفين في صفحة العنوان؛ مجلات Elsevier وTaylor & Francis وIEEE تتطلبه قبل بدء التحكيم.",
      rec_no_eligible_matches: "لا توجد مجلة مؤهلة حالياً وفق القيود المختارة، راجع التخصص أو اللغة أو ميزانية الرسوم أعلاه.",
      rec_taibah_fast_path: "أفضل خيار مؤهل لك ({journal}) لا يفرض رسوم نشر أو مشمول بمسار جامعة طيبة، راجع تنسيقه وأرسله أولاً.",
      // Publisher-specific actions
      act_translate: "ترجم المخطوطة أو الملخص إلى: {accepted}.",
      act_dsr_grant: "قدّم على منحة تغطية رسوم النشر عبر عمادة البحث العلمي بجامعة طيبة ({apc} ريال) أو اختر مجلة بدون رسوم.",
      act_word_count: "اضبط طول البحث من {words} كلمة ليصبح ضمن {min}-{max} كلمة.",
      act_irb: "أرفق رقم موافقة IRB / اللجنة الأخلاقية قبل التقديم لتجنب الرفض الفوري.",
      act_structured_abstract: "أعد تنسيق الملخص ليكون مهيكلاً مع الكلمات المفتاحية.",
      act_data_statement: "أضف بيان إتاحة البيانات (Data Availability Statement) في نهاية المخطوطة.",
      act_taibah_affil: "ثبّت انتساب جامعة طيبة في بيانات المؤلفين قبل الرفع.",
    },
    en: {
      hero_title: "Your research deserves the right journal",
      hero_cta: "Start analysis",
      stat_pubs: "recognized publishers and venues",
      stat_factors: "factors in every fit score",
      stat_live: "live discovery via DOAJ and Crossref",
      doc_title: "Taibah Publish | Global Journals Accepted by Taibah University",
      brand: "Taibah Publish",
      tagline: "Match Taibah researchers to global & regional publishers recognized by Taibah DSR",
      upload_title: "1. Upload Manuscript for Auto-Analysis",
      upload_lede: "Upload your draft so the agent detects discipline, language, word count, and quick-publish gaps.",
      drop_cta: "Drop your manuscript here or click to browse",
      drop_formats: "PDF · DOCX · TXT · MD (up to 15 MB)",
      profile: "2. Research Profile & Preferences",
      profile_lede: "Review extracted signals or edit manually, then match publishers and generate revision tips.",
      f_researcher: "Lead researcher",
      ph_researcher: "e.g. Dr. Sarah Al-Harbi",
      f_department: "College / Department at Taibah University",
      ph_department: "e.g. College of Computer Science & Engineering",
      f_title: "Manuscript title",
      ph_title: "Enter your research paper title",
      f_discipline: "Discipline",
      f_type: "Methodology / type",
      f_language: "Manuscript language",
      f_indexing: "Target indexing",
      f_apc: "Max APC budget (SAR)",
      f_urgency: "Desired turnaround",
      f_words: "Word count",
      f_refs: "Reference count",
      f_taibah: "Official Taibah University affiliation included",
      f_abstract: "Structured abstract, keywords, methods & results present",
      f_irb: "IRB / Ethics approval number ready",
      f_data: "Data Availability Statement included",
      f_orcid: "Author ORCID iDs included",
      find_matches: "Match Publishers & Recommend Changes",
      how_scored: "How the agent scores fit",
      weights_note: "Capped at {cap}. Discipline, language, APC budget, and IRB are hard eligibility gates.",
      empty_results: "Upload a manuscript or fill in the research profile to see ranked publishers and fast-track edits.",
      recs_title: "Agent Recommendations to Get Published Faster",
      recs_lede: "Prioritized edits to prevent desk rejection and shorten peer review.",
      recs_badge: "{n} actions",
      recs_ready: "Submission-ready",
      results_title: "Official Publishers Ranked for: {title}",
      results_sub: "{eligible} of {total} eligible · {top} strong matches (≥ {at})",
      top_flag: "Top match",
      blocked_flag: "Not eligible",
      waiver_flag: "0 APC / Taibah Waiver",
      sample_flag: "Illustrative terms",
      official_link: "Official journal portal ↗",
      cover_btn: "Draft Cover Letter",
      hide_cover: "Hide Cover Letter",
      weeks_est: "Median decision: ~{w} weeks",
      apc_free: "APC: 0 SAR",
      apc_paid: "Est. APC: {apc} SAR",
      words_range: "Word limit: {min}-{max}",
      list_sep: ", ",
      score_label: "Fit {pct}",
      msg_uploading: "Parsing manuscript and auditing structure…",
      msg_uploaded: "Analyzed “{name}”: {words} words · {secs} core sections detected.",
      msg_matching: "Scoring publishers and building action plan…",
      msg_done: "Ranked {n} publishers with {r} prioritized recommendations.",
      msg_err: "Request failed: {detail}",
      disclaimer: "Integrity note: Listed venues span global publishers recognized by Taibah University (Elsevier, Springer Nature, Nature, Wiley, Taylor & Francis, IEEE, ACS, SAGE, Emerald, BMJ, Frontiers, PLOS, MDPI) plus Taibah DSR journals. Always verify active WoS/Scopus indexing and current DSR lists.",
      footnote: "Taibah Publish: advisory matcher for Taibah University researchers. Official publisher portals and Taibah DSR remain the authority.",
      sev_blocker: "Blocker",
      sev_high: "High impact",
      sev_quick_win: "Quick win",
      badge_abs: "Abstract",
      badge_kw: "Keywords",
      badge_meth: "Methods",
      badge_res: "Results",
      badge_taibah: "Taibah Affil.",
      badge_irb: "IRB",
      badge_orcid: "ORCID",
      pub_actions_title: "Specific edits to speed up acceptance here:",
      flt_all: "All",
      flt_eligible: "Eligible Only",
      flt_free: "0 APC / Waiver",
      flt_fast: "Fast ≤ 6w",
      flt_q1: "Q1 / WoS",
      taibah_count_badge: "{c} Taibah papers",
      disc_title: "Deep Discovery: Live Scientific Journals & Taibah Connections",
      disc_sub: "Live OpenAlex, DOAJ & Crossref scan for: {q}",
      disc_hits: "{n} topic papers (5y)",
      disc_taibah_here: "Taibah authors publish here",
      disc_badge: "{j} journals · {t} Taibah links",
      disc_journals_title: "Live Topic-Matched Journals (DOAJ / Crossref)",
      disc_taibah_title: "Taibah University Researchers Publishing in This Topic",
      disc_official_title: "Official Taibah DSR & SDL Connections",
      disc_empty_j: "No additional live venues returned; use the 34 curated venues above.",
      disc_empty_t: "No exact-topic Taibah papers matched; contact dsr@taibahu.edu.sa to connect with departmental research groups.",
      no_filter_matches: "No venues match this filter; switch to All to inspect all 34 global & regional venues.",
      discipline_match: "Discipline: {discipline} fits journal scope",
      discipline_mismatch: "Discipline: accepts {accepted}, not {discipline}",
      type_match: "Methodology: {type} is accepted",
      type_mismatch: "Methodology: prefers {accepted}, not {type}",
      language_match: "Language: {language} is accepted",
      language_unsupported: "Language: requires {accepted} (yours is {language})",
      indexing_match: "Indexing: meets target ({tier})",
      indexing_below_target: "Indexing: {have} is below target ({target})",
      apc_within_budget: "APC: {apc} SAR fits budget ({budget} SAR)",
      apc_waived_taibah: "APC: 0 SAR (Taibah University / SDL waiver path)",
      apc_over_budget: "APC: {apc} SAR exceeds budget ({budget} SAR)",
      speed_match: "Turnaround: ~{weeks} weeks meets your target",
      speed_slower: "Turnaround: ~{weeks} weeks slower than target (≤ {target})",
      readiness_ok: "Readiness: word count ({words}) & ethics gate met",
      word_count_out: "Word count: {words} outside {min}-{max}",
      needs_irb_approval: "Requires IRB / ethics approval",
      rec_taibah_affiliation: "Add standardized affiliation on page 1: “Taibah University, Al-Madinah Al-Munawwarah, Saudi Arabia” to qualify for DSR recognition and waivers.",
      rec_structured_abstract: "Structure your abstract (Background, Methods, Results, Conclusion) and add 4-6 keywords; missing structure causes fast desk rejections.",
      rec_irb_statement: "Add an explicit IRB / Ethics Committee approval statement and consent declaration in Methods before submission.",
      rec_expand_manuscript: "Manuscript length ({words} words) is short; expand Discussion and comparative literature above 3,000 words.",
      rec_trim_manuscript: "Manuscript length ({words} words) is long; tighten Introduction/tables under 8,000 words to avoid scope-limit desk rejection.",
      rec_strengthen_refs: "Detected only {count} references; add recent (last 5 years) DOI-indexed citations to strengthen reviewer confidence.",
      rec_data_availability: "Add a Data Availability Statement and CRediT Author Contributions section; required upfront by Elsevier/Taylor & Francis/Springer.",
      rec_add_orcid: "Include ORCID iDs for all authors on the title page; major portals block peer-review routing without them.",
      rec_no_eligible_matches: "No eligible publishers match current filters; adjust discipline, language, or APC budget above.",
      rec_taibah_fast_path: "Your top eligible venue ({journal}) requires 0 APC via Taibah/waiver path; format and submit there first.",
      act_translate: "Translate manuscript or abstract to: {accepted}.",
      act_dsr_grant: "Apply for Taibah DSR publication support ({apc} SAR) or pick a 0-APC venue.",
      act_word_count: "Adjust length from {words} to {min}-{max} words.",
      act_irb: "Include IRB / ethics approval number before submission.",
      act_structured_abstract: "Reformat abstract into structured headings + keywords.",
      act_data_statement: "Append a Data Availability Statement at the end.",
      act_taibah_affil: "Verify official Taibah University affiliation before upload.",
    },
  };

  let lang = localStorage.getItem(LANG_KEY) === "en" ? "en" : "ar";
  let pubFilter = "all";
  let lastPayload = null;
  let lastAnalysis = null;
  let metaCache = null;

  const $ = (id) => document.getElementById(id);

  function t(key, params = {}) {
    const dict = I18N[lang] || I18N.ar;
    let out = dict[key] || key;
    for (const [k, v] of Object.entries(params)) {
      const val = Array.isArray(v) ? v.map((x) => termValue(x)).join(dict.list_sep) : String(v ?? "");
      out = out.replaceAll(`{${k}}`, val);
    }
    return out;
  }

  function termValue(token) {
    for (const group of Object.values(TERMS)) {
      if (group[token]) return group[token][lang === "ar" ? 0 : 1];
    }
    return token;
  }

  function termIn(group, token) {
    return TERMS[group]?.[token]?.[lang === "ar" ? 0 : 1] || token;
  }

  function populateSelect(id, group, values, selected) {
    const sel = $(id);
    const prev = selected || sel.value || values[0];
    sel.textContent = "";
    for (const v of values) {
      const opt = document.createElement("option");
      opt.value = v;
      opt.textContent = termIn(group, v);
      if (v === prev) opt.selected = true;
      sel.appendChild(opt);
    }
  }

  function applyStaticI18n() {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.title = t("doc_title");
    $("lang-toggle").textContent = lang === "ar" ? "English" : "العربية";

    document.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    document.querySelectorAll("[data-i18n-ph]").forEach((el) => {
      el.setAttribute("placeholder", t(el.getAttribute("data-i18n-ph")));
    });

    if (metaCache) {
      const v = metaCache.vocabularies;
      populateSelect("discipline-select", "discipline", v.disciplines);
      populateSelect("type-select", "research_type", v.research_types);
      populateSelect("language-select", "languages", v.languages);
      populateSelect("indexing-select", "indexing", v.indexing_tiers);
      populateSelect("urgency-select", "urgency", v.urgency);
      // language vocabulary key differs slightly from TERMS key:
      populateSelect("language-select", "language", v.languages);
      renderWeights(metaCache);
    }
    $("disclaimer").textContent = t("disclaimer");
    if (lastAnalysis) renderScanBadges(lastAnalysis);
    if (lastPayload) renderResults(lastPayload);
  }

  function renderWeights(meta) {
    const ul = $("weights");
    ul.textContent = "";
    for (const k of CRITERIA) {
      const li = document.createElement("li");
      const name = document.createElement("span");
      name.textContent = termIn("weight", k);
      const pct = document.createElement("strong");
      pct.textContent = `${Math.round((meta.weights[k] || 0) * 100)}%`;
      li.append(name, pct);
      ul.appendChild(li);
    }
    const note = document.createElement("li");
    note.className = "w-note";
    note.textContent = t("weights_note", { cap: `${Math.round(meta.score_capped_at * 100)}%` });
    ul.appendChild(note);
  }

  function renderScanBadges(a) {
    const box = $("scan-badges");
    box.hidden = false;
    box.textContent = "";
    const s = a.sections_detected || {};
    const items = [
      [t("badge_abs"), !!s.abstract],
      [t("badge_kw"), !!s.keywords],
      [t("badge_meth"), !!s.methodology],
      [t("badge_res"), !!s.results],
      [t("badge_taibah"), !!a.has_taibah_affiliation],
      [t("badge_irb"), !!a.has_irb],
      [t("badge_orcid"), !!a.has_orcid],
    ];
    for (const [label, ok] of items) {
      const span = document.createElement("span");
      span.className = `scan-chip ${ok ? "is-ok" : "is-warn"}`;
      span.textContent = `${ok ? "✓" : "!"} ${label}`;
      box.appendChild(span);
    }
  }

  function buildRing(score, pctLabel) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 80 80");
    svg.setAttribute("class", "score-ring");
    svg.setAttribute("aria-label", pctLabel);

    const bg = document.createElementNS(SVG_NS, "circle");
    bg.setAttribute("class", "ring-bg");
    bg.setAttribute("cx", "40");
    bg.setAttribute("cy", "40");
    bg.setAttribute("r", String(RING_R));

    const fg = document.createElementNS(SVG_NS, "circle");
    fg.setAttribute("class", "ring-fg");
    fg.setAttribute("cx", "40");
    fg.setAttribute("cy", "40");
    fg.setAttribute("r", String(RING_R));
    fg.setAttribute("stroke-dasharray", RING_C.toFixed(2));
    fg.setAttribute("stroke-dashoffset", (RING_C * (1 - Math.max(0, Math.min(1, score)))).toFixed(2));

    const txt = document.createElementNS(SVG_NS, "text");
    txt.setAttribute("class", "ring-text");
    txt.setAttribute("x", "40");
    txt.setAttribute("y", "45");
    txt.setAttribute("text-anchor", "middle");
    txt.textContent = `${Math.round(score * 100)}%`;

    svg.append(bg, fg, txt);
    return svg;
  }

  function formatPhrase(entry) {
    const params = { ...(entry.params || {}) };
    if (params.discipline) params.discipline = termIn("discipline", params.discipline);
    if (params.type) params.type = termIn("research_type", params.type);
    if (params.language) params.language = termIn("language", params.language);
    if (params.tier) params.tier = termIn("indexing", params.tier);
    if (params.have) params.have = termIn("indexing", params.have);
    if (params.target && typeof params.target === "string") params.target = termIn("indexing", params.target);
    if (Array.isArray(params.accepted)) {
      params.accepted = params.accepted.map((x) => termValue(x)).join(I18N[lang].list_sep);
    }
    return t(entry.code, params);
  }

  function buildCoverLetter(sub, pub) {
    const jName = lang === "ar" ? pub.name_ar : pub.name;
    if (lang === "ar") {
      return (
        `السادة هيئة تحرير ${jName} المحترمين،\n\n` +
        `يسرني تقديم مخطوطة البحث المعنونة بـ:\n«${sub.title}»\n` +
        `للنظر في نشرها في مجلتكم الموقرة.\n\n` +
        `الباحث الرئيسي: ${sub.researcher_name}${sub.department ? `، ${sub.department}` : ""}، جامعة طيبة، المدينة المنورة، المملكة العربية السعودية.\n` +
        `نوع الدراسة: ${termIn("research_type", sub.research_type)} | التخصص: ${termIn("discipline", sub.discipline)} | عدد الكلمات: ${sub.word_count}.\n` +
        `نؤكد أصالة هذا العمل وعدم نشره أو تقديمه لأي وعاء نشر آخر، والتزامنا بكافة ضوابط النشر العلمي وأخلاقيات البحث.`
      );
    }
    return (
      `Dear Editor-in-Chief, ${pub.name},\n\n` +
      `Please consider our manuscript titled:\n"${sub.title}"\n` +
      `for publication in ${pub.name}.\n\n` +
      `Lead Author: ${sub.researcher_name}${sub.department ? `, ${sub.department}` : ""}, Taibah University, Al-Madinah Al-Munawwarah, Saudi Arabia.\n` +
      `Study Type: ${termIn("research_type", sub.research_type)} | Discipline: ${termIn("discipline", sub.discipline)} | Word Count: ${sub.word_count}.\n` +
      `We confirm this manuscript is original, unpublished, not under consideration elsewhere, and complies with ethical and data-reporting standards.`
    );
  }

  function renderResults(payload) {
    const { submission, matches, recommendations } = payload;
    $("results-empty").hidden = true;
    $("results").hidden = false;

    // 1. Recommendations Panel
    const recsList = $("recs-list");
    recsList.textContent = "";
    const recs = recommendations || [];
    $("recs-count").textContent = recs.length ? t("recs_badge", { n: recs.length }) : t("recs_ready");
    for (const r of recs) {
      const li = document.createElement("li");
      li.className = "rec-item";
      const sev = document.createElement("span");
      sev.className = `rec-sev sev-${r.severity}`;
      sev.textContent = t(`sev_${r.severity}`);
      const msg = document.createElement("span");
      msg.textContent = t(r.code, r.params || {});
      li.append(sev, msg);
      recsList.appendChild(li);
    }

    // 2. Ranked Publishers Header
    const eligibleCount = matches.filter((m) => m.eligible).length;
    const topCount = matches.filter((m) => m.highlighted).length;
    $("results-title").textContent = t("results_title", { title: submission.title });
    $("results-sub").textContent = t("results_sub", {
      eligible: eligibleCount,
      total: matches.length,
      top: topCount,
      at: `${Math.round((metaCache?.highlight_at || 0.55) * 100)}%`,
    });

    // 3. Match Cards (with active filter)
    const ul = $("match-list");
    ul.textContent = "";
    const filtered = matches.filter((m) => {
      const pub = m.publisher;
      const effApc = pub.taibah_waiver && submission.has_taibah_affiliation ? 0 : pub.apc_sar;
      if (pubFilter === "eligible") return m.eligible;
      if (pubFilter === "free") return effApc === 0;
      if (pubFilter === "fast") return Number(pub.median_weeks) <= 6;
      if (pubFilter === "q1") return pub.indexing_tier === "wos_q1" || pub.indexing_tier === "scopus_q1";
      return true;
    });

    if (filtered.length === 0) {
      const emptyLi = document.createElement("li");
      emptyLi.className = "panel empty-state";
      emptyLi.textContent = t("no_filter_matches");
      ul.appendChild(emptyLi);
    }

    for (const m of filtered) {
      const pub = m.publisher;
      const li = document.createElement("li");
      li.className = `match-card${m.highlighted ? " is-top" : ""}${!m.eligible ? " is-blocked" : ""}`;

      const ringWrap = document.createElement("div");
      ringWrap.className = "ring-wrap";
      ringWrap.appendChild(buildRing(m.score, t("score_label", { pct: `${Math.round(m.score * 100)}%` })));

      const body = document.createElement("div");
      const top = document.createElement("div");
      top.className = "card-top";

      const titleGroup = document.createElement("div");
      titleGroup.className = "card-title-group";
      const prov = document.createElement("span");
      prov.className = "card-provider";
      prov.textContent = `${pub.publisher_org} · ${termIn("indexing", pub.indexing_tier)}${pub.editorial_contact ? ` · ${pub.editorial_contact}` : ""}`;
      const h3 = document.createElement("h3");
      h3.className = "card-name";
      h3.textContent = lang === "ar" ? pub.name_ar : pub.name;
      titleGroup.append(prov, h3);

      const badges = document.createElement("div");
      badges.className = "badges";
      if (!m.eligible) {
        const b = document.createElement("span");
        b.className = "badge badge-blocked";
        b.textContent = t("blocked_flag");
        badges.appendChild(b);
      } else if (m.highlighted) {
        const b = document.createElement("span");
        b.className = "badge badge-top";
        b.textContent = t("top_flag");
        badges.appendChild(b);
      }
      if (pub.taibah_waiver) {
        const w = document.createElement("span");
        w.className = "badge badge-waiver";
        w.textContent = t("waiver_flag");
        badges.appendChild(w);
      }
      if (Number(pub.taibah_papers_count || 0) > 0) {
        const tb = document.createElement("span");
        tb.className = "badge badge-taibah";
        tb.textContent = t("taibah_count_badge", { c: pub.taibah_papers_count });
        badges.appendChild(tb);
      }
      const samp = document.createElement("span");
      samp.className = "badge";
      samp.textContent = t("sample_flag");
      badges.appendChild(samp);
      top.append(titleGroup, badges);

      const metaLine = document.createElement("div");
      metaLine.className = "meta-line";
      const spWeeks = document.createElement("span");
      spWeeks.textContent = t("weeks_est", { w: pub.median_weeks });
      const spApc = document.createElement("span");
      const effApc = pub.taibah_waiver && submission.has_taibah_affiliation ? 0 : pub.apc_sar;
      spApc.textContent = effApc === 0 ? t("apc_free") : t("apc_paid", { apc: effApc });
      const spWords = document.createElement("span");
      spWords.textContent = t("words_range", { min: pub.min_words ?? 0, max: pub.max_words ?? "∞" });
      metaLine.append(spWeeks, spApc, spWords);

      const notes = document.createElement("p");
      notes.className = "card-notes";
      notes.textContent = lang === "ar" ? pub.acceptance_notes_ar : pub.acceptance_notes;

      // Checklist ordered by CRITERIA
      const entriesByCrit = {};
      for (const r of m.reasons || []) {
        const c = CODE_CRITERION[r.code];
        if (c) entriesByCrit[c] = { ok: true, entry: r };
      }
      for (const g of m.gaps || []) {
        const c = CODE_CRITERION[g.code];
        if (c && (!entriesByCrit[c] || entriesByCrit[c].ok)) {
          entriesByCrit[c] = { ok: false, entry: g };
        }
      }
      const chk = document.createElement("ul");
      chk.className = "checklist";
      for (const c of CRITERIA) {
        const item = entriesByCrit[c];
        if (!item) continue;
        const cli = document.createElement("li");
        cli.className = item.ok ? "chk-ok" : "chk-bad";
        cli.textContent = `${item.ok ? "✓" : "✗"} ${formatPhrase(item.entry)}`;
        chk.appendChild(cli);
      }

      body.append(top, metaLine, notes, chk);

      if ((m.publisher_actions || []).length > 0) {
        const pbox = document.createElement("div");
        pbox.className = "pub-actions-box";
        const pt = document.createElement("p");
        pt.className = "pub-actions-title";
        pt.textContent = t("pub_actions_title");
        const pul = document.createElement("ul");
        pul.className = "pub-actions-list";
        for (const act of m.publisher_actions) {
          const ali = document.createElement("li");
          ali.textContent = formatPhrase(act);
          pul.appendChild(ali);
        }
        pbox.append(pt, pul);
        body.appendChild(pbox);
      }

      const foot = document.createElement("div");
      foot.className = "card-foot";
      const link = document.createElement("a");
      link.className = "official-link";
      link.href = pub.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = t("official_link");

      const coverBtn = document.createElement("button");
      coverBtn.type = "button";
      coverBtn.className = "btn-secondary";
      coverBtn.textContent = t("cover_btn");

      const coverBox = document.createElement("div");
      coverBox.className = "cover-box";
      coverBox.hidden = true;
      coverBox.textContent = buildCoverLetter(submission, pub);

      coverBtn.addEventListener("click", () => {
        coverBox.hidden = !coverBox.hidden;
        coverBtn.textContent = coverBox.hidden ? t("cover_btn") : t("hide_cover");
      });

      foot.append(link, coverBtn);
      body.append(foot, coverBox);
      li.append(ringWrap, body);
      ul.appendChild(li);
    }

    renderDiscovery(payload.discovery);
  }

  function renderDiscovery(discovery) {
    const disc = discovery || {
      query_used: "",
      live_journals: [],
      taibah_researchers: [],
      official_connections: metaCache?.official_connections || [],
    };
    const lj = disc.live_journals || [];
    const tr = disc.taibah_researchers || [];
    const oc = disc.official_connections || metaCache?.official_connections || [];

    $("disc-sub").textContent = t("disc_sub", { q: disc.query_used || "-" });
    $("disc-count").textContent = t("disc_badge", { j: lj.length, t: tr.length });

    const ljUl = $("live-journals-list");
    ljUl.textContent = "";
    if (lj.length === 0) {
      const li = document.createElement("li");
      li.className = "disc-item";
      li.textContent = t("disc_empty_j");
      ljUl.appendChild(li);
    } else {
      for (const j of lj) {
        const li = document.createElement("li");
        li.className = "disc-item";
        const a = document.createElement("a");
        a.className = "disc-item-title official-link";
        a.href = j.url || "https://doaj.org/";
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = `${j.journal} ↗`;
        const meta = document.createElement("span");
        meta.className = "disc-item-meta";
        const parts = [j.source, j.publisher, j.apc_display];
        if (j.weeks) parts.push(`~${j.weeks}w`);
        if (j.topic_hits) parts.push(t("disc_hits", { n: j.topic_hits }));
        if (j.taibah_published) parts.push(t("disc_taibah_here"));
        meta.textContent = parts.filter(Boolean).join(" · ");
        li.append(a, meta);
        ljUl.appendChild(li);
      }
    }

    const trUl = $("taibah-researchers-list");
    trUl.textContent = "";
    if (tr.length === 0) {
      const li = document.createElement("li");
      li.className = "disc-item";
      li.textContent = t("disc_empty_t");
      trUl.appendChild(li);
    } else {
      for (const r of tr) {
        const li = document.createElement("li");
        li.className = "disc-item";
        const who = document.createElement("span");
        who.className = "disc-item-title";
        who.textContent = `${(r.researchers || []).join(", ")} (${r.year || "-"})`;
        const paper = document.createElement("a");
        paper.className = "official-link";
        paper.href = r.url || "#";
        paper.target = "_blank";
        paper.rel = "noopener noreferrer";
        paper.textContent = `${r.title} ↗`;
        const meta = document.createElement("span");
        meta.className = "disc-item-meta";
        meta.textContent = `${r.journal}${r.publisher ? ` · ${r.publisher}` : ""}`;
        li.append(who, paper, meta);
        trUl.appendChild(li);
      }
    }

    const ocGrid = $("official-conns-grid");
    ocGrid.textContent = "";
    for (const c of oc) {
      const card = document.createElement("div");
      card.className = "conn-card";
      const strong = document.createElement("strong");
      strong.textContent = lang === "ar" ? c.role_ar : c.role;
      const p = document.createElement("span");
      p.textContent = lang === "ar" ? c.purpose_ar : c.purpose;
      const info = document.createElement("span");
      info.className = "disc-item-meta";
      info.textContent = [c.email, c.phone, lang === "ar" ? c.location_ar : c.location].filter(Boolean).join(" · ");
      const a = document.createElement("a");
      a.className = "official-link";
      a.href = c.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = `${c.url.replace("https://", "")} ↗`;
      card.append(strong, p, info, a);
      ocGrid.appendChild(card);
    }
  }

  async function handleFileUpload(file) {
    if (!file) return;
    const msg = $("upload-msg");
    msg.className = "form-msg";
    msg.textContent = t("msg_uploading");

    const fd = new FormData();
    fd.append("file", file);

    try {
      const res = await fetch("/api/manuscripts/analyze", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      lastAnalysis = data;
      const form = $("submission-form");
      form.elements.title.value = data.title || "";
      form.elements.discipline.value = data.discipline || "cs_eng";
      form.elements.research_type.value = data.research_type || "empirical";
      form.elements.language.value = data.language || "en";
      form.elements.word_count.value = data.word_count || 4000;
      form.elements.reference_count.value = data.reference_count ?? 20;
      form.elements.has_irb.checked = !!data.has_irb;
      form.elements.has_taibah_affiliation.checked = !!data.has_taibah_affiliation;
      form.elements.has_structured_abstract.checked = !!data.has_structured_abstract;
      form.elements.has_data_statement.checked = !!data.has_data_statement;
      form.elements.has_orcid.checked = !!data.has_orcid;
      form.elements.source_filename.value = data.filename || file.name;
      form.elements.extracted_summary.value = data.preview || "";
      form.elements.detected_keywords.value = (data.detected_keywords || []).join(",");

      const secCount = Object.values(data.sections_detected || {}).filter(Boolean).length;
      msg.textContent = t("msg_uploaded", { name: file.name, words: data.word_count, secs: secCount });
      renderScanBadges(data);
    } catch (err) {
      msg.className = "form-msg is-err";
      msg.textContent = t("msg_err", { detail: err.message });
    }
  }

  function bindEvents() {
    $("lang-toggle").addEventListener("click", () => {
      lang = lang === "ar" ? "en" : "ar";
      localStorage.setItem(LANG_KEY, lang);
      applyStaticI18n();
    });

    const dz = $("dropzone");
    const fi = $("manuscript-file");
    fi.addEventListener("change", () => {
      if (fi.files && fi.files[0]) handleFileUpload(fi.files[0]);
    });
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("is-drag");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("is-drag"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("is-drag");
      if (e.dataTransfer?.files?.[0]) handleFileUpload(e.dataTransfer.files[0]);
    });

    document.querySelectorAll("[data-pubfilter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        pubFilter = btn.getAttribute("data-pubfilter") || "all";
        document.querySelectorAll("[data-pubfilter]").forEach((b) => b.classList.remove("is-active"));
        btn.classList.add("is-active");
        if (lastPayload) renderResults(lastPayload);
      });
    });

    $("submission-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      const msg = $("form-msg");
      msg.className = "form-msg";
      msg.textContent = t("msg_matching");

      const payload = {
        researcher_name: form.elements.researcher_name.value.trim(),
        department: form.elements.department.value.trim(),
        title: form.elements.title.value.trim(),
        discipline: form.elements.discipline.value,
        research_type: form.elements.research_type.value,
        language: form.elements.language.value,
        target_indexing: form.elements.target_indexing.value,
        max_apc_sar: Number(form.elements.max_apc_sar.value || 0),
        urgency: form.elements.urgency.value,
        word_count: Number(form.elements.word_count.value || 4500),
        reference_count: Number(form.elements.reference_count.value || 0),
        has_taibah_affiliation: form.elements.has_taibah_affiliation.checked,
        has_structured_abstract: form.elements.has_structured_abstract.checked,
        has_irb: form.elements.has_irb.checked,
        has_data_statement: form.elements.has_data_statement.checked,
        has_orcid: form.elements.has_orcid.checked,
        source_filename: form.elements.source_filename.value,
        extracted_summary: form.elements.extracted_summary.value,
        detected_keywords: form.elements.detected_keywords.value,
        include_live_discovery: true,
      };

      try {
        const res = await fetch("/api/submissions", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
        lastPayload = data;
        msg.textContent = t("msg_done", {
          n: data.matches.length,
          r: (data.recommendations || []).length,
        });
        renderResults(data);
      } catch (err) {
        msg.className = "form-msg is-err";
        msg.textContent = t("msg_err", { detail: err.message });
      }
    });
  }

  async function init() {
    bindEvents();
    try {
      const res = await fetch("/api/meta");
      metaCache = await res.json();
    } catch {
      metaCache = {
        weights: { discipline: 0.25, research_type: 0.15, language: 0.15, indexing: 0.15, apc_budget: 0.15, speed: 0.1, readiness: 0.05 },
        score_capped_at: 1.0,
        highlight_at: 0.55,
        vocabularies: {
          disciplines: ["medical", "science", "cs_eng", "education", "humanities", "law", "business"],
          research_types: ["empirical", "clinical", "review", "engineering", "theoretical"],
          languages: ["ar", "en", "bilingual"],
          indexing_tiers: ["wos_q1", "scopus_q1", "scopus_q2", "arcif", "peer_reviewed"],
          urgency: ["fast", "standard", "flexible"],
        },
      };
    }
    applyStaticI18n();
  }

  init();
})();
