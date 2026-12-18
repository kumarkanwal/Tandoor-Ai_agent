# Guided ordering and speed verification

18 December 2026 · Singapore development database · direct Neon PostgreSQL connection

## Live results

Both flows used the session route handlers with real database commits, a warmed menu cache, unique client message IDs and the post-response history task. The test fails if the agent runs or a turn has no chips. Both flows made zero model calls. The order card received status `placed`. Browser checks used the built bundle and mock API responses, separately from these live backend tests.

The final run placed fictional order UTG-PECHS-000002. An earlier successful run placed UTG-PECHS-000001. Both were PKR 575, payable at the counter. The branch-memory check continued one turn beyond the requested question to prove that both pending dishes were added once. A separate regression checks a typed quantity when PECHS is already known.

## Singapore timing

Five samples per path, one session per three-turn sequence. Elapsed milliseconds include connection acquisition and commit, excluding session creation, cache warmup, HTTP transport, rendering and background history writes. SQL counts come from SQLAlchemy cursor timings before the response. The LLM prompt requested a one-sentence welcome and did not call tools. Checkout involves additional queries and is outside this table.

| Turn | Median ms | Slowest ms | SQL queries per turn | Samples in ms |
|---|---:|---:|---:|---|
| Famous dishes button | 944 | 1379 | 4 | 1379, 944, 936, 938, 945 |
| Typed spicy please | 949 | 1068 | 4 | 1068, 951, 944, 947, 949 |
| Cohere welcome | 2300 | 2330 | 6 | 2330, 2324, 2300, 2232, 2124 |

## Menu operations in execution order

| Operation | Initial run | Verification after fixing classification |
|---|---|---|
| sync_menu_catalog | 118 catalog rows, 32 updated, 86 created | 118 updated, 0 created |
| seed_menu_attributes | 118 dishes, 207 new pairings, 230 total | 118 dishes, 3 new pairings, 233 total |
| set_availability --all | 236 branch-item records | 118 active dishes at both branches |
| index_documents | 130 documents, 118 embedded, 12 unchanged, 0 removed | 130 documents, 5 embedded, 125 unchanged, 0 removed |

An early test caught the seed matching cola inside chocolate and tea inside steak. Whole-word matching corrected those classifications before the final flows.

## Transcripts

Each line shows the guest input, the actual reply and the available chips after the vertical bar. The initial greeting offers spicy, rice, famous dishes and full menu. The demo contact is redacted.

### Branch and item memory

```text
Greeting Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥 Aaj kya khana pasand karenge? Something spicy, rice, ya hamari famous dishes?
⭐ Famous dishes → Yeh options dekhein: | 🌶️ Something spicy, 🍚 Rice, 📋 Full menu
Add 1 Chicken Malai Boti → Zaroor! Pehle bata dein, dine-in, takeaway ya delivery? | 🍽️ Dine-in, 🛍️ Takeaway, 🛵 Delivery
Add 1 Chicken Tikka → Zaroor! Pehle bata dein, dine-in, takeaway ya delivery? | 🍽️ Dine-in, 🛍️ Takeaway, 🛵 Delivery
Select DHA branch → Hamari DHA mein branch nahi hai. Hamari branches PECHS aur Gulshan-e-Iqbal hain. | PECHS, Gulshan-e-Iqbal
PECHS → Of course! Dine-in, takeaway or delivery? | 🍽️ Dine-in, 🛍️ Takeaway, 🛵 Delivery
which branch did I select? → You selected PECHS. | 🍽️ Dine-in, 🛍️ Takeaway, 🛵 Delivery
🍽️ Dine-in → ✅ Chicken Malai Boti, Chicken Tikka added! Cart: 2 items · Rs 1587.00 How many guests? | 1, 2, 3, 4, 5+
```

### Dine-in through confirmation

