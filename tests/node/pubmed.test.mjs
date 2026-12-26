import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { abstractsFromXml, findingText, gapsFromStudies, pubmedQuery, pubmedTerms, searchPubmed, studiesFromSummary } from "../../api/pubmed.mjs";

// TEST DATA only: shaped like NCBI E-utilities answers (esearch/esummary JSON, efetch XML).
const SUMMARY = { result: { uids: ["111", "222"],
  111: { uid: "111", title: "TEST recommended amount of sleep: a consensus statement.", fulljournalname: "TEST Sleep", pubdate: "2015 Jun 1",
    authors: [{ name: "Watson NF" }, { name: "Badr MS" }], articleids: [{ idtype: "pubmed", value: "111" }, { idtype: "doi", value: "10.5665/sleep.4716" }], pubtype: ["Consensus Development Conference", "Journal Article"] },
  222: { uid: "222", title: "TEST sleep duration and mortality: a meta-analysis", source: "TEST Sleep", pubdate: "2010", authors: [{ name: "Cappuccio FP" }],
    articleids: [], pubtype: ["Meta-Analysis"] } } };
const XML = `<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID Version="1">111</PMID><Article><Abstract><AbstractText Label="AIM">Adults should sleep 7 or more hours &amp; regularly.</AbstractText></Abstract></Article></MedlineCitation></PubmedArticle><PubmedArticle><MedlineCitation><PMID Version="1">222</PMID></MedlineCitation></PubmedArticle></PubmedArticleSet>`;

