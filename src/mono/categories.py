"""Categories in groups, each with a kind.

The kind says how the money counts: income, expense, debt payment, saving, or a transfer
between your own accounts. Expenses also say how necessary and predictable they are, from
the June 2025 notes: car insurance (fixed), fuel (variable), and everything else (choice).
A group can be used as a category too, for when the detail doesn't matter.
"""
from .db import insert, rows

F, V, C = "fixed", "variable", "choice"
GROUPS = [
    ("Income", "income", "", "Pay, Bonus or commission, Self-employment, Business income, Interest earned, Dividends, Investment gains, Rent received, "
     "Tax refund, Government benefits, Retirement income, Child support received, Gifts received, Reimbursement, Cashback and rewards, Sold something, Other income"),
    ("Housing", "expense", F, "Rent, HOA fees, Property tax, Home services:V, Storage unit:V"),
    ("Home", "expense", V, "Home repairs, Home improvement:C, Furniture:C, Appliances, Household supplies, Garden and yard:C, Tools:C"),
    ("Utilities", "expense", V, "Electricity, Gas and heating, Water and sewer, Trash and recycling, Internet:F, Mobile phone:F"),
    ("Food", "expense", C, "Groceries:V, Eating out, Coffee and snacks, Takeout and delivery, Alcohol and bars, Work lunches"),
    ("Car", "expense", V, "Fuel, Car maintenance, Car repairs, Tires, Registration and DMV:F, Parking, Tolls, Car wash:C, Roadside assistance:F, EV charging"),
    ("Getting around", "expense", V, "Public transit, Rideshare and taxi, Bike and scooter:C, Moving truck"),
    ("Insurance", "expense", F, "Car insurance, Home or renters insurance, Health insurance, Life insurance, Dental and vision insurance, Pet insurance, Other insurance"),
    ("Health", "expense", V, "Doctor, Dentist, Eye care, Prescriptions, Pharmacy, Hospital, Therapy, Medical supplies, Fitness and gym:C"),
    ("Personal care", "expense", C, "Haircut, Toiletries:V, Cosmetics, Spa and massage, Laundry and dry cleaning:V"),
    ("Shopping", "expense", C, "Clothing and shoes:V, Electronics, Books, Hobbies, Sports gear, Online shopping, Office supplies"),
    ("Subscriptions", "expense", C, "Streaming video, Music, Software and apps, Cloud storage, News and magazines, Memberships, Games subscriptions"),
    ("Entertainment", "expense", C, "Movies and shows, Concerts and events, Games, Outdoors and camping, Parks and museums"),
    ("Travel", "expense", C, "Flights, Hotels and lodging, Rental car, Travel food, Travel activities, Travel fees and visas"),
    ("Family", "expense", V, "Childcare, School and activities, Baby and kids supplies, Child support paid:F, Allowance:C, Elder care"),
    ("Pets", "expense", V, "Pet food, Vet, Pet supplies, Grooming and boarding"),
    ("Education", "expense", V, "Tuition, Books and materials, Courses and training:C, Exam and licence fees"),
    ("Giving", "expense", C, "Gifts, Donations, Religious giving"),
    ("Taxes", "expense", F, "Federal tax, State and local tax, Self-employment tax, Tax preparation"),
    ("Fees", "expense", V, "Bank fees, ATM fees, Overdraft and late fees, Interest paid, Foreign transaction fees, Legal and professional, Postage and shipping, Fines and tickets"),
    ("Business", "expense", V, "Business supplies, Business software, Business travel, Advertising, Contractors, Business equipment, Business fees"),
    ("Cash and unknown", "expense", C, "Cash withdrawal, Check, Other spending"),
    ("Debt payments", "debt", F, "Mortgage, Car loan, Student loan, Personal loan, Medical debt, Buy now pay later"),
    ("Saving and investing", "saving", "", "Emergency fund, Short-term savings, Savings goal, Retirement contribution, Brokerage contribution, HSA contribution, College savings, Extra investing on dips"),
    ("Transfer", "transfer", "", "Between my accounts, Credit card payment, Crypto bought and sold, Cash deposit, Paid back by a friend, Lent to a friend"),
]
KINDS = {"income": "Income", "expense": "Expense", "debt": "Debt payment", "saving": "Saving", "transfer": "Transfer"}
NEEDS = {"fixed": "necessary, predictable", "variable": "necessary, varies", "choice": "optional", "": ""}
UNKNOWN = "Uncategorised"
# How soon money put there could be used again. See standing.ACCESS.
PUT_ASIDE = {**dict.fromkeys(("Saving and investing", "Emergency fund", "Short-term savings", "Savings goal"), "days"), **dict.fromkeys(("Brokerage contribution", "Extra investing on dips", "Crypto bought and sold"), "invested"),
             **dict.fromkeys(("Retirement contribution", "HSA contribution", "College savings"), "locked")}