```text
Greeting Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥 Aaj kya khana pasand karenge? Something spicy, rice, ya hamari famous dishes?
🌶️ Something spicy → Yeh options dekhein: | 🍚 Rice, ⭐ Famous dishes, 📋 Full menu
Add 1 Chicken Biryani → Zaroor! Pehle bata dein, dine-in, takeaway ya delivery? | 🍽️ Dine-in, 🛍️ Takeaway, 🛵 Delivery
🍽️ Dine-in → Kaunsi branch? | PECHS, Gulshan-e-Iqbal
PECHS → ✅ Chicken Biryani add ho gaya! Cart: 1 item · Rs 483.00 Aap kitne log hain? | 1, 2, 3, 4, 5+
2 → Aap sab ek hi dish share karenge ya har koi kuch alag lega? | 🍽️ Share karenge, 🍴 Alag alag
🍽️ Share karenge → Hamare customers Chicken Biryani ke saath Plain Naan bohat enjoy karte hain. Add kar doon? | ✅ Haan, add karo, 🙌 Nahi, shukriya
✅ Haan, add karo → ✅ Plain Naan add ho gaya! Cart: 2 items · Rs 575.00 Khane se pehle kuch try karenge? Hamare Chicken Tikka famous hain, 25 minute mein table par. | ✅ Haan, add karo, 🙌 Nahi, shukriya
🙌 Nahi, shukriya → Pani ya koi drink? | 💧 Mineral Water, 🥤 Drinks dikhao, 🙌 Nahi, shukriya
🙌 Nahi, shukriya → Order ke liye naam aur number bata dein. | ✅ Bas itna hi, ➕ Aur kuch add karna hai
✅ Bas itna hi → Order ke liye naam aur number bata dein. | ✅ Bas itna hi, ➕ Aur kuch add karna hai
[demo name and phone] → Order review: 1 x Chicken Biryani = PKR 420.00, 1 x Plain Naan = PKR 80.00. Subtotal: PKR 500.00; GST: PKR 75; delivery: PKR 0; total: PKR 575.00. Please confirm: yes or no? | ✅ Confirm order, ✏️ Kuch change karna hai
✅ Confirm order → Your order UTG-PECHS-000002 is placed. Total: PKR 575.00. Please pay at the counter. | 📦 Track order, 🍽️ New order
```

## Assumptions and scope

- The two active demo branches are PECHS and Gulshan-e-Iqbal. The language starts in Roman Urdu for taps and follows typed messages. Explicit unknown branch selections use the requested Roman Urdu wording.
- The eight repeated catalog descriptions were placeholders. Each dish now has specific demo copy. Specific future workbook descriptions take precedence. Preparation, spice, serving sizes, recipes and vegetarian labels are estimates for the fictional menu and require restaurant verification before real use.
- Raita and salad have no standalone catalog rows or prices. The seed supports them if supplied. It uses actual available dishes such as naan, soft drinks and dessert. No extra products were invented.
- Sharing records preference without changing quantities. A pairing acceptance adds the one displayed selection. Cart previews include GST. The 5+ option asks for a numeric party size. The delivery prompt accepts an address and landmark separated by a comma.
- The LLM receives up to 12 recent messages including cart events plus session and cart state. The idempotent turn stores pending history until a background writer persists it. A subsequent history read can finish an interrupted write. Independent read-only tool batches use separate database sessions. Mixed batches preserve sequence.
- Semantic routing is limited to short discovery requests with a confident embedding match. FAQ answers come from the demo profile. Uncertain requests fall back to the agent.
- Run `python -m scripts.check_guided_flow benchmark` for timing logs. Running the same command without `benchmark` creates a real test order in the configured development database. No deployment was performed.

## Local commits and checks

| Commit | Work |
|---|---|
| 49c0cb2 | Speed work including router, cache, warm pool and turn deduplication |
| a53147f | Interactive guided chips and pending items |
| bcf47d1 | Widget: larger layout |
| cb17a6a | Full menu catalog sync |
| 5e4690d | Combined read, deferred messages, semantic discovery, FAQ cache, concurrent reads and guided language fixes |
| 4a7e3d5 | Order card tracking and deterministic checkout regressions |

Ruff and 413 Python tests passed before the initial speed commit. The final checks passed Ruff, 421 Python tests, TypeScript and Vite build, 18 widget tests and the Chromium desktop/mobile smoke test. Five Cohere SDK deprecation warnings remain. Automatic approval review blocked the initial push to the configured GitHub main branch pending explicit destination approval.
