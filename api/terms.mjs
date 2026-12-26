// Ayurveda topics the first word lists did not know. One line each: the spellings people type | the Sanskrit words the
// verses use (IAST) | the words modern studies use. A spelling is matched as a whole word, never as part of one, so
// "mala" does not match "malaria". The Sanskrit words are search words only; they are never shown as an answer.
const TABLE = `
ritucharya rutucharya ritucarya rtucarya ratricharya | ṛtucaryā | seasonal regimen
sadvritta sadvrtta sadvrutta | sadvṛtta | ethical conduct
swasthavritta svasthavritta swasthavrutta | svasthavṛtta svastha | preventive medicine
mandagni agnimandya | mandāgni agnimāndya | dyspepsia, indigestion
tejas | tejas teja |
prana | prāṇa | breath
tridosha | vāta pitta kapha doṣa | dosha
dhatu dhatus saptadhatu | dhātu rasa rakta māṃsa medas asthi majjā śukra | body tissue
srotas strotas srota | srotas srotāṃsi | body channels
vikriti vikruti | vikṛti | imbalance
virya veerya | vīrya uṣṇa śīta | potency
vipaka | vipāka | post-digestive
prabhava | prabhāva |
udvartana udwartana | udvartana | powder massage, obesity
gandusha gandoosha kavala | gaṇḍūṣa kavala | oil pulling, mouth rinse
anjana | añjana | collyrium
dantadhavana | dantadhāvana dantapavana | tooth brushing, chewing stick
vajikarana vajeekarana | vājīkaraṇa vṛṣya | aphrodisiac, sexual function, infertility
shankhapushpi | śaṅkhapuṣpī | convolvulus
mandukaparni gotukola | maṇḍūkaparṇī | centella
trikatu | trikaṭuka śuṇṭhī marica pippalī | trikatu, piperine
chyawanprash chyavanprash chyawanaprasha | cyavanaprāśa | chyawanprash
arjuna arjun | arjuna kakubha | terminalia arjuna
punarnava | punarnavā | boerhavia
gokshura gokhru | gokṣura śvadaṃṣṭrā | tribulus
bhringraj bhringaraj bhringraja | bhṛṅgarāja | eclipta
manjistha manjishtha | mañjiṣṭhā | rubia cordifolia
vidanga | viḍaṅga | embelia
kutaja kutaj | kuṭaja | holarrhena
jatamansi | jaṭāmāṃsī | nardostachys
vacha | vacā | acorus calamus
ushnodaka | uṣṇodaka uṣṇa | warm water
sandhivata sandhigata sandhigatavata osteoarthritis | sandhi vātavyādhi śūla | osteoarthritis
gridhrasi sciatica | gṛdhrasī | sciatica
pakshaghata pakshavadha paralysis stroke | pakṣavadha pakṣāghāta | stroke, hemiplegia
grahani ibs | grahaṇī | irritable bowel
arsha piles haemorrhoids hemorrhoids | arśas arśāṃsi | hemorrhoid, haemorrhoid, piles
bhagandara fistula | bhagandara | fistula
hridroga hrudroga | hṛdroga hṛdaya | heart disease, cardiac
vicharchika eczema | vicarcikā | eczema, dermatitis
kitibha psoriasis ekakushtha | kiṭibha kuṣṭha | psoriasis
shvitra switra vitiligo | śvitra kilāsa | vitiligo
acne mukhadushika | mukhadūṣikā yauvanapiḍakā | acne
unmada | unmāda | psychosis, schizophrenia
avasada | viṣāda | depression
shirashoola shirashula | śiraḥśūla śiroroga | headache
ardhavabhedaka migraine | ardhāvabhedaka | migraine
mutrakrichra uti | mūtrakṛcchra | urinary tract infection, dysuria
rajayakshma tuberculosis | rājayakṣman śoṣa | tuberculosis
vatarakta gout | vātarakta vātaśoṇita | gout, rheumatoid
sutika postpartum | sūtikā | postpartum, postnatal
pradara leucorrhoea menorrhagia | pradara asṛgdara | menorrhagia, leucorrhoea, uterine bleeding
vandhyatva infertility | vandhyā garbha ṛtu | infertility
pcos pcod | ārtava yonivyāpad naṣṭārtava | polycystic ovary
menopause | rajonivṛtti ārtava | menopause, menopausal
balroga balaroga | bālaroga bāla | kaumarabhritya, pediatric
suvarnaprashana swarnaprashana | suvarṇa prāśana | swarna, suvarna
timira cataract | timira liṅganāśa | cataract, vision
khalitya alopecia baldness | khalitya indralupta | alopecia, hair loss
palitya | palitya palita | greying, premature gray
pranayama pranayam | prāṇāyāma | pranayama, yogic breathing
satvavajaya sattvavajaya | sattvāvajaya sattva | psychotherapy
hypertension | raktacāpa | hypertension, blood pressure
cholesterol dyslipidemia | medoroga medas sthaulya | cholesterol, lipid
sinusitis | duṣṭapratiśyāya pīnasa pratiśyāya | sinusitis, rhinitis
dementia alzheimer | smṛti smṛtibhraṃśa medhya | dementia, alzheimer
viruddha viruddhahara | viruddha āhāra viruddhāśana | incompatible food
shatkriyakala kriyakala | sañcaya prakopa prasara sthānasaṃśraya vyakti bheda | shatkriyakala
samprapti | samprāpti | pathogenesis
nadi nadipariksha | nāḍī | nadi, pulse diagnosis
trayopastambha | traya upastambha | upastambha
brahmacharya | brahmacarya | celibacy
prameha madhumeha diabetes | prameha madhumeha | diabet, prameha
sthaulya obesity | sthaulya atisthūla | obes, weight
amavata rheumatoid | āmavāta | rheumatoid, amavata
amlapitta gerd acidity | amlapitta | amlapitta, acid reflux, gastritis, hyperacidity
tamaka asthma shwasa shvasa | śvāsa tamaka | asthma
kushtha | kuṣṭha | skin disease, psoriasis, kushtha
abhyanga | abhyaṅga | abhyanga, oil massage
shirodhara | śirodhārā śirobasti | shirodhara
basti vasti | basti bastayaḥ | basti, medicated enema
virechana virechan | virecana | virechana, purgation
vamana vaman | vamana | vamana, emesis
nasya | nasya nāvana | nasya, nasal
raktamokshana | raktamokṣaṇa jalaukā sirāvyadha | bloodletting, leech
panchakarma panchkarma | pañcakarma vamana virecana basti nasya | panchakarma, panchkarma
rasayana | rasāyana | rasayana, rejuven
ashwagandha aswagandha | aśvagandhā | ashwagandha, withania
guduchi giloy | guḍūcī amṛtā | tinospora, guduchi
shatavari | śatāvarī | shatavari, asparagus racemosus
brahmi | brāhmī | bacopa, brahmi
triphala | triphalā | triphala
haritaki | harītakī abhayā | haritaki, terminalia chebula
guggulu guggul | guggulu | guggul, commiphora
shilajit | śilājatu | shilajit
prakriti prakruti | prakṛti deha | prakriti
`;