# Names banks use in their own exports, in lower case.
BANK_NAMES = {
    "food & drink": "Eating out", "dining": "Eating out", "restaurants": "Eating out", "restaurants/dining": "Eating out", "fast food": "Eating out",
    "gas": "Fuel", "gas/automotive": "Car", "gasoline/fuel": "Fuel", "gas & fuel": "Fuel", "auto & transport": "Car", "automotive": "Car", "automotive expenses": "Car",
    "bills & utilities": "Utilities", "telephone services": "Mobile phone", "cable/satellite services": "Internet", "health & wellness": "Health",
    "health & fitness": "Health", "healthcare/medical": "Health", "health care": "Health", "merchandise": "Shopping", "general merchandise": "Shopping",
    "fees & adjustments": "Fees", "fees & charges": "Fees", "service charges/fees": "Bank fees", "gifts & donations": "Giving", "charitable giving": "Donations",
    "professional services": "Legal and professional", "personal": "Personal care", "other travel": "Travel", "airfare": "Flights", "lodging": "Hotels and lodging",
    "paychecks/salary": "Pay", "paycheck": "Pay", "payroll": "Pay", "interest": "Interest earned", "deposits": "Other income", "other income": "Other income",
    "credit card payments": "Credit card payment", "payment/credit": "Credit card payment", "payment": "Credit card payment", "transfers": "Between my accounts",
    "atm/cash withdrawals": "Cash withdrawal", "cash & atm": "Cash withdrawal", "mortgages": "Mortgage", "mortgage & rent": "Housing", "home improvement": "Home improvement",
    "supermarkets": "Groceries", "clothing/shoes": "Clothing and shoes", "phone/cable": "Utilities", "pets/pet care": "Pets", "child/dependent": "Family",
    "checks": "Check", "uncategorized": UNKNOWN, "other": UNKNOWN, "misc": UNKNOWN, "": UNKNOWN,
}

