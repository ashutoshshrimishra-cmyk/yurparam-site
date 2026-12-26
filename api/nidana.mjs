// The Mādhavanidāna is the classical text on diagnosis, and for some diseases (āmavāta, amlapitta, śītapitta) the main
// one. Our verse index does not hold it, so a question that names a disease gets a reference to its chapter: the
// chapter, its number of verses and a link where it can be read. The verses are not copied here. The free edition behind
// the link says CC0, while the digital text it was made from (NIIMH, CCRAS) says "All Rights Reserved"; until the owner
// settles that (docs/CLASSICAL_SOURCES.md), only the reference and the link are given.
// One line each: chapter | last verse | chapter title | page | names people type. The chapter list and verse numbers were
// read from the edition by a script. Only spellings of the Sanskrit name and plain words for a symptom (fever, cough) are
// listed: a modern diagnosis (rheumatoid arthritis) is not the same thing as an Ayurvedic one, so it never leads here.
const BASE = "https://sushrutaproject.github.io/eTexts/eMadhava/nidanas/";
const TABLE = `
2 | 75 | jvaranidānam | 02-jvaranidanam | jvara jwara fever bukhar
3 | 23 | atīsāranidānam | 03-atisaranidanam | atisara diarrhoea diarrhea dast
4 | 19 | grahaṇīnidānam | 04-grahaninidanam | grahani
5 | 44 | arśonidānam | 05-arsonidanam | arsha arshas arsa piles bawasir
6 | 27 | agnimāndyājīrṇavisūcikālasakavilambikānidānam | 06-agnimandyajirnavisucikalasakavilambikanidanam | agnimandya mandagni ajirna indigestion visuchika alasaka vilambika
7 | 16 | kṛminidānam | 07-krminidanam | krimi krumi worms
8 | 23 | pāṇḍurogakāmalākumbhakāmalāhalīmakanidānam | 08-pandurogakamalakumbhakamalahalimakanidanam | pandu kamala jaundice piliya halimaka
9 | 14 | raktapittanidānam | 09-raktapittanidanam | raktapitta
10 | 31 | rājayakṣmakṣatakṣīṇanidānam | 10-rajayaksmaksataksinanidanam | rajayakshma yakshma kshatakshina
11 | 15 | kāsanidānam | 11-kasanidanam | kasa cough khansi
12 | 41 | hikkāśvāsanidānam | 12-hikkasvasanidanam | hikka hiccup shwasa shvasa svasa swasa tamaka
13 | 5 | svarabhedanidānam | 13-svarabhedanidanam | swarabheda svarabheda hoarseness
14 | 4 | arocakanidānam | 14-arocakanidanam | arochaka aruchi
15 | 15 | chardinidānam | 15-chardinidanam | chhardi chardi vomiting
16 | 10 | tṛṣṇānidānam | 16-trsnanidanam | trishna trushna thirst
17 | 23 | mūrchābhramanidrātandrāsannyāsanidānam | 17-murchabhramanidratandrasannyasanidanam | murcha murchha bhrama sannyasa tandra
18 | 22 | pānātyayaparamadapānājīrṇapānavibhramanidānam | 18-panatyayaparamadapanajirnapanavibhramanidanam | madatyaya panatyaya
19 | 8 | dāhanidānam | 19-dahanidanam | daha
20 | 33 | unmādanidānam | 20-unmadanidanam | unmada
21 | 9 | apasmāranidānam | 21-apasmaranidanam | apasmara
22 | 80 | vātavyādhinidānam | 22-vatavyadhinidanam | vatavyadhi gridhrasi gridhrasee pakshaghata pakshaghat ardita sandhigatavata sandhivata
23 | 18 | vātaraktanidānam | 23-vataraktanidanam | vatarakta
24 | 10 | ūrustambhanidānam | 24-urustambhanidanam | urustambha
25 | 12 | āmavātanidānam | 25-amavatanidanam | amavata aamavata
26 | 22 | śūlapariṇāmaśūlānnadravaśūlanidānam | 26-sulaparinamasulannadravasulanidanam | shula shoola parinamashula annadravashula
27 | 20 | udāvartānāhanidānam | 27-udavartanahanidanam | udavarta anaha
28 | 20 | gulmanidānam | 28-gulmanidanam | gulma
29 | 8 | hṛdroganidānam | 29-hrdroganidanam | hridroga hrudroga
30 | 12 | mūtrakṛcchranidānam | 30-mutrakrcchranidanam | mutrakrichra mutrakrichchra
31 | 25 | mūtrāghātanidānam | 31-mutraghatanidanam | mutraghata
32 | 17 | aśmarīnidānam | 32-asmarinidanam | ashmari mutrashmari
33 | 36 | pramehapramehapiḍakānidānam | 33-pramehapramehapidakanidanam | prameha madhumeha
34 | 9 | medoroganidānam | 34-medoroganidanam | medoroga sthaulya motapa
35 | 28 | udaranidānam | 35-udaranidanam | udararoga udara jalodara
36 | 20 | śothanidānam | 36-sothanidanam | shotha shopha
37 | 11 | vṛddhinidānam | 37-vrddhinidanam | vriddhi vruddhi
38 | 26 | galagaṇḍagaṇḍamālāpacīgranthyarbudanidānam | 38-galagandagandamalapacigranthyarbudanidanam | galaganda gandamala granthi arbuda apachi
39 | 7 | ślīpadanidānam | 39-slipadanidanam | shlipada slipada
40 | 20 | vidradhinidānam | 40-vidradhinidanam | vidradhi
41 | 16 | vraṇaśothanidānam | 41-vranasothanidanam | vranashotha
42 | 17 | śārīravraṇanidānam | 42-sariravrananidanam | vrana
43 | 26 | sadyovraṇanidānam | 43-sadyovrananidanam | sadyovrana
44 | 12 | bhagnanidānam | 44-bhagnanidanam | bhagna fracture
45 | 6 | nāḍīvraṇanidānam | 45-nadivrananidanam | nadivrana
46 | 9 | bhagandaranidānam | 46-bhagandaranidanam | bhagandara
47 | 7 | upadaṃśanidānam | 47-upadamsanidanam | upadamsha
49 | 43 | kuṣṭhanidānam | 49-kusthanidanam | kushtha kustha kushta shvitra
50 | 6 | śītapittodardakoṭhanidānam | 50-sitapittodardakothanidanam | shitapitta sheetapitta udarda kotha
51 | 12 | amlapittanidānam | 51-amlapittanidanam | amlapitta
52 | 25 | visarpanidānam | 52-visarpanidanam | visarpa
53 | 11 | visphoṭanidānam | 53-visphotanidanam | visphota
54 | 31 | masūrikānidānam | 54-masurikanidanam | masurika
55 | 55 | kṣudraroganidānam | 55-ksudraroganidanam | kshudraroga yuvanapidaka mukhadushika khalitya palitya
56 | 59 | mukharoganidānam | 56-mukharoganidanam | mukharoga
57 | 22 | karṇaroganidānam | 57-karnaroganidanam | karnaroga
58 | 28 | nāsāroganidānam | 58-nasaroganidanam | nasaroga pinasa pratishyaya
59 | 102 | netraroganidānam | 59-netraroganidanam | netraroga timira
60 | 15 | śiroroganidānam | 60-siroroganidanam | shiroroga shirashula shirahshula ardhavabhedaka suryavarta headache
61 | 7 | asṛgdaranidānam | 61-asrgdaranidanam | asrigdara asrugdara raktapradara pradara
62 | 13 | yonivyāpannidānam | 62-yonivyapannidanam | yonivyapad yonivyapat
64 | 11 | mūḍhagarbhanidānam | 64-mudhagarbhanidanam | mudhagarbha
65 | 4 | sūtikāroganidānam | 65-sutikaroganidanam | sutikaroga sutika
66 | 2 | stanaroganidānam | 66-stanaroganidanam | stanaroga
67 | 8 | stanyaduṣṭinidānam | 67-stanyadustinidanam | stanyadushti
68 | 30 | bālaroganidānam | 68-balaroganidanam | balaroga
69 | 65 | viṣaroganidānam | 69-visaroganidanam | visha
`;
const ABOUT = {
  // Written from MN 25.1-5: the srotas are not named there, so none is named here.
  25: "Describes how incompatible food and habits with a weak digestive fire (agni) produce āma; vāyu drives it to the seats of kapha; the uncooked food essence (rasa), spoiled by all three doshas, clogs the channels (srotas); vāta and kapha, disturbed together, enter the lower back and the joints and make the body stiff"
};