describe("PubMed fallback", () => {
  it("sends only the English topic words of the question", () => {
    assert.deepEqual(pubmedTerms("What does Ayurveda say about good sleep?"), ["sleep"]);
    assert.deepEqual(pubmedTerms("Ashwagandha ke kya fayde hain?"), ["ashwagandha"]);
    assert.deepEqual(pubmedTerms("Haldi aur dard"), ["turmeric", "pain"]);
    assert.deepEqual(pubmedTerms("What does Brahma Muhurta mean?"), ["chronotype", "circadian", "wake time"]);
    assert.match(pubmedQuery(["sleep"]), /^\(\(sleep\[tiab\] OR sleeps\[tiab\]\)\) AND humans\[mh\] AND english\[la\] AND hasabstract AND \(systematic review\[pt\]/);
  });

  it("reads authors, year, journal, DOI, type and abstracts from the answers", () => {
    const studies = studiesFromSummary(SUMMARY, ["111", "222"]);
    assert.deepEqual(studies[0], { title: "TEST recommended amount of sleep: a consensus statement", journal: "TEST Sleep", year: 2015, authors: "Watson NF, Badr MS",
      pmid: "111", doi: "10.5665/sleep.4716", study_type: "guideline", url: "https://pubmed.ncbi.nlm.nih.gov/111/", from_pubmed: true });
    assert.equal(studies[1].study_type, "meta_analysis");
    assert.equal(studies[1].doi, null);
    assert.deepEqual([...abstractsFromXml(XML)], [["111", "Adults should sleep 7 or more hours & regularly."]]);
  });

  it("asks esearch, then esummary and efetch, with no e-mail or user data; never throws", async () => {
    const urls = [];
    const fetchImpl = async (url) => {
      urls.push(url);
      if (url.includes("esearch")) return { ok: true, json: async () => ({ esearchresult: { idlist: ["111", "222"] } }) };
      if (url.includes("esummary")) return { ok: true, json: async () => SUMMARY };
      return { ok: true, text: async () => XML };
    };
    const out = await searchPubmed("What does Ayurveda say about good sleep?", { fetchImpl, logger: { warn() {} } });
    assert.deepEqual(out.studies.map((s) => [s.number, s.pmid]), [[1, "111"], [2, "222"]]);
    assert.deepEqual(out.findings, [{ text: "Adults should sleep 7 or more hours & regularly.", source: 1, kind: "abstract_from_pubmed" }]);
    assert.equal(urls.length, 3);
    assert.ok(urls.every((u) => u.startsWith("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/") && !/email|ayurveda|good/i.test(decodeURIComponent(u))));
    const failed = await searchPubmed("good sleep", { fetchImpl: async () => { throw new Error("down"); }, logger: { warn() {} } });
    assert.deepEqual(failed.studies, []);
  });
});

describe("the reader's plural does not decide which papers exist", () => {
  // Live: "What are the three doshas in Ayurveda?" asked PubMed for three[tiab] AND doshas[tiab], so every paper also
  // had to contain the word "three". What came back changed between two calls a few minutes apart, and the paper named
  // "Development of a reliable Dosha self-assessment questionnaire" was in one and not the other.
  it("does not send a count as a search term", () => {
    assert.deepEqual(pubmedTerms("What are the three doshas in Ayurveda?"), ["doshas"]);
    assert.deepEqual(pubmedTerms("What are the five types of Vata?"), ["types", "vata"]);
  });

  it("asks for both the singular and the plural, because [tiab] does not stem", () => {
    assert.match(pubmedQuery(["doshas"]), /\(doshas\[tiab\] OR dosha\[tiab\]\)/);
    assert.match(pubmedQuery(["dosha"]), /\(dosha\[tiab\] OR doshas\[tiab\]\)/);
  });

  it("leaves a short word that ends in s alone", () => {
    // ojas is not a plural; oja[tiab] is no word.
    assert.match(pubmedQuery(["ojas"]), /^\(ojas\[tiab\]\) AND/);
    assert.ok(!pubmedQuery(["ojas"]).includes("oja[tiab]"));
  });

  it("keeps a phrase as a phrase", () => {
    assert.match(pubmedQuery(["wake time"]), /^\("wake time"\[tiab\]\) AND/);
  });
});

describe("a finding is what the study concluded, in whole sentences", () => {
  it("takes the conclusion, or the last sentences when nothing is labelled", () => {
    assert.equal(findingText([{ label: "BACKGROUND", text: "TEST is common." }, { label: "CONCLUSION", text: "TEST helped 5 of 10." }]), "TEST helped 5 of 10.");
    const plain = findingText([{ label: "", text: `${"Background sentence here. ".repeat(40)}The score fell in both groups.` }]);
    assert.ok(plain.endsWith("The score fell in both groups.") && plain.startsWith("Background") && plain.length <= 500);
  });
  it("never says there is no trial when one is in the list", () => {
    assert.deepEqual(gapsFromStudies([{ study_type: null }]).length, 1);
    assert.match(gapsFromStudies([{ study_type: "rct" }, {}])[0], /^Only 1 of the 2/);
    assert.deepEqual(gapsFromStudies([{ study_type: "rct" }, { study_type: "meta_analysis" }]), []);
  });
  it("reads a randomised trial from its title when PubMed gives no type", () => {
    const [s] = studiesFromSummary({ result: { 9: { uid: "9", title: "TEST an open labeled randomized comparative clinical trial", pubtype: ["Journal Article"] } } }, ["9"]);
    assert.equal(s.study_type, "rct");
  });
});

describe("papers with the topic in their title come first", () => {
  it("asks the wider search only when they are few", async () => {
    const asked = [];
    const run = (titled) => searchPubmed("mandagni", { topicQuery: "WIDE", titleQuery: "TITLE", logger: { warn() {} }, fetchImpl: async (url) => {
      const u = decodeURIComponent(url);
      if (u.includes("esearch")) { asked.push(u.split("term=")[1]); return { ok: true, json: async () => ({ esearchresult: { idlist: u.includes("TITLE") ? titled : ["222"] } }) }; }
      return u.includes("esummary") ? { ok: true, json: async () => SUMMARY } : { ok: true, text: async () => XML };
    } });
    assert.deepEqual((await run(["111"])).studies.map((s) => s.pmid), ["111", "222"]);
    assert.deepEqual(asked, ["TITLE", "WIDE"]);
    asked.length = 0;
    await run(["111", "222", "333"]);
    assert.deepEqual(asked, ["TITLE"]);
  });
});