# First match wins. A third value limits a rule to money in (1) or out (-1).
RULES = [
    ("Credit card payment", r"autopay payment|payment.{0,3}thank you|credit card payment|crd? ?(auto)?pay|card services.*pay|capital one.*pymt|epay|amex epayment|discover.*e-?payment|chase credit crd"),
    ("Between my accounts", r"online transfer|\bxfer\b|transfer (to|from)|to savings|from savings|to checking|from checking"),
    ("Pay", r"payroll|salary|direct dep|dir dep|\bpaychex\b|\badp\b|gusto", 1), ("Interest earned", r"interest (paid|payment|earned|credit)|\bint(erest)? pd\b", 1),
    ("Tax refund", r"irs treas|tax ref|franchise tax.*ref", 1), ("Cashback and rewards", r"cash ?back|rewards? (redemption|credit)", 1),
    ("Cash deposit", r"atm.*deposit|cash deposit", 1), ("Dividends", r"dividend", 1),
    ("Interest paid", r"interest charge|finance charge|purchase interest", -1), ("Overdraft and late fees", r"overdraft|late fee|nsf\b|returned item"),
    ("Foreign transaction fees", r"foreign (transaction|exchange).*fee|intl.*fee"), ("ATM fees", r"atm.*fee"), ("Bank fees", r"service (fee|charge)|maintenance fee|monthly fee|wire fee"),
    ("Cash withdrawal", r"\batm\b|cash withdraw"), ("Check", r"^check\b|\bcheck ?#?\d+", -1),
    ("Mortgage", r"mortgage|\bmtg\b|rocket mortg|mr\.? cooper|pennymac"), ("Rent", r"\brent\b|apartments?\b|property m(gmt|anagement)", -1), ("HOA fees", r"\bhoa\b|homeowners assoc"),
    ("Property tax", r"property tax|county (tax|treasurer)"), ("Car loan", r"auto (loan|finance)|toyota financial|honda financial|ford credit|ally auto"),
    ("Student loan", r"student loan|nelnet|mohela|navient|aidvantage|dept.? of ed"), ("Buy now pay later", r"affirm|klarna|afterpay|sezzle"),
    ("Federal tax", r"\birs\b|usataxpymt"), ("State and local tax", r"franchise tax|state tax|dept of revenue"), ("Tax preparation", r"turbotax|h&r block|freetaxusa"),
    ("Retirement contribution", r"\b401k\b|roth|\bira\b", -1), ("Brokerage contribution", r"vanguard|fidelity|schwab|robinhood|e\*?trade|betterment|wealthfront", -1),
    ("Car insurance", r"geico|progressive|state farm|allstate|esurance"), ("Health insurance", r"blue cross|kaiser|aetna|cigna|humana"), ("Pet insurance", r"trupanion|healthy paws"),
    ("Other insurance", r"insurance"),
    ("EV charging", r"chargepoint|electrify america|supercharg|evgo"), ("Fuel", r"shell|chevron|exxon|mobil\b|arco\b|texaco|valero|\b76\b|gas station|\bfuel\b|\bbp\b|circle k|sunoco|marathon|speedway|costco gas"),
    ("Registration and DMV", r"\bdmv\b|vehicle reg|dept of licensing"), ("Car wash", r"car wash"), ("Tires", r"\btires?\b|les schwab"), ("Car maintenance", r"jiffy|oil change|valvoline|smog|o'?reilly|autozone|auto parts|napa auto"),
    ("Car repairs", r"mechanic|auto (repair|body|service)|collision"), ("Parking", r"parking|parkmobile|paybyphone|spothero"), ("Tolls", r"\btolls?\b|fastrak|e-?zpass|fasttrak"),
    ("Rideshare and taxi", r"\buber\b(?!.*eats)|\blyft\b|taxi"), ("Public transit", r"transit|metro\b|\bmta\b|\bbart\b|amtrak|orca card|clipper"), ("Moving truck", r"u-?haul|penske"),
    ("Takeout and delivery", r"doordash|uber ?\*? ?eats|grubhub|postmates|instacart.*restaurant"), ("Coffee and snacks", r"coffee|starbucks|dunkin|peet'?s|espresso|boba|donut"),
    ("Groceries", r"grocer|safeway|trader joe|whole ?f(oo)?ds|kroger|\baldi\b|costco|publix|wegmans|h-e-b|\bralphs\b|\bvons\b|albertson|sprouts|food ?4 ?less|winco|supermarket|\bmarket\b|instacart|stater bros"),
    ("Alcohol and bars", r"liquor|brewing|brewery|\btavern\b|\bpub\b|\bbar\b|winery|bevmo|total wine"),
    ("Eating out", r"cafe|restaurant|pizza|grill|mcdonald|chipotle|taqueria|bakery|burger|sushi|\bthai\b|taco|subway|panera|chick-fil|wendy|kitchen|\bdeli\b|diner|panda express|in-n-out|ramen|bbq"),
    ("Pharmacy", r"pharmacy|walgreens|\bcvs\b|rite aid"), ("Dentist", r"dental|dentist|orthodon"), ("Eye care", r"optomet|vision|eyeglass|warby"), ("Vet", r"\bvet\b|veterin|animal hosp"),
    ("Doctor", r"medical|clinic|physician|urgent care|\bmd\b|labcorp|quest diag"), ("Fitness and gym", r"\bgym\b|fitness|planet fit|crossfit|yoga|ymca|climbing"), ("Pet supplies", r"petco|petsmart|chewy"),
    ("Electricity", r"electric|\bsdg&?e\b|\bpg&?e\b|\bedison\b|power (co|&)|city light"), ("Water and sewer", r"\bwater\b|sewer"), ("Gas and heating", r"\bgas co|socalgas|natural gas|propane"),
    ("Trash and recycling", r"waste management|republic services|\btrash\b|recycling"), ("Internet", r"comcast|xfinity|spectrum|cox comm|centurylink|internet|starlink|frontier comm"),
    ("Mobile phone", r"verizon|t-?mobile|at&t|\batt\b|mint mobile|google fi|cricket|visible"),
    ("Streaming video", r"netflix|hulu|disney ?plus|disney\+|\bhbo\b|paramount|peacock|youtube ?(premium|tv)|prime video|crunchyroll"), ("Music", r"spotify|pandora|tidal|apple music"),
    ("Cloud storage", r"icloud|dropbox|google (one|storage)|backblaze"), ("Software and apps", r"adobe|microsoft|github|openai|anthropic|claude\.ai|jetbrains|apple\.com/bill|google \*|notion|1password|godaddy|namecheap|porkbun|cloudflare|squarespace|digitalocean|hetzner|linode|dreamhost|bluehost|netlify|vercel|web ?hosting|domain (name|regist)"),
    ("News and magazines", r"nytimes|new york times|washington post|wsj|economist|patreon|substack"), ("Memberships", r"amazon prime|prime member|costco.*member|\baaa\b"),
    ("Home improvement", r"home depot|lowe'?s|ace hardware|hardware|menards|lumber"), ("Furniture", r"\bikea\b|wayfair|furniture|mattress"), ("Home repairs", r"plumb|roofing|hvac|electrician|handyman"),
    ("Storage unit", r"public storage|extra space|self storage|cubesmart"), ("Garden and yard", r"nursery|garden|landscap"),
    ("Online shopping", r"amazon|amzn|ebay|etsy|aliexpress|temu|shein"), ("Shopping", r"target|walmart|wal-mart|kohl'?s|macy|dollar (tree|general)|ross\b|marshalls|tj ?maxx"), ("Electronics", r"best buy|apple store|micro center|newegg|b&h"),
    ("Clothing and shoes", r"old navy|\bgap\b|nike|uniqlo|h&m|zara|nordstrom|shoes|levi"), ("Outdoors and camping", r"\brei\b|campground|recreation\.gov|bass pro|cabela"), ("Books", r"bookstore|barnes|books?\b|kindle"),
    ("Games", r"steam|playstation|xbox|nintendo|epic games"), ("Movies and shows", r"cinema|theat(re|er)|\bamc\b|fandango|regal"), ("Concerts and events", r"ticketmaster|eventbrite|stubhub|axs\b"),
    ("Flights", r"airlines?|\bdelta air|southwest|alaska air|jetblue|\bunited \d"), ("Hotels and lodging", r"hotel|motel|airbnb|vrbo|marriott|hilton|hyatt|\binn\b"), ("Rental car", r"hertz|avis|enterprise rent|budget rent|\bturo\b"),
    ("Haircut", r"barber|salon|haircut|great clips|supercuts"), ("Laundry and dry cleaning", r"laundr|dry clean"), ("Postage and shipping", r"usps|\bups\b|fedex"), ("Donations", r"donation|red cross|goodwill don|gofundme"),
    ("Tuition", r"tuition|university|college"), ("Childcare", r"daycare|childcare|preschool"), ("Paid back by a friend", r"venmo|zelle|cash ?app", 1),
]