export const CHAPTERS = TABLE.trim().split("\n").map((line) => {
  const [chapter, last, title, page, names] = line.split("|").map((part) => part.trim());
  return { chapter: Number(chapter), last: Number(last), title, page, names: names.split(" ") };
});
const BY_NAME = new Map(CHAPTERS.flatMap((item) => item.names.map((name) => [name, item])));

// The chapters on the diseases a question names (whole words only), as references without a verse text.
export function nidanaChapters(question, max = 2) {
  const words = String(question || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").match(/[a-z]+/g) || [];
  // "tamaka shwasa" and "sandhigata vata" are written as one word or as two.
  const joined = words.slice(1).map((word, index) => words[index] + word);
  const found = [...new Set([...words, ...joined].map((word) => BY_NAME.get(word)).filter(Boolean))];
  return found.slice(0, max).map((item) => ({
    work: "Mādhavanidāna",
    reference: `MN ${item.chapter}.1-${item.last} (${item.title})`,
    chapter: true,
    gist: `${ABOUT[item.chapter] || "The chapter on the diagnosis of this disease"}.`,
    text: "",
    url: `${BASE}${item.page}/`,
    licence: "Reference and link only",
    attribution: "Mādhavakara, ed. Yādavaśarman Trivikrama Ācārya (1955); digital text by NIIMH, CCRAS; reading edition by the Suśruta Project."
  }));
}
