import { unzipSync, strFromU8 } from "fflate";
import { extractText, getDocumentProxy } from "unpdf";
import catalog from "../data/catalog.json";

export interface Env {
  DB: D1Database;
  ASSETS: Fetcher;
  OPENALEX_API_KEY?: string;
}

const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;
const DISCIPLINES = ["medical", "science", "cs_eng", "education", "humanities", "law", "business"] as const;
const RESEARCH_TYPES = ["empirical", "clinical", "review", "engineering", "theoretical"] as const;
const LANGUAGES = ["ar", "en", "bilingual"] as const;
const INDEXINGS = ["wos_q1", "scopus_q1", "scopus_q2", "arcif", "peer_reviewed"] as const;
const URGENCY_LEVELS = ["fast", "standard", "flexible"] as const;

const WEIGHTS = {
  discipline: 0.25,
  research_type: 0.15,
  language: 0.15,
  indexing: 0.15,
  apc_budget: 0.15,
  speed: 0.1,
  readiness: 0.05,
};
const SCORE_CAP = 1.0;
const HIGHLIGHT_AT = 0.55;
const STOPWORDS = new Set<string>(catalog.stopwords);

type AnyDict = Record<string, any>;

function jsonRes(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    },
  });
}

function errRes(detail: string, status = 400): Response {
  return jsonRes({ detail }, status);
}