# Added later, so that apps already in use get them too, after the ones above.
MORE_RULES = [
    ("Interest earned", r"\bint pmt\b|\binterest\b", 1), ("Credit card payment", r"crcardpmt|cr card pmt", -1), ("Student loan", r"studntloan|stdnt loan", -1),
    ("Crypto bought and sold", r"coinbase|\bkraken\b"), ("Between my accounts", r"\btfr\b"),
]


def seed(conn):
    """The starting set. Runs once; after that the list is the user's."""
    n = 0
    for group, kind, need, names in GROUPS:
        n += 1
        conn.execute("INSERT OR IGNORE INTO category (name,parent,kind,need,position) VALUES (?,NULL,?,?,?)", (group, kind, need, n * 100))
        for k, entry in enumerate(names.split(", "), start=1):
            name, _, own = entry.partition(":")
            conn.execute("INSERT OR IGNORE INTO category (name,parent,kind,need,position) VALUES (?,?,?,?,?)",
                         (name, group, kind, {"F": F, "V": V, "C": C}.get(own, need), n * 100 + k))
    for name, access in PUT_ASIDE.items() if any(r["name"] == "access" for r in rows(conn, "PRAGMA table_info(category)")) else ():      # older layouts lack it
        conn.execute("UPDATE category SET access=? WHERE name=?", (access, name))


def kinds(conn):
    return {r["name"]: r["kind"] for r in rows(conn, "SELECT name, kind FROM category")}


def kind_of(table, category, amount):
    """What it counts as. Without a known category, the direction of the money decides."""
    return table.get(category) or ("income" if amount > 0 else "expense")


def listing(conn):
    used = {r["category"]: r["n"] for r in rows(conn, "SELECT category, COUNT(*) n FROM item WHERE status IN ('confirmed','unconfirmed') GROUP BY category")}
    own = {r["category"]: r["n"] for r in rows(conn, "SELECT category, COUNT(*) n FROM line WHERE category IS NOT NULL GROUP BY category")}
    out = [{**c, "used": used.get(c["name"], 0) + own.get(c["name"], 0), "kind_says": KINDS[c["kind"]], "need_says": NEEDS[c["need"]]}
           for c in rows(conn, "SELECT * FROM category ORDER BY position, name")]
    names = {c["name"] for c in out} | {UNKNOWN}
    return out + [{"id": None, "name": n, "parent": "From your files", "kind": "", "need": "", "used": k, "kind_says": "By direction", "need_says": ""}
                  for n, k in sorted(used.items()) if n not in names]


def add(conn, d, name, parent, kind, need, access=None):
    last = conn.execute("SELECT MAX(position) FROM category WHERE name=? OR parent=?", (parent, parent)).fetchone()[0] if parent else None
    top = conn.execute("SELECT COALESCE(MAX(position),0)+100 FROM category").fetchone()[0]
    return d.insert("category", name=name, parent=parent, kind=kind, need=need, access=access, position=last if last is not None else top)