export const TERMS = TABLE.trim().split("\n").map((line) => {
  const [names, iast, modern] = line.split("|").map((part) => part.trim());
  return { names: names.split(" "), iast: iast.split(" ").filter(Boolean), modern: (modern || "").split(",").map((m) => m.trim()).filter(Boolean) };
});
const BY_NAME = new Map(TERMS.flatMap((term) => term.names.map((name) => [name, term])));

// The topics a question names, in its own order.
export function termsIn(question) {
  const words = String(question || "").toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").match(/[a-z]+/g) || [];
  return [...new Set(words.map((word) => BY_NAME.get(word) || (word.length > 4 && word.endsWith("s") ? BY_NAME.get(word.slice(0, -1)) : null)).filter(Boolean))];
}

// The topics a question is really about: general ideas (saṃprāpti, srotas, dhātu) are left out when something more exact,
// such as a disease or a herb, is named beside them.
const GENERAL = new Set(["samprapti", "srotas", "dhatu", "tridosha", "vikriti", "virya", "vipaka", "prabhava", "prana", "tejas", "mandagni", "nadi", "prakriti", "rasayana"]);
export function mainTerms(question) {
  const all = termsIn(question);
  const exact = all.filter((term) => !GENERAL.has(term.names[0]));
  return exact.length ? exact : all;
}