function utcNow(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

function splitTags(raw: string): string[] {
  return (raw || "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
}

function indexingRank(tier: string): number {
  return ({ peer_reviewed: 1, arcif: 2, scopus_q2: 3, scopus_q1: 4, wos_q1: 5 } as Record<string, number>)[tier] || 1;
}

function urgencyLimitWeeks(urgency: string): number {
  return ({ fast: 6, standard: 10, flexible: 52 } as Record<string, number>)[urgency] || 10;
}

function disciplineQueryHint(discipline: string): string {
  return (
    (
      {
        medical: "medical clinical health",
        science: "chemistry physics biology science",
        cs_eng: "computer science engineering artificial intelligence",
        education: "education learning pedagogy",
        humanities: "humanities linguistics literature",
        law: "law legal sharia governance",
        business: "business finance management economics",
      } as Record<string, string>
    )[discipline] || "science"
  );
}

async function ensureSeeded(db: D1Database, force = false): Promise<number> {
  const row = await db.prepare("SELECT COUNT(*) as cnt FROM publishers").first<{ cnt: number }>();
  const count = Number(row?.cnt || 0);
  if (count >= catalog.publishers.length && !force) return 0;

  if (force || count > 0) {
    await db.prepare("DELETE FROM publishers").run();
  }
  const now = utcNow();
  const stmt = db.prepare(
    `INSERT INTO publishers (
      name, name_ar, publisher_org, disciplines, accepted_types,
      accepted_languages, indexing_tier, apc_sar, taibah_waiver,
      taibah_papers_count, median_weeks, min_words, max_words,
      requires_irb, requires_structured_abstract, requires_data_statement,
      acceptance_notes, acceptance_notes_ar, editorial_contact, url, verified, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)`
  );

  const batch = catalog.publishers.map((p: AnyDict) =>
    stmt.bind(
      p.name,
      p.name_ar,
      p.publisher_org,
      p.disciplines,
      p.accepted_types,
      p.accepted_languages,
      p.indexing_tier,
      p.apc_sar,
      p.taibah_waiver,
      p.taibah_papers_count || 0,
      p.median_weeks,
      p.min_words ?? null,
      p.max_words ?? null,
      p.requires_irb,
      p.requires_structured_abstract,
      p.requires_data_statement,
      p.acceptance_notes,
      p.acceptance_notes_ar,
      p.editorial_contact || "",
      p.url,
      now
    )
  );
  await db.batch(batch);
  return catalog.publishers.length;
}

function decodeXmlEntities(s: string): string {
  return s
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'");
}

async function extractTextFromUpload(filename: string, bytes: Uint8Array): Promise<string> {
  const ext = (filename.match(/\.[^.]+$/)?.[0] || "").toLowerCase();

  if (ext === ".pdf") {
    try {
      const pdf = await getDocumentProxy(bytes);
      const { text } = await extractText(pdf, { mergePages: true });
      const cleaned = (text || "").trim();
      if (!cleaned) throw new Error("PDF contains no extractable text (scanned image PDF).");
      return cleaned;
    } catch (e: any) {
      throw new Error(`Could not parse PDF: ${e?.message || String(e)}`);
    }
  }

  if (ext === ".docx") {
    try {
      const entries = unzipSync(bytes);
      const docBytes = entries["word/document.xml"];
      if (!docBytes) throw new Error("Missing word/document.xml");
      const xml = strFromU8(docBytes);
      const paragraphs: string[] = [];
      const pRegex = /<w:p\b[^>]*>([\s\S]*?)<\/w:p>/g;
      const tRegex = /<w:t\b[^>]*>([\s\S]*?)<\/w:t>/g;
      let pm: RegExpExecArray | null;
      while ((pm = pRegex.exec(xml)) !== null) {
        const chunk = pm[1];
        const parts: string[] = [];
        let tm: RegExpExecArray | null;
        tRegex.lastIndex = 0;
        while ((tm = tRegex.exec(chunk)) !== null) {
          parts.push(decodeXmlEntities(tm[1]));
        }
        if (parts.length) paragraphs.push(parts.join(""));
      }
      const text = paragraphs.join("\n").trim();
      if (!text) throw new Error("DOCX file has no readable text.");
      return text;
    } catch (e: any) {
      throw new Error(`Could not parse DOCX: ${e?.message || String(e)}`);
    }
  }

  if (ext === ".txt" || ext === ".md") {
    const text = new TextDecoder("utf-8", { fatal: false, ignoreBOM: false }).decode(bytes).trim();
    if (!text) throw new Error("Uploaded text file is empty.");
    return text;
  }

  throw new Error("Unsupported file format. Please upload .pdf, .docx, .txt, or .md.");
}

function extractTopicKeywords(title: string, text = "", limit = 5): string[] {
  const src = `${title} ${text.slice(0, 1200)}`.toLowerCase();
  const tokens = src.match(/[a-z]{4,}|[\u0621-\u064A]{3,}/g) || [];
  const counts = new Map<string, number>();
  for (const tok of tokens) {
    if (STOPWORDS.has(tok)) continue;
    counts.set(tok, (counts.get(tok) || 0) + 1);
  }
  return Array.from(counts.entries())
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit)
    .map(([k]) => k);
}

function countOccurrences(haystack: string, needle: string): number {
  if (!needle) return 0;
  let n = 0;
  let pos = 0;
  while ((pos = haystack.indexOf(needle, pos)) !== -1) {
    n += 1;
    pos += needle.length;
  }
  return n;
}

function analyzeManuscriptText(text: string, filename = ""): AnyDict {
  const clean = text.replace(/\s+/g, " ").trim();
  const words = clean.match(/[\w\u0600-\u06FF-]+/g) || [];
  const wordCount = words.length;

  const arabicChars = (clean.match(/[\u0600-\u06FF]/g) || []).length;
  const latinChars = (clean.match(/[A-Za-z]/g) || []).length;
  let language = "en";
  if (arabicChars > 80 && latinChars > 120) {
    language = arabicChars >= latinChars * 0.25 ? "bilingual" : "en";
  } else if (arabicChars > latinChars) {
    language = "ar";
  }

  const lines = text
    .split(/\r?\n/)
    .map((l) => l.replace(/^#+\s*/, "").trim())
    .filter(Boolean);
  let title = filename ? filename.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ") : "Untitled Research";
  for (const ln of lines.slice(0, 12)) {
    if (ln.length >= 12 && ln.length <= 220 && !/^(abstract|keywords|ملخص|الكلمات)/i.test(ln)) {
      title = ln.slice(0, 180);
      break;
    }
  }

  const lower = text.toLowerCase();
  let bestDisc = language === "en" ? "cs_eng" : "education";
  let bestDiscScore = 0;
  for (const [disc, kws] of Object.entries(catalog.discipline_keywords as Record<string, string[]>)) {
    const s = kws.reduce((acc, kw) => acc + countOccurrences(lower, kw.toLowerCase()), 0);
    if (s > bestDiscScore) {
      bestDiscScore = s;
      bestDisc = disc;
    }
  }

  let bestMeth = "empirical";
  let bestMethScore = 0;
  for (const [meth, kws] of Object.entries(catalog.methodology_keywords as Record<string, string[]>)) {
    const s = kws.reduce((acc, kw) => acc + countOccurrences(lower, kw.toLowerCase()), 0);
    if (s > bestMethScore) {
      bestMethScore = s;
      bestMeth = meth;
    }
  }

  const hasAbstract = /\b(abstract|summary)\b|ملخص|المستخلص/.test(lower);
  const hasKeywords = /\bkeywords?\b|الكلمات المفتاحية|كلمات مفتاحية/.test(lower);
  const hasMethods = /\b(methodology|methods|materials and methods)\b|المنهجية|منهج البحث|إجراءات الدراسة/.test(lower);
  const hasResults = /\b(results|findings|discussion)\b|النتائج|المناقشة/.test(lower);
  const hasIrb = /\b(irb|ethics committee|ethical approval|informed consent|helsinki)\b|لجنة الأخلاقيات|الموافقة الأخلاقية|أخلاقيات البحث/.test(lower);
  const hasTaibah = /taibah university|جامعة طيبة|al-madinah|المدينة المنورة/.test(lower);
  const hasDataStmt = /data availability|github\.com|zenodo|available upon request|إتاحة البيانات/.test(lower);
  const hasOrcid = /orcid\.org|\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b/.test(text);

  const refMatches = text.match(/(?:^|\n)\s*(?:\[\d+\]|\d+\.\s+[A-Z\u0600-\u06FF])/g) || [];
  const doiMatches = text.match(/10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+/g) || [];
  let refCount = Math.max(refMatches.length, doiMatches.length);
  if (refCount === 0 && /\b(references|bibliography)\b|المراجع/.test(lower)) refCount = 12;

  return {
    title,
    language,
    discipline: bestDisc,
    research_type: bestMeth,
    word_count: wordCount,
    has_irb: hasIrb,
    has_taibah_affiliation: hasTaibah,
    has_structured_abstract: hasAbstract && hasKeywords && hasMethods && hasResults,
    has_data_statement: hasDataStmt,
    has_orcid: hasOrcid,
    reference_count: refCount,
    detected_keywords: extractTopicKeywords(title, text),
    sections_detected: {
      abstract: hasAbstract,
      keywords: hasKeywords,
      methodology: hasMethods,
      results: hasResults,
    },
    preview: clean.slice(0, 320),
  };
}

function scorePublisher(sub: AnyDict, pub: AnyDict) {
  let score = 0;
  const reasons: AnyDict[] = [];
  const gaps: AnyDict[] = [];
  const blocking: string[] = [];
  const actions: AnyDict[] = [];

  const disciplines = splitTags(pub.disciplines);
  const types = splitTags(pub.accepted_types);
  const langs = splitTags(pub.accepted_languages);

  if (disciplines.includes("all") || disciplines.includes(sub.discipline)) {
    score += WEIGHTS.discipline;
    reasons.push({ code: "discipline_match", params: { discipline: sub.discipline } });
  } else {
    gaps.push({ code: "discipline_mismatch", params: { discipline: sub.discipline, accepted: disciplines } });
    blocking.push("discipline_mismatch");
  }

  if (types.includes("all") || types.includes(sub.research_type)) {
    score += WEIGHTS.research_type;
    reasons.push({ code: "type_match", params: { type: sub.research_type } });
  } else {
    gaps.push({ code: "type_mismatch", params: { type: sub.research_type, accepted: types } });
  }

  const langOk =
    langs.includes("all") ||
    langs.includes(sub.language) ||
    (sub.language === "bilingual" && (langs.includes("ar") || langs.includes("en")));
  if (langOk) {
    score += WEIGHTS.language;
    reasons.push({ code: "language_match", params: { language: sub.language } });
  } else {
    gaps.push({ code: "language_unsupported", params: { language: sub.language, accepted: langs } });
    blocking.push("language_unsupported");
    actions.push({ code: "act_translate", severity: "blocker", params: { accepted: langs } });
  }

  if (indexingRank(pub.indexing_tier) >= indexingRank(sub.target_indexing)) {
    score += WEIGHTS.indexing;
    reasons.push({ code: "indexing_match", params: { tier: pub.indexing_tier } });
  } else {
    gaps.push({ code: "indexing_below_target", params: { have: pub.indexing_tier, target: sub.target_indexing } });
  }

  const effectiveApc = pub.taibah_waiver && sub.has_taibah_affiliation ? 0 : Number(pub.apc_sar);
  if (effectiveApc <= Number(sub.max_apc_sar)) {
    score += WEIGHTS.apc_budget;
    reasons.push({
      code: pub.taibah_waiver && Number(pub.apc_sar) > 0 ? "apc_waived_taibah" : "apc_within_budget",
      params: { apc: effectiveApc, budget: Number(sub.max_apc_sar) },
    });
  } else {
    gaps.push({ code: "apc_over_budget", params: { apc: effectiveApc, budget: Number(sub.max_apc_sar) } });
    blocking.push("apc_over_budget");
    actions.push({ code: "act_dsr_grant", severity: "high", params: { apc: effectiveApc } });
  }

  const maxWeeks = urgencyLimitWeeks(sub.urgency);
  if (Number(pub.median_weeks) <= maxWeeks) {
    score += WEIGHTS.speed;
    reasons.push({ code: "speed_match", params: { weeks: Number(pub.median_weeks) } });
  } else {
    gaps.push({ code: "speed_slower", params: { weeks: Number(pub.median_weeks), target: maxWeeks } });
  }

  const wc = Number(sub.word_count);
  const wcOk = (pub.min_words == null || wc >= Number(pub.min_words)) && (pub.max_words == null || wc <= Number(pub.max_words));
  const irbOk = !pub.requires_irb || Boolean(sub.has_irb);

  if (wcOk && irbOk) {
    score += WEIGHTS.readiness;
    reasons.push({ code: "readiness_ok", params: { words: wc } });
  } else {
    if (!wcOk) {
      gaps.push({ code: "word_count_out", params: { words: wc, min: pub.min_words, max: pub.max_words } });
      actions.push({ code: "act_word_count", severity: "high", params: { words: wc, min: pub.min_words, max: pub.max_words } });
    }
    if (!irbOk) {
      gaps.push({ code: "needs_irb_approval", params: {} });
      blocking.push("needs_irb_approval");
      actions.push({ code: "act_irb", severity: "blocker", params: {} });
    }
  }

  if (pub.requires_structured_abstract && !sub.has_structured_abstract) {
    actions.push({ code: "act_structured_abstract", severity: "high", params: {} });
  }
  if (pub.requires_data_statement && !sub.has_data_statement) {
    actions.push({ code: "act_data_statement", severity: "quick_win", params: {} });
  }
  if (!sub.has_taibah_affiliation) {
    actions.push({ code: "act_taibah_affil", severity: "blocker", params: {} });
  }

  const eligible = blocking.length === 0;
  return {
    score: Math.round(Math.min(score, SCORE_CAP) * 10000) / 10000,
    eligible,
    blocking_gaps: blocking,
    reasons,
    gaps,
    publisher_actions: actions,
  };
}

function recommendGlobalChanges(sub: AnyDict, rankedMatches: AnyDict[]): AnyDict[] {
  const recs: AnyDict[] = [];
  if (!sub.has_taibah_affiliation) {
    recs.push({ code: "rec_taibah_affiliation", severity: "blocker", impact: "unlocks_waivers", params: {} });
  }
  if (!sub.has_structured_abstract) {
    recs.push({ code: "rec_structured_abstract", severity: "blocker", impact: "prevents_desk_reject", params: {} });
  }
  if (!sub.has_irb && ["medical", "education", "business"].includes(sub.discipline)) {
    recs.push({
      code: "rec_irb_statement",
      severity: sub.discipline === "medical" ? "high" : "quick_win",
      impact: "compliance",
      params: {},
    });
  }
  const wc = Number(sub.word_count);
  if (wc < 2500) {
    recs.push({ code: "rec_expand_manuscript", severity: "high", impact: "depth", params: { words: wc } });
  } else if (wc > 8500) {
    recs.push({ code: "rec_trim_manuscript", severity: "high", impact: "speed", params: { words: wc } });
  }
  if (Number(sub.reference_count || 0) < 20) {
    recs.push({
      code: "rec_strengthen_refs",
      severity: "high",
      impact: "reviewer_confidence",
      params: { count: Number(sub.reference_count || 0) },
    });
  }
  if (!sub.has_data_statement) {
    recs.push({ code: "rec_data_availability", severity: "quick_win", impact: "speed", params: {} });
  }
  if (!sub.has_orcid) {
    recs.push({ code: "rec_add_orcid", severity: "quick_win", impact: "speed", params: {} });
  }
  const eligibleTop = rankedMatches.filter((m) => m.eligible);
  if (!eligibleTop.length) {
    recs.push({ code: "rec_no_eligible_matches", severity: "blocker", impact: "fit", params: {} });
  } else if (eligibleTop[0].publisher?.taibah_waiver) {
    recs.push({
      code: "rec_taibah_fast_path",
      severity: "quick_win",
      impact: "apc_saved",
      params: { journal: eligibleTop[0].publisher.name },
    });
  }
  return recs;
}

const TAIBAH_OPENALEX_ID = "I23075662"; // https://openalex.org/I23075662 (ROR 01xv1nn60)

async function fetchJsonTimeout(url: string, ms = 5500): Promise<AnyDict> {
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), ms);
  try {
    const res = await fetch(url, {
      signal: ac.signal,
      headers: { "User-Agent": "TaibahPublish/1.2 (mailto:dsr@taibahu.edu.sa)" },
      // Edge-cache identical lookups for 12h so repeat topics do not spend upstream quota.
      cf: { cacheTtl: 43200, cacheEverything: true },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return (await res.json()) as AnyDict;
  } finally {
    clearTimeout(timer);
  }
}

const tailId = (id: unknown): string => String(id || "").split("/").pop() || "";
const venueKey = (name: string): string => name.toLowerCase().replace(/[^a-z0-9ء-ي]+/g, "");

async function discoverLiveVenuesAndConnections(
  title: string,
  discipline: string,
  keywordsCsv = "",
  openAlexKey = ""
): Promise<AnyDict> {
  const kws = keywordsCsv
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  // Upstream indexes are English-first: Arabic-only terms return nothing, so fall back to the discipline hint.
  const ascii = (list: string[]) => list.filter((t) => /^[\x20-\x7e]+$/.test(t));
  const kwTerms = ascii(kws).slice(0, 4);
  const terms = kwTerms.length ? kwTerms : ascii(extractTopicKeywords(title, "", 4));
  const discHintText = disciplineQueryHint(discipline);
  const topicQuery = terms.length ? terms.join(" ") : discHintText;
  const encodedTopic = encodeURIComponent(topicQuery);
  const discHint = encodeURIComponent(discHintText);
  // DOAJ treats spaces as AND across journal metadata, which matched 0 journals on every test topic; OR restores recall.
  const doajOr = (q: string) => encodeURIComponent(q.split(/\s+/).filter(Boolean).join(" OR "));
  const oaKey = openAlexKey ? `&api_key=${encodeURIComponent(openAlexKey)}` : "";
  const since = `${new Date().getUTCFullYear() - 5}-01-01`;

  const openAlexJournals: AnyDict[] = [];
  const doajJournals: AnyDict[] = [];
  const crossrefJournals: AnyDict[] = [];
  const taibahResearchers: AnyDict[] = [];
  const taibahVenueIds = new Set<string>();
  const liveErrors: string[] = [];

  // OpenAlex: rank journals by how many recent articles on this topic they published.
  const pOpenAlex = (async () => {
    const grp = await fetchJsonTimeout(
      `https://api.openalex.org/works?search=${encodedTopic}&filter=from_publication_date:${since},type:article&group_by=primary_location.source.id${oaKey}`,
      6500
    );
    const hits = new Map<string, number>();
    for (const g of grp?.group_by || []) {
      const id = tailId(g.key);
      if (!id || id === "unknown") continue;
      hits.set(id, Number(g.count) || 0);
      if (hits.size >= 20) break;
    }
    if (!hits.size) return;
    const src = await fetchJsonTimeout(
      `https://api.openalex.org/sources?filter=openalex:${[...hits.keys()].join("|")},type:journal&per_page=25&select=id,display_name,host_organization_name,country_code,is_oa,is_in_doaj,apc_usd,summary_stats,homepage_url,issn_l${oaKey}`,
      6000
    );
    for (const s of src?.results || []) {
      const id = tailId(s.id);
      const apc = s.apc_usd;
      openAlexJournals.push({
        source: "OpenAlex",
        openalex_id: id,
        journal: s.display_name || "",
        publisher: s.host_organization_name || "",
        country: s.country_code || "",
        has_apc: apc == null ? null : apc > 0,
        apc_display: apc > 0 ? `${apc} USD` : s.is_oa && apc === 0 ? "0 (Free OA)" : s.is_oa ? "Check portal" : "Subscription",
        weeks: null,
        languages: [],
        is_oa: Boolean(s.is_oa),
        in_doaj: Boolean(s.is_in_doaj),
        h_index: s.summary_stats?.h_index ?? null,
        topic_hits: hits.get(id) || 0,
        url: s.homepage_url || (s.issn_l ? `https://portal.issn.org/resource/ISSN/${s.issn_l}` : `https://openalex.org/${id}`),
      });
    }
    openAlexJournals.sort((a, b) => b.topic_hits - a.topic_hits);
  })().catch((e) => liveErrors.push(`OpenAlex: ${e?.message || "err"}`));

  const pDoaj = (async () => {
    let data = await fetchJsonTimeout(`https://doaj.org/api/search/journals/${doajOr(topicQuery)}?pageSize=8`);
    if (!data?.results?.length) {
      data = await fetchJsonTimeout(`https://doaj.org/api/search/journals/${doajOr(discHintText)}?pageSize=8`);
    }
    for (const item of data?.results || []) {
      const b = item.bibjson || {};
      const apc = b.apc || {};
      const apcMax = apc.max?.[0] || {};
      const links = b.ref || {};
      doajJournals.push({
        source: "DOAJ",
        journal: b.title || "",
        publisher: b.publisher?.name || "Independent / University Press",
        country: b.publisher?.country || "",
        has_apc: Boolean(apc.has_apc),
        apc_display: apc.has_apc ? `${apcMax.price || ""} ${apcMax.currency || ""}`.trim() : "0 (Free OA)",
        weeks: b.publication_time_weeks ?? null,
        languages: b.language || [],
        in_doaj: true,
        url: links.journal || links.aims_scope || "https://doaj.org/",
      });
    }
  })().catch((e) => liveErrors.push(`DOAJ: ${e?.message || "err"}`));

  const pCr = (async () => {
    const data = await fetchJsonTimeout(
      `https://api.crossref.org/works?query=${encodedTopic}&rows=12&filter=type:journal-article&select=DOI,container-title,publisher,ISSN`
    );
    const seen = new Set<string>();
    for (const item of data?.message?.items || []) {
      const j = item["container-title"]?.[0] || "";
      if (!j || seen.has(j.toLowerCase())) continue;
      seen.add(j.toLowerCase());
      const doi = item.DOI || "";
      crossrefJournals.push({
        source: "Crossref",
        journal: j,
        publisher: item.publisher || "",
        country: "",
        has_apc: null,
        apc_display: item.ISSN?.[0] || "Check portal",
        weeks: null,
        languages: [],
        url: doi ? `https://doi.org/${doi}` : "https://search.crossref.org/",
      });
      if (seen.size >= 6) break;
    }
  })().catch((e) => liveErrors.push(`Crossref: ${e?.message || "err"}`));

  // Taibah colleagues: OpenAlex institution-ID filter (Crossref affiliation strings confirmed ~1 in 15).
  const taibahFromOpenAlex = async (q: string) => {
    const data = await fetchJsonTimeout(
      `https://api.openalex.org/works?search=${q}&filter=authorships.institutions.id:${TAIBAH_OPENALEX_ID}&per_page=10&select=doi,title,publication_year,primary_location,authorships${oaKey}`,
      6500
    );
    for (const w of data?.results || []) {
      const names = (w.authorships || [])
        .filter((a: AnyDict) => (a.institutions || []).some((i: AnyDict) => tailId(i.id) === TAIBAH_OPENALEX_ID))
        .map((a: AnyDict) => a.author?.display_name || a.raw_author_name || "")
        .filter(Boolean);
      if (!names.length) continue;
      const srcObj = w.primary_location?.source || {};
      if (srcObj.id) taibahVenueIds.add(tailId(srcObj.id));
      const doi = String(w.doi || "").replace(/^https?:\/\/doi\.org\//i, "");
      taibahResearchers.push({
        researchers: names.slice(0, 4),
        title: String(w.title || "").slice(0, 160),
        journal: srcObj.display_name || "",
        publisher: srcObj.host_organization_name || "",
        year: w.publication_year || "",
        doi,
        url: doi ? `https://doi.org/${doi}` : "",
      });
      if (taibahResearchers.length >= 8) break;
    }
  };

  const taibahFromCrossref = async (q: string) => {
    const data = await fetchJsonTimeout(
      `https://api.crossref.org/works?query.affiliation=Taibah+University&query.bibliographic=${q}&rows=15&select=DOI,title,container-title,publisher,author,published`,
      6000
    );
    for (const item of data?.message?.items || []) {
      const taibahAuthors: string[] = [];
      for (const a of item.author || []) {
        const full = `${a.given || ""} ${a.family || ""}`.trim();
        if (!full) continue;
        const affs = (a.affiliation || []).map((af: AnyDict) => af.name || "").join(" ").toLowerCase();
        if (affs.includes("taibah") || affs.includes("madinah")) taibahAuthors.push(full);
      }
      if (!taibahAuthors.length) continue;
      taibahResearchers.push({
        researchers: taibahAuthors.slice(0, 4),
        title: (item.title?.[0] || "").slice(0, 160),
        journal: item["container-title"]?.[0] || "",
        publisher: item.publisher || "",
        year: item.published?.["date-parts"]?.[0]?.[0] || "",
        doi: item.DOI || "",
        url: item.DOI ? `https://doi.org/${item.DOI}` : "",
      });
      if (taibahResearchers.length >= 6) break;
    }
  };

  const pTaibah = (async () => {
    try {
      await taibahFromOpenAlex(encodedTopic);
      if (!taibahResearchers.length) await taibahFromOpenAlex(discHint);
    } catch (e: any) {
      liveErrors.push(`Taibah-OpenAlex: ${e?.message || "err"}`);
    }
    if (taibahResearchers.length) return;
    await taibahFromCrossref(encodedTopic);
    if (!taibahResearchers.length) await taibahFromCrossref(discHint);
  })().catch((e) => liveErrors.push(`Taibah-Crossref: ${e?.message || "err"}`));

  await Promise.all([pOpenAlex, pDoaj, pCr, pTaibah]);

  // Topic-ranked OpenAlex venues first (capped so DOAJ's APC/review-time data keeps slots), then DOAJ, then Crossref.
  const deduped: AnyDict[] = [];
  const seenJ = new Set<string>();
  for (const j of [...openAlexJournals.slice(0, 12), ...doajJournals, ...crossrefJournals]) {
    const key = venueKey(j.journal || "");
    if (!key || seenJ.has(key)) continue;
    seenJ.add(key);
    if (j.openalex_id && taibahVenueIds.has(j.openalex_id)) j.taibah_published = true;
    deduped.push(j);
  }

  return {
    query_used: topicQuery,
    live_journals: deduped.slice(0, 18),
    taibah_researchers: taibahResearchers,
    official_connections: catalog.connections,
    live_errors: liveErrors,
  };
}

async function rankMatches(db: D1Database, sub: AnyDict): Promise<AnyDict[]> {
  const { results: pubs } = await db.prepare("SELECT * FROM publishers").all<AnyDict>();
  await db.prepare("DELETE FROM matches WHERE submission_id = ?").bind(sub.id).run();

  const computed = (pubs || []).map((pub) => ({
    pub,
    ...scorePublisher(sub, pub),
  }));

  computed.sort((a, b) => {
    if (a.eligible !== b.eligible) return a.eligible ? -1 : 1;
    if (a.score !== b.score) return b.score - a.score;
    const tcDiff = Number(b.pub.taibah_papers_count || 0) - Number(a.pub.taibah_papers_count || 0);
    if (tcDiff !== 0) return tcDiff;
    return Number(a.pub.median_weeks) - Number(b.pub.median_weeks);
  });

  const now = utcNow();
  const stmt = db.prepare(
    `INSERT INTO matches (
      submission_id, publisher_id, score, eligible,
      blocking_gaps, reasons, gaps, publisher_actions, created_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const batch = computed.map((c) =>
    stmt.bind(
      sub.id,
      c.pub.id,
      c.score,
      c.eligible ? 1 : 0,
      JSON.stringify(c.blocking_gaps),
      JSON.stringify(c.reasons),
      JSON.stringify(c.gaps),
      JSON.stringify(c.publisher_actions),
      now
    )
  );
  if (batch.length) await db.batch(batch);

  return computed.map((c) => ({
    publisher: c.pub,
    score: c.score,
    eligible: c.eligible,
    highlighted: c.eligible && c.score >= HIGHLIGHT_AT,
    blocking_gaps: c.blocking_gaps,
    reasons: c.reasons,
    gaps: c.gaps,
    publisher_actions: c.publisher_actions,
  }));
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: {
          "Access-Control-Allow-Origin": "*",
          "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type",
        },
      });
    }

    const url = new URL(request.url);
    const path = url.pathname;

    if (path === "/health" && request.method === "GET") {
      return jsonRes({ status: "ok" });
    }

    if (path === "/api/meta" && request.method === "GET") {
      return jsonRes({
        brand: "Taibah Publish",
        university: "Taibah University",
        catalog_count: catalog.publishers.length,
        catalog_verified: false,
        catalog_disclaimer:
          "Publisher terms span global peer-reviewed publishers accepted by Taibah University (WoS, Scopus, Arcif) plus live OpenAlex/DOAJ/Crossref discovery. Always confirm Author Guidelines and DSR lists.",
        weights: WEIGHTS,
        score_capped_at: SCORE_CAP,
        highlight_at: HIGHLIGHT_AT,
        hard_gates: ["discipline_mismatch", "language_unsupported", "apc_over_budget", "needs_irb_approval"],
        official_connections: catalog.connections,
        vocabularies: {
          disciplines: DISCIPLINES,
          research_types: RESEARCH_TYPES,
          languages: LANGUAGES,
          indexing_tiers: INDEXINGS,
          urgency: URGENCY_LEVELS,
        },
      });
    }

    if (path.startsWith("/api/")) {
      await ensureSeeded(env.DB, false);
    }

    if (path === "/api/publishers" && request.method === "GET") {
      const { results } = await env.DB.prepare(
        "SELECT * FROM publishers ORDER BY taibah_waiver DESC, taibah_papers_count DESC, median_weeks ASC"
      ).all();
      return jsonRes(results || []);
    }

    if (path === "/api/publishers/seed" && request.method === "POST") {
      const force = url.searchParams.get("force") === "true";
      const inserted = await ensureSeeded(env.DB, force);
      const row = await env.DB.prepare("SELECT COUNT(*) as cnt FROM publishers").first<{ cnt: number }>();
      return jsonRes({ inserted, total: Number(row?.cnt || 0) });
    }

    const pubMatch = path.match(/^\/api\/publishers\/(\d+)$/);
    if (pubMatch && request.method === "GET") {
      const row = await env.DB.prepare("SELECT * FROM publishers WHERE id = ?").bind(Number(pubMatch[1])).first();
      if (!row) return errRes("Publisher not found", 404);
      return jsonRes(row);
    }

    if (path === "/api/manuscripts/analyze" && request.method === "POST") {
      try {
        const fd = await request.formData();
        const file = fd.get("file");
        if (!file || typeof file === "string") return errRes("Missing file upload", 400);
        const buf = await file.arrayBuffer();
        if (buf.byteLength === 0) return errRes("Uploaded file is empty", 400);
        if (buf.byteLength > MAX_UPLOAD_BYTES) return errRes("File exceeds 15 MB limit", 400);
        const filename = file.name || "manuscript.txt";
        const text = await extractTextFromUpload(filename, new Uint8Array(buf));
        const analysis = analyzeManuscriptText(text, filename);
        analysis.filename = filename;
        return jsonRes(analysis);
      } catch (e: any) {
        return errRes(e?.message || "Upload failed", 400);
      }
    }

    if (path === "/api/discover" && request.method === "POST") {
      const body = (await request.json().catch(() => ({}))) as AnyDict;
      const title = String(body.title || "").trim();
      const discipline = String(body.discipline || "cs_eng");
      if (!title) return errRes("title cannot be blank", 400);
      if (!DISCIPLINES.includes(discipline as any)) return errRes("Invalid discipline", 400);
      const disc = await discoverLiveVenuesAndConnections(title, discipline, String(body.detected_keywords || ""), env.OPENALEX_API_KEY);
      return jsonRes(disc);
    }

    if (path === "/api/submissions" && request.method === "GET") {
      const { results } = await env.DB.prepare("SELECT * FROM submissions ORDER BY id DESC").all();
      return jsonRes(results || []);
    }

    if (path === "/api/submissions" && request.method === "POST") {
      const b = (await request.json().catch(() => ({}))) as AnyDict;
      const researcher_name = String(b.researcher_name || "").trim();
      const title = String(b.title || "").trim();
      const discipline = String(b.discipline || "");
      const research_type = String(b.research_type || "");
      const language = String(b.language || "");
      const target_indexing = String(b.target_indexing || "");
      const urgency = String(b.urgency || "standard");
      const max_apc_sar = Number(b.max_apc_sar ?? 0);
      const word_count = Number(b.word_count ?? 4500);
      const reference_count = Number(b.reference_count ?? 25);

      if (!researcher_name) return errRes("researcher_name cannot be blank", 400);
      if (!title) return errRes("title cannot be blank", 400);
      if (!DISCIPLINES.includes(discipline as any)) return errRes(`Invalid discipline: ${discipline}`, 400);
      if (!RESEARCH_TYPES.includes(research_type as any)) return errRes(`Invalid research_type: ${research_type}`, 400);
      if (!LANGUAGES.includes(language as any)) return errRes(`Invalid language: ${language}`, 400);
      if (!INDEXINGS.includes(target_indexing as any)) return errRes(`Invalid target_indexing: ${target_indexing}`, 400);
      if (!URGENCY_LEVELS.includes(urgency as any)) return errRes(`Invalid urgency: ${urgency}`, 400);
      if (Number.isNaN(max_apc_sar) || max_apc_sar < 0) return errRes("Invalid max_apc_sar", 400);
      if (Number.isNaN(word_count) || word_count < 1) return errRes("Invalid word_count", 400);

      const now = utcNow();
      const info = await env.DB.prepare(
        `INSERT INTO submissions (
          researcher_name, department, title, discipline, research_type,
          language, target_indexing, max_apc_sar, urgency, word_count,
          has_irb, has_taibah_affiliation, has_structured_abstract,
          has_data_statement, has_orcid, reference_count,
          source_filename, extracted_summary, detected_keywords, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
        .bind(
          researcher_name,
          String(b.department || "").trim().slice(0, 160),
          title.slice(0, 240),
          discipline,
          research_type,
          language,
          target_indexing,
          Math.round(max_apc_sar),
          urgency,
          Math.round(word_count),
          b.has_irb ? 1 : 0,
          b.has_taibah_affiliation === false ? 0 : 1,
          b.has_structured_abstract === false ? 0 : 1,
          b.has_data_statement ? 1 : 0,
          b.has_orcid ? 1 : 0,
          Math.max(0, Math.round(reference_count)),
          String(b.source_filename || "").slice(0, 180),
          String(b.extracted_summary || "").slice(0, 400),
          String(b.detected_keywords || "").slice(0, 240),
          now
        )
        .run();

      const subId = Number(info.meta.last_row_id);
      const sub = await env.DB.prepare("SELECT * FROM submissions WHERE id = ?").bind(subId).first<AnyDict>();
      const matches = await rankMatches(env.DB, sub!);
      const recommendations = recommendGlobalChanges(sub!, matches);
      const discovery =
        b.include_live_discovery !== false
          ? await discoverLiveVenuesAndConnections(title, discipline, String(b.detected_keywords || ""), env.OPENALEX_API_KEY)
          : { query_used: "", live_journals: [], taibah_researchers: [], official_connections: catalog.connections, live_errors: [] };

      return jsonRes({ submission: sub, matches, recommendations, discovery }, 201);
    }

    const subMatches = path.match(/^\/api\/submissions\/(\d+)\/matches$/);
    if (subMatches && request.method === "GET") {
      const subId = Number(subMatches[1]);
      const sub = await env.DB.prepare("SELECT * FROM submissions WHERE id = ?").bind(subId).first<AnyDict>();
      if (!sub) return errRes("Submission not found", 404);
      const { results } = await env.DB.prepare(
        `SELECT m.*, p.name, p.name_ar, p.publisher_org, p.disciplines, p.accepted_types,
                p.accepted_languages, p.indexing_tier, p.apc_sar, p.taibah_waiver,
                p.taibah_papers_count, p.median_weeks, p.min_words, p.max_words, p.requires_irb,
                p.requires_structured_abstract, p.requires_data_statement,
                p.acceptance_notes, p.acceptance_notes_ar, p.editorial_contact, p.url, p.verified
         FROM matches m
         JOIN publishers p ON p.id = m.publisher_id
         WHERE m.submission_id = ?
         ORDER BY m.eligible DESC, m.score DESC, p.taibah_papers_count DESC, p.median_weeks ASC`
      )
        .bind(subId)
        .all<AnyDict>();

      const matches = (results || []).map((d) => ({
        publisher: {
          id: d.publisher_id,
          name: d.name,
          name_ar: d.name_ar,
          publisher_org: d.publisher_org,
          disciplines: d.disciplines,
          accepted_types: d.accepted_types,
          accepted_languages: d.accepted_languages,
          indexing_tier: d.indexing_tier,
          apc_sar: d.apc_sar,
          taibah_waiver: d.taibah_waiver,
          taibah_papers_count: d.taibah_papers_count,
          median_weeks: d.median_weeks,
          min_words: d.min_words,
          max_words: d.max_words,
          requires_irb: d.requires_irb,
          requires_structured_abstract: d.requires_structured_abstract,
          requires_data_statement: d.requires_data_statement,
          acceptance_notes: d.acceptance_notes,
          acceptance_notes_ar: d.acceptance_notes_ar,
          editorial_contact: d.editorial_contact,
          url: d.url,
          verified: d.verified,
        },
        score: d.score,
        eligible: Boolean(d.eligible),
        highlighted: Boolean(d.eligible) && d.score >= HIGHLIGHT_AT,
        blocking_gaps: JSON.parse(d.blocking_gaps),
        reasons: JSON.parse(d.reasons),
        gaps: JSON.parse(d.gaps),
        publisher_actions: JSON.parse(d.publisher_actions),
      }));
      return jsonRes({ submission: sub, matches, recommendations: recommendGlobalChanges(sub, matches) });
    }

    const subById = path.match(/^\/api\/submissions\/(\d+)$/);
    if (subById) {
      const subId = Number(subById[1]);
      if (request.method === "GET") {
        const sub = await env.DB.prepare("SELECT * FROM submissions WHERE id = ?").bind(subId).first();
        if (!sub) return errRes("Submission not found", 404);
        return jsonRes(sub);
      }
      if (request.method === "DELETE") {
        const info = await env.DB.prepare("DELETE FROM submissions WHERE id = ?").bind(subId).run();
        if (!info.meta.changes) return errRes("Submission not found", 404);
        return jsonRes({ deleted: subId });
      }
    }

    if (path.startsWith("/api/")) {
      return errRes("Not found", 404);
    }

    return env.ASSETS.fetch(request);
  },
};
