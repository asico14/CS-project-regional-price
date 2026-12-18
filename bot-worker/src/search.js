// Product search shared by the Telegram bot and the website.
//
// Product names come from the packs, so most are in Russian ("Молоко
// ультрапастеризованное Lactel"), some in Uzbek or English. People search
// in Uzbek ("sut", "go'sht", "kofe"). So:
//   * text is folded: lower case, Cyrillic written in Latin letters
//     (молоко -> moloko), apostrophes dropped (go'sht -> gosht);
//   * a dictionary links words that mean the same thing in Uzbek, Russian
//     and English (sut = moloko = milk), and brands to their product type;
//   * word endings are tolerated ("sutli", "nonlar", "shok" -> shokolad);
//   * results are ranked: name matches first, then type, then category.
//
// Everything lives inside searchLib() so the website can run the very
// same code: the Worker sends searchLib.toString() to the browser.

export function searchLib() {
  const CYRILLIC = {
    а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "yo", ж: "j", з: "z", и: "i",
    й: "y", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t",
    у: "u", ф: "f", х: "x", ц: "ts", ч: "ch", ш: "sh", щ: "sh", ъ: "", ы: "i", ь: "",
    э: "e", ю: "yu", я: "ya", ў: "o", қ: "q", ғ: "g", ҳ: "h", і: "i", ї: "yi", є: "ye",
  };

  // Words that mean the same kind of product. The first word names the group.
  const GROUPS = [
    ["sut", "moloko", "milk", "sutim", "sutli", "moloka"],
    ["qatiq", "katik", "katyk", "kefir", "ayran", "ayron", "ryajenka", "tan"],
    ["tvorog", "suzma", "cottage", "tvorojok"],
    ["smetana", "qaymoq", "sour"],
    ["yogurt", "yogurti", "iogurt", "yogurtli"],
    ["pishloq", "sir", "sirok", "cheese", "ricotta", "rikotta", "mozzarella", "plavlenniy"],
    ["saryog", "sariyog", "butter", "slivochnoe", "slivochnoye"],
    ["non", "xleb", "hleb", "bread", "lavash", "tortilla", "lepyoshka", "bulka", "baton", "xlebtsi", "hlebsi", "toster"],
    ["un", "muka", "flour"],
    ["guruch", "ris", "rice", "lazer", "basmati", "alanga"],
    ["makaron", "makaroni", "pasta", "spagetti", "spaghetti", "vermishel", "lagmon", "lapsha", "noodle", "noodles", "ramen", "ramyun", "penne", "rollton", "doshirak"],
    ["yorma", "krupa", "grechka", "grechixa", "manka", "mannaya", "ovsyanka", "ovsyanaya", "bulgur", "yachmen", "yachnevaya", "kasha"],
    ["choy", "chay", "chaj", "tea"],
    ["kofe", "qahva", "coffee", "kofeyniy", "nescafe", "jacobs", "kapuchino", "cappuccino", "latte", "monarch"],
    ["shakar", "saxar", "sugar"],
    ["tuz", "sol", "salt"],
    ["yog", "maslo", "oil", "olive", "podsolnechnoe", "olivkovoe"],
    ["gosht", "myaso", "meat", "kolbasa", "sosiska", "sosiski", "servelat", "vetchina", "qazi", "kazi", "doktorskaya", "tushenka", "salyami", "salami"],
    ["tovuq", "kuritsa", "kurinaya", "kurinie", "chicken", "jerky", "utka"],
    ["suv", "voda", "water", "aqua", "bonaqua", "mineral", "hydrolife", "chortoq", "montella"],
    ["sharbat", "sok", "juice", "nektar", "nectar", "rich", "bliss"],
    ["gazli", "gazlangan", "kola", "cola", "limonad", "napitok", "fanta", "sprite", "pepsi", "7up", "mojito", "moxito", "kvas", "ichimlik"],
    ["energetik", "energy", "gorilla", "flash", "sting", "redbull"],
    ["muzli", "icetea", "fuse", "lipton", "arktea"],
    ["shokolad", "chocolate", "shokoladniy", "shokoladnoe", "milka", "alpen", "snickers", "twix", "kitkat", "toblerone", "kinder", "nutella"],
    ["konfet", "konfeti", "candy", "karamel", "marmelad", "zefir", "marshmallow", "jele", "jelly", "chupa", "mentos", "halls", "fruittella", "tella", "mamba", "roshen", "raffaello", "bonpari"],
    ["pechenye", "pechene", "pechenie", "cookie", "cookies", "biscuit", "vafli", "vafla", "wafer", "kreker", "cracker", "pryaniki", "oreo", "chocopie", "choco", "krember", "albeni", "barni"],
    ["chips", "chipsi", "snek", "sneki", "suxarik", "suxariki", "grenki", "nachos", "cheers", "lays", "flint", "kirieshki", "pringles"],
    ["yongoq", "orexi", "orex", "nuts", "pista", "fistashki", "keshyu", "bodom", "mindal"],
    ["sous", "ketchup", "kechup", "mayonez", "mayonnaise", "tomat", "tomatniy", "heinz", "gorchitsa"],
    ["muzqaymoq", "morojenoe", "icecream", "plombir", "cornetto"],
    ["bolalar", "detskoe", "detskiy", "detskaya", "baby", "pyure", "agusha", "frutonyanya", "nan", "nestogen", "nutrilon"],
    ["kir", "yuvish", "poroshok", "persil", "ariel", "tide", "detergent", "stirki", "parashok"],
    ["idish", "yuvish", "posuda", "posudi", "fairy", "dishwash"],
    ["shampun", "shampoo", "sovun", "milo", "soap", "gel", "palmolive", "dush"],
    ["tuxum", "yaytsa", "yayts", "eggs", "egg", "bedana"],
    ["konserva", "konservi", "tunets", "fasol", "goroshek", "kukuruza", "kansirva"],
  ];

  function fold(text) {
    let s = String(text || "").toLowerCase().replace(/[‘’ʻʼ`´]/g, "'");
    s = s.replace(/[Ѐ-ӿ]/g, (ch) => (ch in CYRILLIC ? CYRILLIC[ch] : ch));
    return s.replace(/'/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  }

  function words(text) {
    const folded = fold(text);
    return folded ? folded.split(" ") : [];
  }

  // Dictionary word -> its groups, for fast lookups (the free Cloudflare
  // plan allows only 10 ms of CPU per message).
  const TERM_GROUPS = new Map();
  GROUPS.forEach((group, g) => group.forEach((term) => {
    if (!TERM_GROUPS.has(term)) TERM_GROUPS.set(term, []);
    TERM_GROUPS.get(term).push(g);
  }));

  // The product types a folded word belongs to: a dictionary word must be
  // the whole word (short ones) or its beginning ("shokoladniy").
  const tokenGroupsCache = new Map();
  function tokenGroups(token) {
    let found = tokenGroupsCache.get(token);
    if (found) return found;
    const set = new Set();
    const exact = TERM_GROUPS.get(token);
    if (exact) exact.forEach((g) => set.add(g));
    for (let n = 4; n < token.length; n += 1) {
      const groups = TERM_GROUPS.get(token.slice(0, n));
      if (groups) groups.forEach((g) => set.add(g));
    }
    found = Array.from(set);
    tokenGroupsCache.set(token, found);
    return found;
  }

  // A searched word meaning a dictionary word: allow endings both ways.
  function wordMeansTerm(word, term) {
    if (word === term) return true;
    if (word.length < 4 || term.length < 3) return false;
    return word.startsWith(term) || term.startsWith(word);
  }

  // A searched word found directly in a product token.
  function wordInToken(word, token) {
    if (token === word) return true;
    if (word.length < 3) return false;
    return token.startsWith(word) || (word.length >= 5 && token.includes(word));
  }

  const indexes = new WeakMap();

  /** Folded words and product types of every product, made once per list. */
  function index(snapshot) {
    let idx = indexes.get(snapshot);
    if (idx) return idx;
    const categoryWords = (snapshot.categories || []).map((c) => words(c[0]));
    idx = snapshot.products.map((p) => {
      const name = words(p.n);
      const brand = words(p.b);
      const tokens = name.concat(brand);
      const groups = new Set();
      tokens.forEach((token) => tokenGroups(token).forEach((g) => groups.add(g)));
      return { name, brand, groups, category: categoryWords[p.c] || [] };
    });
    indexes.set(snapshot, idx);
    return idx;
  }

  function groupsOf(word) {
    const found = [];
    GROUPS.forEach((group, g) => {
      if (group.some((term) => wordMeansTerm(word, term))) found.push(g);
    });
    return found;
  }

  // A short word ("yog", "kir") must not match a longer word of another
  // product type ("yogurt", "kirieshki").
  function directMatch(word, token, groups) {
    if (!wordInToken(word, token)) return false;
    if (word.length > 3 || token === word) return true;
    const own = tokenGroups(token);
    return !own.length || own.some((g) => groups.includes(g));
  }

  /** How well one searched word fits a product (0 = not at all). */
  function wordScore(word, entry, groups) {
    if (entry.name.some((t) => directMatch(word, t, groups))) return 4;
    if (entry.brand.some((t) => directMatch(word, t, groups))) return 3;
    if (groups.some((g) => entry.groups.has(g))) return 2;
    if (entry.category.some((t) => wordInToken(word, t) || (t.length >= 3 && word.startsWith(t)))) return 1;
    return 0;
  }

  function cheapest(product) {
    return product.o.length ? product.o[0][0] : Infinity;
  }

  /**
   * Products for the searched text, best first. Every word must fit; when
   * nothing fits all words, products fitting most of them are returned
   * with `partial: true`.
   */
  function search(snapshot, text) {
    const query = words(text);
    if (!query.length) return { products: [], partial: false };
    const idx = index(snapshot);
    const wordGroups = query.map(groupsOf);
    const scored = [];
    snapshot.products.forEach((product, i) => {
      let total = 0;
      let hits = 0;
      query.forEach((word, w) => {
        const score = wordScore(word, idx[i], wordGroups[w]);
        if (score) { total += score; hits += 1; }
      });
      if (hits) scored.push({ product, total, hits });
    });
    const full = scored.filter((s) => s.hits === query.length);
    const pool = full.length ? full : scored;
    pool.sort((a, b) =>
      b.hits - a.hits || b.total - a.total ||
      (b.product.o.length > 0) - (a.product.o.length > 0) ||
      cheapest(a.product) - cheapest(b.product));
    return { products: pool.map((s) => s.product), partial: !full.length && pool.length > 0 };
  }

  /** v1 price lists (arrays) in the v2 shape (objects). */
  function upgrade(snapshot) {
    if (snapshot.v >= 2) return snapshot;
    const categories = [];
    const categoryIndex = {};
    const products = snapshot.products.map((p, i) => {
      if (!(p[4] in categoryIndex)) {
        categoryIndex[p[4]] = categories.length;
        categories.push([p[4], "🛒"]);
      }
      return { i: i + 1, n: p[0], b: p[1], u: p[2], s: p[3], c: categoryIndex[p[4]], o: p[5] };
    });
    return { ...snapshot, v: 2, categories, products };
  }

  return { fold, words, search, upgrade, GROUPS };
}