// PubMed: studies that use the Ayurvedic name, or Ayurveda studies on the modern name. Two topics must both be there.
// With title: only papers that name the topic in their title, which are the ones about it.
export function termsPubmed(terms, { trials = false, title = false } = {}) {
  if (!terms.length) return "";
  const quote = (word) => (word.includes(" ") ? `"${word}"` : `${word}${/^(diabet|obes|rejuven|hemorrhoid|haemorrhoid)$/.test(word) ? "*" : ""}`) + (title ? "[ti]" : "[tiab]");
  const any = (list) => `(${[...new Set(list)].map(quote).join(" OR ")})`;
  const topics = terms.slice(0, 2).map((term) => any([...term.names.filter((n) => n.length > 4), ...term.modern].slice(0, 9)));
  if (topics.some((topic) => topic === "()")) return "";
  const tested = trials ? ' AND (clinical trial[pt] OR randomized[tiab] OR randomised[tiab] OR "clinical trial"[tiab] OR "clinical study"[tiab])' : "";
  return `${topics.join(" AND ")} AND (ayurved*[tiab] OR "Medicine, Ayurvedic"[mh])${tested} AND english[la] AND hasabstract`;
}

// Devanagari -> IAST, for finding the listed topics in a page of text. Not shown to anyone.
const CONSONANT = Object.fromEntries("क k,ख kh,ग g,घ gh,ङ ṅ,च c,छ ch,ज j,झ jh,ञ ñ,ट ṭ,ठ ṭh,ड ḍ,ढ ḍh,ण ṇ,त t,थ th,द d,ध dh,न n,प p,फ ph,ब b,भ bh,म m,य y,र r,ल l,व v,श ś,ष ṣ,स s,ह h".split(",").map((pair) => pair.split(" ")));
const VOWEL = Object.fromEntries("अ a,आ ā,इ i,ई ī,उ u,ऊ ū,ऋ ṛ,ए e,ऐ ai,ओ o,औ au".split(",").map((pair) => pair.split(" ")));
const SIGN = Object.fromEntries("ा ā,ि i,ी ī,ु u,ू ū,ृ ṛ,े e,ै ai,ो o,ौ au,् ".split(",").map((pair) => pair.split(" ")));
const MARK = { "ं": "ṃ", "ः": "ḥ", "ँ": "ṃ", "ऽ": "'" };
export function toIast(text) {
  const chars = [...String(text || "")];
  return chars.map((ch, i) => {
    if (CONSONANT[ch]) return CONSONANT[ch] + (chars[i + 1] in SIGN ? "" : "a");
    return VOWEL[ch] ?? SIGN[ch] ?? MARK[ch] ?? ch;
  }).join("");
}

// The listed topics a text names, the most frequent first, as the IAST word the verses use. A Sanskrit word takes endings
// ("mandāgneḥ"), so a word counts when it begins with the topic; short topics are not looked for this way.
export function termsInText(text, max = 6) {
  const bare = (word) => word.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  // The name of a work is not a topic: "Aṣṭāṅgahṛdaya" is not about the heart.
  const words = toIast(text).normalize("NFC").replace(/a[ṣs]h?[ṭt][āa][ṅnṃ]ga[\s-]*h[ṛr]i?day[aā]?\p{L}*/giu, " ").match(/[\p{L}\p{M}]+/gu)?.map(bare) || [];
  const counted = TERMS.map((term) => {
    const forms = [...new Set([...term.names, ...term.iast.map(bare)])].filter((form) => form.length > 4 && form !== "sattva");   // in a text, sattva is mind or being far more often than the therapy
    const heads = forms.map((form) => form.replace(/[aiu]$/, "")).filter((head) => head.length > 4);
    const n = words.filter((word) => forms.includes(word) || heads.some((head) => word.startsWith(head))).length;
    return { term, n: GENERAL.has(term.names[0]) ? Math.min(n, 1) : n };
  }).filter(({ n }) => n);
  return counted.sort((a, b) => b.n - a.n).slice(0, max).map(({ term }) => term.iast[0]);
}
